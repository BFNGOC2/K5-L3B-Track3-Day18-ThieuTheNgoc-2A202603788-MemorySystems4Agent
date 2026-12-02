# Memory Systems Lab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete CP1–CP5 of the required offline memory systems lab with reproducible evidence.

**Architecture:** Keep the scaffold interfaces and implement deterministic storage, thread memory, both agents, and benchmark metrics in their existing modules. Use isolated tests and temporary suite state; report only measurements produced by the completed implementation.

**Tech Stack:** Python 3.11+, pytest, standard-library JSON/tempfile/dataclasses/pathlib; existing offline helpers.

**Spec:** `docs/superpowers/specs/2026-12-02-memory-systems-lab-design.md`

## Global Constraints

- Preserve all interfaces and `LabConfig` fields.
- Core runs deterministically offline and requires no credentials, GPU, Redis, or vector database.
- Do not modify frozen files, raw data, helper modules, fixed tests, checker, dependency manifests, or frozen hash manifest.
- The agent never sees `expected_contains`; only metric scoring uses it.
- Baseline has thread-only memory; Advanced persists profile per user and compacts per thread.
- Compact context retains recent messages and prior summary; all counters include recall threads.
- Keep personal identity fields in the report as placeholders until the user supplies them.
- Bonus live mode, threshold confidence, and decay are optional and not part of the 100 required points.

## Review Focus

- User IDs containing traversal, separators, or drive prefixes cannot escape the profile root; test `test_profile_path_containment`.
- A failed or repeated compact preserves old summary facts and exact recent messages; test `test_repeated_compaction_preserves_earlier_stable_fact`.
- Corrections and nearby negated/noisy mentions do not restore stale facts; test `test_correction_questions_and_noise`.
- Identical thread IDs for two users do not share context; test `test_advanced_user_isolation`.
- Repeated benchmark runs start clean, count every recall thread, and keep expected facts out of the agent; test `test_benchmark_protocol_uses_fresh_recall_and_counts_all_threads`.

---

### Task 1: Personal behavior tests and CP1 memory primitives

**Files:**
- Modify: `lab/tests/student/test_agents.py`
- Modify: `lab/src/memory_store.py`
- Test: `lab/tests/autograder/test_lab.py` (read-only fixed tests)

**Interfaces:**
- Produces `estimate_tokens(text) -> int`, `UserProfileStore`, `extract_profile_updates(message) -> dict[str, str]`, `summarize_messages(messages, max_items=6) -> str`, and `CompactMemoryManager` per `docs/contracts.md`.

- [ ] Fill all four student tests with observable assertions and an isolated config helper.
- [ ] Run student and fixed CP1 tests to confirm failures originate in missing implementations.
- [ ] Implement shared token estimation, safe per-user CRUD, extraction/correction, summary, compaction and thread-scoped counters.
- [ ] Run CP1 autograder and the two CP1 student tests.

### Task 2: CP2 thread-only Baseline

**Files:**
- Modify: `lab/src/agent_baseline.py`
- Test: `lab/tests/autograder/test_lab.py` (fixed CP2 tests)
- Test: `lab/tests/student/test_agents.py::test_cross_session_recall`

**Interfaces:**
- Consumes the shared estimator.
- Produces `reply(user_id, thread_id, message) -> dict`, cumulative token and prompt counters, deterministic offline replies, and no persistent profile writes.

- [ ] Run fixed CP2 tests and the Baseline assertions to verify the missing behavior.
- [ ] Implement per-thread histories and deterministic answers grounded only in the selected thread.
- [ ] Count each user/assistant message once in agent tokens and actual retained history in each prompt.
- [ ] Run CP2 fixed tests and student checks.

### Task 3: CP3 persistent Advanced agent

**Files:**
- Modify: `lab/src/agent_advanced.py`
- Test: `lab/tests/autograder/test_lab.py` (fixed CP3 tests)
- Test: `lab/tests/student/test_agents.py::test_cross_session_recall`, `test_compact_reduces_prompt_load_on_long_thread`

**Interfaces:**
- Consumes `UserProfileStore`, `extract_profile_updates`, `CompactMemoryManager`, and the shared estimator.
- Produces persistent recall, conservative deterministic offline responses, per-user memory size, and per-thread prompt/token/compaction counters.

- [ ] Run fixed CP3 tests to establish the expected failures.
- [ ] Implement the order: extract and persist facts, append user, measure context once, respond, append assistant, and update counters.
- [ ] Include profile, summary, retained messages, and the current user message exactly once in prompt accounting.
- [ ] Run CP3 fixed tests and all four student tests.

### Task 4: CP4 scoring and benchmark runner

**Files:**
- Modify: `lab/src/benchmark.py`
- Test: `lab/tests/autograder/test_lab.py` (fixed CP4 tests)

**Interfaces:**
- Consumes both datasets and the common agent APIs.
- Produces `BenchmarkRow`, recall/quality functions, isolated suite runner, and two formatted comparison tables with six metrics.

- [ ] Run fixed CP4 tests to confirm missing functionality.
- [ ] Implement JSON loading, NFC/casefold recall scoring (0/0.5/1), and a documented bounded 0–5 quality heuristic.
- [ ] Run conversations in order; ask each recall in a fresh thread; include every thread in counters; measure profile bytes across all distinct suite users.
- [ ] Use a fresh temporary state directory for each agent and suite; never pass expected answers to the agent.
- [ ] Run CP4 fixed tests and run the full benchmark twice to compare outputs.

### Task 5: Evidence and report

**Files:**
- Modify: `report/individual/MSSV_HoTen.md` (keep filename until identity is supplied)
- Create: `lab/results/pytest-core.txt`
- Create: `lab/results/pytest-student.txt`
- Create: `lab/results/benchmark.txt`

- [ ] Run frozen checker, autograder, student tests, full test suite, and benchmark; preserve real command output and exit codes.
- [ ] Run benchmark a second time and confirm deterministic output.
- [ ] Fill the report with actual tables, design, formulas, trade-offs, limitations, verification, and AI/source disclosure; leave only name/MSSV/repo commit fields for user-specific values.
- [ ] Run frozen checker again and inspect `git status` to ensure only allowed files changed.

### Task 6: Final review

- [ ] Review code against the contracts and rubric, especially fact corrections, stale facts, per-user/thread isolation, prompt counting, benchmark state, and frozen-file integrity.
- [ ] Fix any critical issue with a failing test first, rerun relevant tests and full suite, then record remaining limitations in the report.
