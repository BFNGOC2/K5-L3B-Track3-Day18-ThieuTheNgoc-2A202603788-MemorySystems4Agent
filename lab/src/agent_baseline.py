from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from config import LabConfig, load_config
from memory_store import PROFILE_FIELDS, estimate_tokens, extract_profile_updates


@dataclass
class SessionState:
    messages: list[dict[str, str]] = field(default_factory=list)
    token_usage: int = 0
    prompt_tokens_processed: int = 0


class BaselineAgent:
    """Offline comparison agent with history scoped to a user and thread.

    Requirements:
    - Within-session memory only
    - No persistent `User.md`
    - Should forget long-term facts across new threads
    """

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.sessions: dict[str, SessionState] = {}
        self._context_keys_by_thread: dict[str, set[str]] = {}

        # (Tuỳ chọn, bonus) bật live mode khi config cho phép, ví dụ:
        # if not force_offline and self.config.live_mode:
        #     self.langchain_agent = self._maybe_build_langchain_agent()
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        """Return an offline reply and update the thread's counters.

        Pseudocode:
        - If a live agent exists, call the live path.
        - Otherwise use a deterministic offline path.

        Return contract (dùng chung cho benchmark và chấm tự động):
        - trả về `dict` có ít nhất key `"response"` (str): câu trả lời của agent
        - có thể thêm key khác, ví dụ `"prompt_tokens"`, `"mode"`
        """

        # The required baseline is deliberately deterministic and offline. User identity
        # does not select memory; only this thread's message history is available.
        context_key = self._context_key(user_id, thread_id)
        self._context_keys_by_thread.setdefault(thread_id, set()).add(context_key)
        return self._reply_offline(user_id, thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        return sum(self.sessions[key].token_usage for key in self._context_keys_by_thread.get(thread_id, set()))

    def prompt_token_usage(self, thread_id: str) -> int:
        return sum(
            self.sessions[key].prompt_tokens_processed
            for key in self._context_keys_by_thread.get(thread_id, set())
        )

    def compaction_count(self, thread_id: str) -> int:
        # Baseline has no compact memory.
        return 0

    def memory_file_size(self, user_id: str) -> int:
        # Baseline has no persistent memory file, so memory growth is always 0.
        return 0

    @staticmethod
    def _context_key(user_id: str, thread_id: str) -> str:
        return f"{user_id}\x00{thread_id}"

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        """Generate a deterministic reply from the current thread history.

        Suggested behavior:
        - Store the new user message in the session
        - Generate a short deterministic reply
        - Update token counts
        - Never remember facts across different thread ids
        """

        state = self.sessions.setdefault(self._context_key(user_id, thread_id), SessionState())
        state.messages.append({"role": "user", "content": message})
        # This baseline has no hidden system prompt: its complete prompt is the messages
        # it retained for this thread, including the current user message exactly once.
        prompt_tokens = sum(estimate_tokens(item["content"]) for item in state.messages)
        state.prompt_tokens_processed += prompt_tokens
        response = self._offline_response(state.messages, message)
        state.messages.append({"role": "assistant", "content": response})
        state.token_usage += estimate_tokens(message) + estimate_tokens(response)
        return {"response": response, "prompt_tokens": prompt_tokens, "mode": "offline"}

    @staticmethod
    def _offline_response(messages: list[dict[str, str]], prompt: str) -> str:
        facts: dict[str, str] = {}
        for item in messages:
            if item["role"] == "user":
                facts.update(extract_profile_updates(item["content"]))

        lowered = prompt.casefold()
        requested: list[str] = []
        if any(term in lowered for term in ("tên", "là ai", "biết ")):
            requested.append("name")
        if any(term in lowered for term in ("ở đâu", "nơi ở", "đang ở", "còn ở")):
            requested.append("location")
        if any(term in lowered for term in ("nghề", "công việc", "làm gì")):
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

        parts = [f"{PROFILE_FIELDS[key]}: {facts[key]}" for key in dict.fromkeys(requested) if facts.get(key)]
        return "; ".join(parts) if parts else "Mình đã ghi nhận."

    def _maybe_build_langchain_agent(self):
        """TUỲ CHỌN (bonus live mode) — bỏ qua được nếu chỉ làm offline.

        Optionally wire `create_agent` + `InMemorySaver` here.

        Use `build_chat_model(self.config.model)` so the baseline can run with any supported provider.
        """

        # Live mode is optional; the required baseline remains deterministic/offline.
        return None
