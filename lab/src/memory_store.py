from __future__ import annotations

import base64
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from vi_text import find_known_locations, normalize_text, split_sentences


# Stable fields used by the offline profile and by cross-session recall.
PROFILE_FIELDS = {
    "name": "Tên",
    "location": "Nơi ở hiện tại",
    "profession": "Nghề nghiệp hiện tại",
    "response_style": "Style trả lời mong muốn",
    "interests": "Mối quan tâm kỹ thuật",
    "favorite_drink": "Đồ uống yêu thích",
    "favorite_food": "Món ăn yêu thích",
    "pet": "Thú cưng",
}


def estimate_tokens(text: str) -> int:
    """Return a deterministic character-based token estimate shared by both agents."""

    stripped = (text or "").strip()
    return math.ceil(len(stripped) / 4) if stripped else 0


@dataclass
class UserProfileStore:
    """Persistent per-user Markdown profiles with paths contained under ``root_dir``."""

    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        value = str(user_id)
        if not value or "\x00" in value:
            raise ValueError("user_id must be a non-empty string without NUL bytes")
        # URL-safe base64 is reversible and avoids traversal, separator, and collision issues.
        encoded = base64.urlsafe_b64encode(value.encode("utf-8")).decode("ascii").rstrip("=")
        root = self.root_dir.resolve()
        candidate = root / f"u_{encoded}" / "User.md"
        try:
            candidate.resolve().relative_to(root)
        except ValueError as exc:
            raise ValueError("user profile path escapes the configured root") from exc
        return candidate

    def read_text(self, user_id: str) -> str:
        path = self.path_for(user_id)
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        current = self.read_text(user_id)
        if not search_text or search_text not in current:
            return False
        self.write_text(user_id, current.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        path = self.path_for(user_id)
        return path.stat().st_size if path.is_file() else 0


_NAME_RE = re.compile(r"\b(?:tên\s+(?:của\s+mình\s+)?là|mình\s+tên\s+là)\s+([^,.!?;\n]+)", re.IGNORECASE)
_ROLE_RE = re.compile(
    r"\b((?:[\wÀ-ỹ]+\s+){0,3}(?:engineer|developer|scientist|analyst|manager|designer|architect|researcher))\b",
    re.IGNORECASE,
)
_DRINKS = ("cà phê sữa đá", "cà phê", "trà", "nước ép", "matcha")
_FOODS = ("mì quảng", "phở", "bún bò", "bánh mì", "cơm tấm")
_TECH_TERMS = ("Python", "AI ứng dụng", "AI agent", "AI", "MLOps", "RAG", "benchmark", "memory architecture")


def _clean_value(value: str) -> str:
    return normalize_text(value).strip(" \t,.;:!?\"'“”")


def _location_from_sentence(sentence: str) -> str | None:
    lowered = sentence.casefold()
    locations = find_known_locations(sentence)
    candidates: list[tuple[str, int]] = []
    for location, position in locations:
        prefix = lowered[max(0, position - 30) : position]
        if re.search(r"(?:không\s+còn|không)\s+(?:sống\s+)?ở\s*$", prefix):
            continue
        next_comma = sentence.find(",", position)
        nearby = lowered[position : next_comma if next_comma >= 0 else len(sentence)]
        if any(term in nearby for term in ("chỉ là nơi", "đi họp", "bay ra họp")):
            continue
        # Work locations are temporary unless the user explicitly identifies them as
        # their current residence in the same sentence.
        if "đang làm việc ở" in prefix and not any(term in lowered for term in ("nơi ở", "chuyển sang sống", "hiện ở")):
            continue
        positive_cues = ("sống ở", "đang ở", "hiện ở", "mình ở", "vẫn ở", "nơi ở", "chuyển sang", "ở giai đoạn này")
        if not any(cue in prefix for cue in positive_cues):
            continue
        candidates.append((location, position))
    if not candidates:
        return None
    return candidates[-1][0]


def extract_profile_updates(message: str) -> dict[str, str]:
    """Extract conservative, stable profile facts from Vietnamese statements.

    Questions and explicitly negated/noisy facts are ignored. When a correction
    supplies a replacement fact, the later affirmative value is returned.
    """

    updates: dict[str, str] = {}
    for sentence in split_sentences(normalize_text(message)):
        lowered = sentence.casefold()
        query_starts = ("nhắc lại", "hãy nhắc", "bạn có thể nhắc", "bạn biết", "mình tên gì", "mình nuôi con gì", "bạn thử nhớ", "tóm tắt", "mô tả", "kể lại", "cho biết")
        query_phrases = ("nhắc lại", "nhắc giúp mình", "đồ uống yêu thích của mình là gì", "món ăn yêu thích của mình là gì", "nơi ở hiện tại của mình", "mình có sống ở")
        if "?" in sentence or lowered.startswith(query_starts) or any(term in lowered for term in query_phrases):
            continue

        name_match = _NAME_RE.search(sentence)
        if name_match:
            name = _clean_value(name_match.group(1))
            if name:
                updates["name"] = name

        location = _location_from_sentence(sentence)
        if location:
            updates["location"] = location

        # Do not let a joke or an explicit old-job correction become the new role.
        role_matches = list(_ROLE_RE.finditer(sentence))
        for role_match in role_matches:
            clause_start = max(sentence.rfind(",", 0, role_match.start()), sentence.rfind(";", 0, role_match.start())) + 1
            clause = sentence[clause_start : role_match.end()].casefold()
            if any(term in clause for term in ("chỉ là câu đùa", "chỉ là đùa", "không còn làm", "không còn là", "đừng nói", "không phải")):
                continue
            role_words = role_match.group(1).split()
            stop_prefixes = {"mình", "tôi", "đang", "làm", "là", "vẫn", "sang", "chuyển", "của", "nghề", "giờ", "không", "còn"}
            while role_words and role_words[0].casefold() in stop_prefixes:
                role_words.pop(0)
            if role_words:
                updates["profession"] = " ".join(role_words)

        if any(term in lowered for term in ("style", "trả lời", "bullet", "câu trả lời")):
            if any(term in lowered for term in ("muốn", "thích", "ưu tiên", "hãy trả lời", "giữ nguyên", "nhấn")):
                style_bits = []
                if "ngắn" in lowered or "gọn" in lowered:
                    style_bits.append("ngắn gọn")
                for term in ("3 bullet", "bullet", "ví dụ thực chiến", "ví dụ thực tế", "trade-off", "rõ ý"):
                    if term in lowered and term not in style_bits:
                        style_bits.append(term)
                if style_bits:
                    updates["response_style"] = ", ".join(dict.fromkeys(style_bits))

        if any(term in lowered for term in ("quan tâm", "thích", "đang học", "đang đọc", "mối quan tâm")):
            found = [term for term in _TECH_TERMS if term.casefold() in lowered]
            if found:
                updates["interests"] = ", ".join(found)

        for drink in sorted(_DRINKS, key=len, reverse=True):
            if drink in lowered and any(term in lowered for term in ("đồ uống yêu thích", "vẫn uống", "thích", "uống")):
                updates["favorite_drink"] = drink
                break
        for food in _FOODS:
            if food in lowered and any(term in lowered for term in ("món ăn yêu thích", "món ruột", "món ăn", "mình ăn")):
                updates["favorite_food"] = food

        if "corgi" in lowered and any(term in lowered for term in ("nuôi", "con corgi", "thú cưng")):
            updates["pet"] = "corgi"
        elif "nuôi" in lowered and "tên" in lowered:
            pet = re.search(r"nuôi\s+(?:một\s+)?(?:bé\s+)?([\wÀ-ỹ-]+)", sentence, re.IGNORECASE)
            if pet:
                updates["pet"] = _clean_value(pet.group(1))

    return updates


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    """Create a bounded summary, prioritizing earlier summary facts and deduplicating text."""

    if max_items <= 0:
        return ""
    candidates: list[str] = []
    for message in messages:
        content = normalize_text(message.get("content", ""))
        if not content:
            continue
        # Split long turns into sentences before truncating, so a compact can retain facts
        # near the start of a message instead of merely keeping an arbitrary character tail.
        sentence = " ".join(split_sentences(content)[:2])
        if len(sentence) > 180:
            sentence = sentence[:177].rstrip() + "..."
        line = f"{message.get('role', 'user')}: {sentence}"
        if line not in candidates:
            candidates.append(line)
    selected = candidates[:max_items]
    return "\n".join(selected)


@dataclass
class CompactMemoryManager:
    """Keep recent messages in full and compact older thread history into a summary."""

    threshold_tokens: int
    keep_messages: int
    state: dict[str, dict[str, object]] = field(default_factory=dict)

    def append(self, thread_id: str, role: str, content: str) -> None:
        thread = self.state.setdefault(
            thread_id, {"messages": [], "summary": "", "compactions": 0}
        )
        messages = thread["messages"]
        assert isinstance(messages, list)
        messages.append({"role": role, "content": content})

        summary = str(thread["summary"])
        current_tokens = estimate_tokens(summary) + sum(
            estimate_tokens(item["content"]) for item in messages
        )
        keep = max(0, self.keep_messages)
        if current_tokens > max(0, self.threshold_tokens) and len(messages) > keep:
            old_count = len(messages) - keep
            old_messages = messages[:old_count]
            # Feed previous summary entries as entries, not as one wrapped message: the
            # latter would repeatedly prefix and truncate the original stable facts.
            previous_entries = []
            if summary:
                for line in summary.splitlines():
                    role, separator, content = line.partition(": ")
                    previous_entries.append(
                        {"role": role if separator else "summary", "content": content if separator else line}
                    )
            summary_inputs = previous_entries + old_messages
            thread["summary"] = summarize_messages(summary_inputs, max_items=6)
            thread["messages"] = messages[old_count:]
            thread["compactions"] = int(thread["compactions"]) + 1

    def context(self, thread_id: str) -> dict[str, object]:
        thread = self.state.get(thread_id)
        if thread is None:
            return {"messages": [], "summary": "", "compactions": 0}
        return {
            "messages": [dict(message) for message in thread["messages"]],
            "summary": str(thread["summary"]),
            "compactions": int(thread["compactions"]),
        }

    def compaction_count(self, thread_id: str) -> int:
        return int(self.state.get(thread_id, {}).get("compactions", 0))
