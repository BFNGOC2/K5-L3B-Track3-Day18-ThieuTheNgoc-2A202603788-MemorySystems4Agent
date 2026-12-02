from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import CompactMemoryManager, UserProfileStore, extract_profile_updates


def make_config(tmp_path: Path):
    """Build a deterministic config whose persistent state is test-local."""

    config = load_config(tmp_path)
    return replace(
        config,
        state_dir=tmp_path / "state",
        compact_threshold_tokens=80,
        compact_keep_messages=2,
        live_mode=False,
    )


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    store = UserProfileStore(tmp_path / "profiles")

    assert store.read_text("alice") == ""
    path = store.write_text("alice", "Nơi ở: Huế; đồ uống: trà.")
    store.write_text("bob", "Nơi ở: Đà Lạt.")

    assert path == store.path_for("alice")
    assert store.edit_text("alice", "Huế", "Đà Nẵng") is True
    assert store.read_text("alice") == "Nơi ở: Đà Nẵng; đồ uống: trà."
    assert store.edit_text("alice", "không có", "thay") is False
    assert store.read_text("bob") == "Nơi ở: Đà Lạt."
    assert store.file_size("alice") == len(store.read_text("alice").encode("utf-8"))


def test_extraction_skips_unpunctuated_recall_and_stale_facts() -> None:
    assert extract_profile_updates("Nhắc lại style trả lời mình thích và đồ uống yêu thích của mình.") == {}
    assert extract_profile_updates("Sang thread mới rồi, nhắc lại giúp mình tên và style trả lời mình thích.") == {}
    assert extract_profile_updates("Mình nuôi con gì.") == {}
    assert extract_profile_updates("Tóm tắt mối quan tâm kỹ thuật AI của mình.") == {}
    updates = extract_profile_updates(
        "Đồ uống yêu thích là cà phê sữa đá. Mình không còn làm backend engineer nữa, giờ chuyển sang MLOps engineer."
    )
    assert updates["favorite_drink"] == "cà phê sữa đá"
    assert updates["profession"] == "MLOps engineer"
    corrected = extract_profile_updates(
        "Bạn nhớ là mình làm MLOps engineer chứ không còn là backend engineer nữa nhé."
    )
    assert corrected["profession"] == "MLOps engineer"
    corrected = extract_profile_updates("Mình là backend engineer, không phải data engineer.")
    assert corrected["profession"] == "backend engineer"


def test_compact_trigger(tmp_path: Path) -> None:
    manager = CompactMemoryManager(threshold_tokens=40, keep_messages=2)
    manager.append("thread-a", "user", "Thông tin cũ quan trọng. " * 30)
    manager.append("thread-a", "assistant", "Đã ghi nhận. " * 30)
    manager.append("thread-a", "user", "Tin nhắn gần nhất một.")
    manager.append("thread-a", "assistant", "Tin nhắn gần nhất hai.")

    context = manager.context("thread-a")
    assert context["compactions"] > 0
    assert context["summary"].strip()
    assert context["messages"] == [
        {"role": "user", "content": "Tin nhắn gần nhất một."},
        {"role": "assistant", "content": "Tin nhắn gần nhất hai."},
    ]
    assert manager.compaction_count("thread-b") == 0


def test_cross_session_recall(tmp_path: Path) -> None:
    baseline_config = make_config(tmp_path / "baseline")
    baseline = BaselineAgent(baseline_config, force_offline=True)
    baseline.reply("person", "learn", "Mình tên là Lan Anh.")
    assert "lan anh" in baseline.reply("person", "learn", "Mình tên gì?")["response"].casefold()
    assert "lan anh" not in baseline.reply("person", "fresh", "Mình tên gì?")["response"].casefold()
    assert "ai" not in baseline.reply("person", "fresh", "Tóm tắt mối quan tâm kỹ thuật AI của mình.")["response"].casefold()
    assert baseline.memory_file_size("person") == 0
    baseline.reply("alice", "shared-id", "Mình tên là Alice.")
    assert "alice" not in baseline.reply("bob", "shared-id", "Mình tên gì?")["response"].casefold()

    advanced_config = make_config(tmp_path / "advanced")
    advanced = AdvancedAgent(advanced_config, force_offline=True)
    advanced.reply("person", "learn", "Mình tên là Lan Anh.")
    advanced.reply("person", "learn", "Mình muốn câu trả lời theo dạng 3 bullet ngắn, có ví dụ thực chiến.")
    advanced.reply("person", "learn", "Khi trả lời, hãy ưu tiên trade-off.")
    advanced.reply("alice", "shared-id", "Mình tên là Alice.")
    assert "alice" not in advanced.reply("bob", "shared-id", "Mình tên gì?")["response"].casefold()
    restarted = AdvancedAgent(advanced_config, force_offline=True)
    answer = restarted.reply("person", "fresh", "Mình tên gì và thích style trả lời nào?")["response"].casefold()

    assert restarted.memory_file_size("person") > 0
    assert "lan anh" in answer and "3 bullet" in answer and "trade-off" in answer


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)

    for index in range(36):
        message = ("Bối cảnh dài về một hệ thống phần mềm và các quyết định kỹ thuật. " * 10) + str(index)
        baseline.reply("reader", "long", message)
        advanced.reply("reader", "long", message)

    assert advanced.compaction_count("long") > 0
    assert 0 < advanced.prompt_token_usage("long") < baseline.prompt_token_usage("long")


def test_advanced_uses_thread_context_for_unprofiled_details(tmp_path: Path) -> None:
    agent = AdvancedAgent(make_config(tmp_path), force_offline=True)
    agent.reply("person", "project", "Dự án hiện tại của mình là di chuyển cơ sở dữ liệu Atlas.")

    answer = agent.reply("person", "project", "Dự án hiện tại của mình là gì?")["response"].casefold()
    assert "atlas" in answer
