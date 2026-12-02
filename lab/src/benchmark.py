from __future__ import annotations

from dataclasses import dataclass
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from typing import Any

import unicodedata

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    """Read one benchmark JSON array without modifying the source dataset."""

    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise ValueError(f"Expected a list of conversations in {path}")
    return data


def recall_points(answer: str, expected: list[str]) -> float:
    """Score exact substring recall after Unicode NFC and casefold normalization."""

    if not expected:
        return 0.0
    normalized_answer = unicodedata.normalize("NFC", answer or "").casefold()
    found = sum(
        1
        for item in expected
        if unicodedata.normalize("NFC", str(item)).casefold() in normalized_answer
    )
    ratio = found / len(expected)
    if found == len(expected):
        return 1.0
    return 0.5 if found else 0.0


def heuristic_quality(answer: str, expected: list[str]) -> float:
    """Return a transparent 0–5 heuristic: four points for recall, one for a response."""

    clarity = 1.0 if (answer or "").strip() else 0.0
    return round(4.0 * recall_points(answer, expected) + clarity, 2)


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    """Evaluate one agent over all conversations and their fresh recall threads.

    Pseudocode:
    1. For each conversation: feed its turns, then immediately ask its recall questions.
    2. Track `agent tokens only`.
    3. Track `prompt tokens processed`.
    4. Give EVERY recall question its own fresh thread. Include those turns in token totals.
    5. Compute average recall and quality.
    6. Record memory file growth and compaction count.
    """

    users = list(dict.fromkeys(str(conversation["user_id"]) for conversation in conversations))
    memory_before = sum(agent.memory_file_size(user_id) for user_id in users)
    thread_ids: list[str] = []
    recall_scores: list[float] = []
    quality_scores: list[float] = []

    for conversation in conversations:
        user_id = str(conversation["user_id"])
        conversation_id = str(conversation["id"])
        training_thread = f"{conversation_id}:training"
        thread_ids.append(training_thread)
        for message in conversation.get("turns", []):
            agent.reply(user_id, training_thread, str(message))

        for index, question in enumerate(conversation.get("recall_questions", [])):
            recall_thread = f"{conversation_id}:recall:{index}"
            thread_ids.append(recall_thread)
            answer = agent.reply(user_id, recall_thread, str(question["question"]))["response"]
            expected = [str(item) for item in question.get("expected_contains", [])]
            recall_scores.append(recall_points(answer, expected))
            quality_scores.append(heuristic_quality(answer, expected))

    agent_tokens = sum(agent.token_usage(thread_id) for thread_id in thread_ids)
    prompt_tokens = sum(agent.prompt_token_usage(thread_id) for thread_id in thread_ids)
    compactions = sum(agent.compaction_count(thread_id) for thread_id in thread_ids)
    memory_after = sum(agent.memory_file_size(user_id) for user_id in users)
    recall_average = sum(recall_scores) / len(recall_scores) if recall_scores else 0.0
    quality_average = sum(quality_scores) / len(quality_scores) if quality_scores else 0.0
    return BenchmarkRow(
        agent_name=agent_name,
        agent_tokens_only=agent_tokens,
        prompt_tokens_processed=prompt_tokens,
        recall_score=round(recall_average, 4),
        response_quality=round(quality_average, 2),
        memory_growth_bytes=max(0, memory_after - memory_before),
        compactions=compactions,
    )


def format_rows(rows: list[BenchmarkRow]) -> str:
    """Format benchmark rows as a stable Markdown table."""

    headers = (
        "Agent",
        "Agent tokens only",
        "Prompt tokens processed",
        "Cross-session recall",
        "Response quality",
        "Memory growth (bytes)",
        "Compactions",
    )
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        values = (
            row.agent_name,
            str(row.agent_tokens_only),
            str(row.prompt_tokens_processed),
            f"{row.recall_score:.2f}",
            f"{row.response_quality:.2f}",
            str(row.memory_growth_bytes),
            str(row.compactions),
        )
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def main() -> None:
    """Run both offline suites with isolated state and print comparison tables.

    Required benchmark sections:
    - Standard benchmark from `lab/raw-data/conversations.json`
    - Long-context stress benchmark from `lab/raw-data/advanced_long_context.json`

    Compare:
    - Baseline
    - Advanced

    Keep the same output columns as listed in README.md:
    - Agent tokens only
    - Prompt tokens processed
    - Cross-session recall
    - Response quality
    - Memory growth (bytes)
    - Compactions
    """

    config = load_config(Path(__file__).resolve().parents[2])

    suites = (
        ("Standard benchmark", config.data_dir / "conversations.json"),
        ("Long-context stress benchmark", config.data_dir / "advanced_long_context.json"),
    )
    for suite_name, path in suites:
        conversations = load_conversations(path)
        rows = []
        with tempfile.TemporaryDirectory(prefix="memory-lab-") as temp_dir:
            root = Path(temp_dir)
            baseline_config = replace(config, state_dir=root / "baseline")
            advanced_config = replace(config, state_dir=root / "advanced")
            baseline_config.state_dir.mkdir(parents=True, exist_ok=True)
            advanced_config.state_dir.mkdir(parents=True, exist_ok=True)
            baseline = BaselineAgent(baseline_config, force_offline=True)
            advanced = AdvancedAgent(advanced_config, force_offline=True)
            rows.append(run_agent_benchmark("Baseline", baseline, conversations, baseline_config))
            rows.append(run_agent_benchmark("Advanced", advanced, conversations, advanced_config))
        print(f"## {suite_name}\n")
        print(format_rows(rows))
        print()


if __name__ == "__main__":
    main()
