from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from config import LabConfig, load_config
from memory_store import PROFILE_FIELDS, CompactMemoryManager, UserProfileStore, estimate_tokens, extract_profile_updates
from vi_text import split_sentences


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


class AdvancedAgent:
    """Offline agent combining per-thread context and persistent per-user profiles.

    Required memory layers:
    1. within-session memory
    2. persistent `User.md`
    3. compact memory for long threads
    """

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(
            threshold_tokens=self.config.compact_threshold_tokens,
            keep_messages=self.config.compact_keep_messages,
        )
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self._context_keys_by_thread: dict[str, set[str]] = {}

        # (Tuỳ chọn, bonus) bật live mode khi config cho phép, ví dụ:
        # if not force_offline and self.config.live_mode:
        #     self.langchain_agent = self._maybe_build_langchain_agent()
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        """Return a deterministic offline response and update memory counters.

        Return contract (dùng chung cho benchmark và chấm tự động):
        - trả về `dict` có ít nhất key `"response"` (str): câu trả lời của agent
        - có thể thêm key khác, ví dụ `"prompt_tokens"`, `"mode"`
        """

        return self._reply_offline(user_id, thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        return sum(self.thread_tokens.get(key, 0) for key in self._context_keys_by_thread.get(thread_id, set()))

    def prompt_token_usage(self, thread_id: str) -> int:
        return sum(
            self.thread_prompt_tokens.get(key, 0)
            for key in self._context_keys_by_thread.get(thread_id, set())
        )

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return sum(
            self.compact_memory.compaction_count(key)
            for key in self._context_keys_by_thread.get(thread_id, set())
        )

    @staticmethod
    def _context_key(user_id: str, thread_id: str) -> str:
        return f"{user_id}\x00{thread_id}"

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        """Persist facts, compact context, account prompt usage, and reply.

        Pseudocode:
        1. Extract stable profile facts from the incoming message.
        2. Persist those facts into `User.md`.
        3. Append the message into compact memory.
        4. Estimate prompt-context load from `User.md` + summary + recent messages.
        5. Generate a response that can answer long-term recall questions.
        6. Append the assistant reply and update token counters.
        """

        context_key = self._context_key(user_id, thread_id)
        self._context_keys_by_thread.setdefault(thread_id, set()).add(context_key)
        self._persist_updates(user_id, extract_profile_updates(message))
        self.compact_memory.append(context_key, "user", message)
        prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id)
        self.thread_prompt_tokens[context_key] = self.thread_prompt_tokens.get(context_key, 0) + prompt_tokens
        response = self._offline_response(user_id, thread_id, message)
        self.compact_memory.append(context_key, "assistant", response)
        self.thread_tokens[context_key] = self.thread_tokens.get(context_key, 0) + (
            estimate_tokens(message) + estimate_tokens(response)
        )
        return {"response": response, "prompt_tokens": prompt_tokens, "mode": "offline"}

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        """Estimate the profile and compact context sent for one turn.

        Hint:
        - Include `User.md`
        - Include compact summary text
        - Include recent kept messages
        """

        profile = self.profile_store.read_text(user_id)
        context = self.compact_memory.context(self._context_key(user_id, thread_id))
        messages = context["messages"]
        assert isinstance(messages, list)
        # The current user message was appended before this call, so it is already counted.
        return estimate_tokens(profile) + estimate_tokens(str(context["summary"])) + sum(
            estimate_tokens(str(item["content"])) for item in messages
        )

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        """Answer supported profile recall questions deterministically.

        Make sure the advanced agent can answer questions like:
        - "Mình tên gì?"
        - "Hiện tại mình làm nghề gì?"
        - "Nhắc lại style trả lời mình thích"
        - questions in the long stress dataset
        """

        context = self.compact_memory.context(self._context_key(user_id, thread_id))
        recent_messages = context["messages"]
        assert isinstance(recent_messages, list)
        history: list[str] = []
        for line in str(context["summary"]).splitlines():
            role, separator, content = line.partition(": ")
            if separator and role == "user" and content != message:
                history.append(content)
        for item in recent_messages:
            if item["role"] == "user" and item["content"] != message:
                history.append(str(item["content"]))

        # Recover facts from this thread when they are useful there, then let the
        # persistent profile override them with the latest cross-session value.
        facts: dict[str, str] = {}
        for content in history:
            facts.update(extract_profile_updates(content))
        facts.update(self._read_profile(user_id))
        lowered = message.casefold()
        requested: list[str] = []
        if any(term in lowered for term in ("tên", "là ai", "biết ")):
            requested.append("name")
        if any(term in lowered for term in ("ở đâu", "nơi ở", "đang ở", "còn ở", "sống ở", "nơi mình")):
            requested.append("location")
        if any(term in lowered for term in ("nghề", "công việc", "làm gì", "nghề nghiệp")):
            requested.append("profession")
        if any(term in lowered for term in ("style", "kiểu trả lời", "bullet", "trả lời")):
            requested.append("response_style")
        if any(term in lowered for term in ("đồ uống", "uống gì")):
            requested.append("favorite_drink")
        if any(term in lowered for term in ("món ăn", "món gì")):
            requested.append("favorite_food")
        if any(term in lowered for term in ("nuôi", "thú cưng", "con gì")):
            requested.append("pet")
        if any(term in lowered for term in ("mối quan tâm", "quan tâm", "kỹ thuật", "python", "ai")):
            requested.append("interests")

        parts = [
            f"{PROFILE_FIELDS[key]}: {facts[key]}"
            for key in dict.fromkeys(requested)
            if facts.get(key)
        ]
        if parts:
            return "; ".join(parts)
        contextual_answer = self._retrieve_thread_detail(message, history)
        if contextual_answer:
            return contextual_answer
        return "Mình chưa có thông tin đó trong hồ sơ hiện tại."

    @staticmethod
    def _retrieve_thread_detail(question: str, history: list[str]) -> str:
        stop_words = {
            "mình", "tôi", "bạn", "của", "là", "thì", "đang", "hiện", "tại", "nào", "gì", "đâu",
            "cho", "giúp", "với", "nhắc", "lại", "trong", "thread", "nhé", "một", "và", "hay",
        }
        terms = {
            token
            for token in re.findall(r"[\wÀ-ỹ]+", question.casefold())
            if len(token) >= 2 and token not in stop_words
        }
        if not terms:
            return ""

        best_sentence = ""
        best_score = 0
        for content in history:
            for sentence in split_sentences(content):
                words = set(re.findall(r"[\wÀ-ỹ]+", sentence.casefold()))
                score = len(terms & words)
                if score > best_score:
                    best_score = score
                    best_sentence = sentence
        return f"Trong thread này, bạn đã nói: {best_sentence}" if best_score else ""

    def _read_profile(self, user_id: str) -> dict[str, str]:
        facts: dict[str, str] = {}
        for line in self.profile_store.read_text(user_id).splitlines():
            if line.startswith("- **") and ":** " in line:
                key, value = line[4:].split(":** ", 1)
                if key in PROFILE_FIELDS:
                    facts[key] = value.strip()
        return facts

    def _persist_updates(self, user_id: str, updates: dict[str, str]) -> None:
        if not updates:
            return
        facts = self._read_profile(user_id)
        for key, value in updates.items():
            if key in {"interests", "response_style"} and facts.get(key):
                values = [item.strip() for item in facts[key].split(",") if item.strip()]
                for item in value.split(","):
                    item = item.strip()
                    if item and item.casefold() not in {existing.casefold() for existing in values}:
                        values.append(item)
                facts[key] = ", ".join(values)
            else:
                facts[key] = value
        lines = ["# User profile", ""]
        lines.extend(
            f"- **{key}:** {facts[key]}"
            for key in PROFILE_FIELDS
            if facts.get(key)
        )
        self.profile_store.write_text(user_id, "\n".join(lines) + "\n")

    def _maybe_build_langchain_agent(self):
        """TUỲ CHỌN (bonus live mode) — bỏ qua được nếu chỉ làm offline.

        Wire a live agent with tools and compact middleware.

        High-level design:
        - `build_chat_model(self.config.model)` for the selected provider
        - `InMemorySaver` for short-term thread state
        - tool to read `User.md`
        - tool to write/edit `User.md`
        - dynamic prompt that injects profile memory
        - summarization middleware for long threads
        """

        # Live mode is optional; required evaluation stays deterministic and offline.
        return None
