# Runtime provider readiness tasks

**Design**: [design.md](design.md)
**Execution protocol**: TLC Execute, with ordinary repo tools and isolated fakes. Sol orchestrates. The operator authorized `--provider openai` for implementation, independent review and QA starting with T1 in this isolated worktree. Use OpenCode as the harness and resolve each role before dispatch. Do not edit or stage consumer, global or worktree-local harness configuration.

## Test Coverage Matrix

| Layer | Test type | Coverage | Location |
| --- | --- | --- | --- |
| Environment/dispatch | integration | Missing harness, adapter or required runtime blocks only affected tasks; ready and disabled paths preserve behavior. | `tests/test_environment.py`, `tests/test_runtime_preflight.py` |
| Cloud/local readiness | unit | Spec outcomes and edge cases, fake clock/transports, no-call assertions on forbidden operations and ineligible routes. | `tests/test_runtime_readiness.py`, `tests/test_runtime_ollama.py` |
| Checkpoint/evidence | integration | Parallel claims, interruption and resume, failures, stale fingerprint and independent verifier. | `tests/test_runtime_checkpoint.py`, `tests/test_runtime_evidence.py` |
| Pilot/reporting | integration | Opt-in/out, sanitized reports, observed readiness and compatible resume. | `tests/test_runtime_pilot.py`, `validation.md` |

Tests follow the stdlib `unittest` convention in `tests/test_environment.py`, `tests/test_model_router.py`, `tests/test_routing_recovery.py` and `tests/test_agent_kit.py`. Gate selection follows the generic framework profile and `core/verification.md`; no configured formatter was found.

## Gate Check Commands

| Gate | Command |
| --- | --- |
| Full preflight | `python3 tests/test_environment.py && python3 tests/test_runtime_preflight.py` |
| Quick readiness | `python3 tests/test_runtime_readiness.py` |
| Full readiness integration | `python3 tests/test_runtime_readiness.py && python3 tests/test_routing_recovery.py` |
| Quick Ollama | `python3 tests/test_runtime_ollama.py` |
| Full checkpoint | `python3 tests/test_runtime_checkpoint.py` |
| Full evidence | `python3 tests/test_runtime_checkpoint.py && python3 tests/test_runtime_evidence.py` |
| Build/pilot | `python3 scripts/validate_framework.py && python3 -m unittest discover -s tests -p 'test_runtime_*.py'`; separately record the isolated pilot commands, exit statuses and observed readiness. |

Before each atomic Conventional Commit, run TLC `check_commit.py`. Capture actual focused RED and GREEN output with exit codes, no skips or weakened assertions. Record gated task and spec traceability in the same commit. The final independent verifier runs fresh spec-anchored checks and scratch discrimination, writes `validation.md`, and must pass TLC `validate_state.py` before the feature can close.

## Execution Plan

### Phase 1: Task preflight and provider readiness

```text
T1 -> T2 -> T3
```

### Phase 2: Opt-in Ollama

```text
T3 -> T4
```

### Phase 3: Resumable execution and evidence

```text
T4 -> T5 -> T6
```

### Phase 4: Isolated pilot

```text
T6 -> T7
```

## Task Breakdown

### Phase 1: Task preflight and provider readiness

### T1: Extend dispatch preflight for declared task runtimes
**Where**: `state/environment.py`
**Owned paths**: `state/environment.py`, `state/activity.py`, `tests/test_runtime_preflight.py`
**Depends on**: None
**Complexity**: MEDIUM
**Risk**: MEDIUM
**Requirement**: REQ-01
**Done when**: Fake harness/config/runtime failures report distinct stable reasons and actionable remedies. Unaffected tasks still run. No repair, arbitrary test command execution, or cloud call during preflight.
**Tests**: integration
**Gate**: full
**First gate**: python3 tests/test_runtime_preflight.py
**Status**: Complete
**Evidence**: Behavioral RED: two `HARNESS_UNAVAILABLE` errors when preflight ran after command construction. GREEN: 9 preflight and 9 activity tests, exit 0; independent operator repeated both suites via Python 3.14 unittest discovery, 9 + 9, exit 0, with matching source and preflight test hashes. Independent review and QA accepted.

### T2: Classify synthetic probe readiness and quota cooldowns
**Where**: `state/runtime_readiness.py`
**Owned paths**: `state/runtime_readiness.py`, `tests/test_runtime_readiness.py`
**Depends on**: T1
**Complexity**: MEDIUM
**Risk**: MEDIUM
**Requirement**: REQ-02, REQ-03
**Done when**: Discovery cannot confer readiness. Fakes prove a fixed no-tools payload, sanitized output, explicit authorization, HTTP-date/delta expiry, verified group suppression and isolation of unknown-scope 429. No provider calls run in tests.
**Tests**: unit
**Gate**: quick
**First gate**: python3 tests/test_runtime_readiness.py
**Status**: Complete
**Evidence**: Behavioral RED: 2 same-model isolation failures out of 10; GREEN: 10 passed, exit 0. Independent operator reran the exact suite on Python 3.14 with matching source/test hashes; independent review and QA accepted. The synthetic pilot is component evidence only, not integrated failover.

### T3: Select a bounded, approved responsive route
**Where**: `state/activity.py`
**Owned paths**: `state/activity.py`, `state/runtime_readiness.py`, `tests/test_runtime_readiness.py`, `tests/test_routing_recovery.py`
**Depends on**: T2
**Complexity**: HIGH
**Risk**: HIGH
**Requirement**: REQ-02, REQ-03, REQ-04
**Done when**: Stubbed execution filters role, capability and cost before cache/probe, caps attempts/concurrency/deadline, reuses only fresh scoped entries and invalidates on expiry, credential generation changes, tool preflight failure or first transient real-call failure. Disabled mode preserves existing behavior.
**Tests**: integration
**Gate**: full
**First gate**: python3 tests/test_runtime_readiness.py
**Status**: Pending

### Phase 2: Opt-in Ollama

### T4: Offer one eligible already-loaded local executor
**Where**: `state/runtime_ollama.py`
**Owned paths**: `state/runtime_ollama.py`, `state/runtime_readiness.py`, `state/activity.py`, `tests/test_runtime_ollama.py`
**Depends on**: T3
**Complexity**: HIGH
**Risk**: HIGH
**Requirement**: REQ-05, REQ-06, REQ-07
**Done when**: Fakes prove offline/unloaded/unknown memory never trigger inference, start, installation or loading; eligible loaded developer route runs once under exclusive slot. Nondeveloper roles cannot select it. Exhaustion emits typed blocker and known retry time without broadening selection.
**Tests**: unit
**Gate**: quick
**First gate**: python3 tests/test_runtime_ollama.py
**Status**: Pending

### Phase 3: Resumable execution and evidence

### T5: Persist a compatible checkpoint and exclusive dispatch claim
**Where**: `state/runtime_checkpoint.py`
**Owned paths**: `state/runtime_checkpoint.py`, `state/activity.py`, `tests/test_runtime_checkpoint.py`
**Depends on**: T4
**Complexity**: HIGH
**Risk**: HIGH
**Requirement**: REQ-08
**Done when**: Tests cover interruption, capacity and reviewer waits, compatible resume with stable dispatch key, incompatible fingerprint and simultaneous claim with exactly one winner. Missing native session data cannot masquerade as known.
**Tests**: integration
**Gate**: full
**First gate**: python3 tests/test_runtime_checkpoint.py
**Status**: Pending

### T6: Require current independent evidence for acceptance
**Where**: `state/state.py`
**Owned paths**: `state/state.py`, `state/activity.py`, `tests/test_runtime_evidence.py`
**Depends on**: T5
**Complexity**: HIGH
**Risk**: HIGH
**Requirement**: REQ-09
**Done when**: Worker text, failed or missing exit status, absent checks, stale source and same-author verification cannot close a task. Current independent gate evidence and a discriminating regression can close it.
**Tests**: integration
**Gate**: full
**First gate**: python3 tests/test_runtime_evidence.py
**Status**: Pending

### Phase 4: Isolated pilot

### T7: Expose sanitized progress and validate isolated pilot
**Where**: `bin/agent-kit`
**Owned paths**: `bin/agent-kit`, `state/activity.py`, `tests/test_runtime_pilot.py`
**Depends on**: T6
**Complexity**: MEDIUM
**Risk**: MEDIUM
**Requirement**: REQ-10
**Done when**: Reports contain reason codes, route, elapsed time and per-check outcomes without request or credentials, including suppression of credential-like executable declarations. Independent pilot demonstrates preflight, readiness, compatible resume and opt-out, or reports a blocker with real evidence. No consumer changes.
**Tests**: integration
**Gate**: build
**First gate**: python3 tests/test_runtime_pilot.py
**Status**: Pending

## Granularity, dependency and test cross-check

| Task | Atomic outcome | Predecessor shown | Co-located gate |
| --- | --- | --- | --- |
| T1 | Task preflight verdict | None | Integration/full |
| T2 | Probe/cooldown result | T1 | Unit/quick |
| T3 | Approved route selection | T2 | Integration/full |
| T4 | Exclusive local route | T3 | Unit/quick |
| T5 | Idempotent launch claim | T4 | Integration/full |
| T6 | Acceptance decision | T5 | Integration/full |
| T7 | Verifiable operator report | T6 | Integration/build |
