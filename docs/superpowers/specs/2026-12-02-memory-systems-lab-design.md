# Memory Systems Lab Design

## Intent

Complete the required offline Day18 Track3 lab so the two agents demonstrate distinct memory behavior, the benchmark measures both consistently, and the repository contains student-authored tests and reproducible evidence.

## Goals

- Implement CP1–CP4 in the editable starter modules while preserving their public interfaces.
- Complete the four personal tests in `lab/tests/student/test_agents.py` with meaningful assertions.
- Run the fixed checks and benchmark on clean temporary state, then document real results.
- Preserve frozen data, helpers, autograder, checker, and documentation.

## Non-goals and constraints

- Bonus live mode, confidence threshold, and decay are optional and out of scope.
- Offline responses and benchmark results must be deterministic and must not use network access.
- The agent must never receive `expected_contains`; only benchmark scoring may inspect it.
- No user identity was supplied, so the report filename and identifying fields remain placeholders until supplied.

## Approaches considered

1. **Implement the required offline system in the existing scaffold (chosen).** Reuse the shared estimator, profile store, compact manager, and agent interfaces. This matches the rubric, works without credentials, and is testable offline.
2. **Use live provider calls for agent behavior.** This adds credentials, nondeterminism, and external cost while weakening reproducibility; it is unnecessary for the 100 required points.
3. **Provide guidance only.** This would leave the requested lab incomplete after the user explicitly asked for implementation.

## Design

`memory_store.py` owns one deterministic token estimator, safe per-user Markdown persistence, conservative fact extraction with correction handling, and per-thread compact context. Baseline keeps only in-memory thread histories. Advanced composes persistent profiles with compact thread context and includes the exact context it uses in prompt accounting. `benchmark.py` runs both agents over identical suites, isolates suite state with temporary directories, asks each recall question in a new thread, and calculates the six contract metrics. Personal tests use isolated temporary state. The report will be completed from actual run output, with personal identity fields left for the user.

Offline recall should answer only facts supported by the current user's profile or thread context, and respond conservatively when no relevant fact exists. Memory growth is measured across all distinct users present in the suite.

## Verification

Run the frozen checker, each checkpoint's fixed tests, student tests, full suite, and the benchmark twice. Record actual outputs under `lab/results/`; do not alter frozen files or hand-edit logs.
