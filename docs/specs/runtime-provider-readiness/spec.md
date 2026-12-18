# Runtime provider readiness and resumable execution

## Problem Statement

A model listed in OpenCode may be quota-limited, and an apparently finished agent may have neither applied the patch nor run the required tests. On December 3 the Reader worktree lacked agent wiring, multiple OpenCode models shared rate limits, and Farm Manager review and database availability stalled independently. Ollama can help with small tasks but Qwen consumed about 6 GB on a 16 GB Mac.

## Goals

- Check prerequisites and real provider readiness before expensive work.
- Route once to an approved capable model, with explicit cost and memory constraints.
- Resume bounded work without duplicate dispatch and require independent, current-code evidence.

## Out of Scope

| Feature | Reason |
| --- | --- |
| Autostart or pull Ollama models | Local memory and downloads require explicit operator choice. |
| Change global credentials, spend, project configs, or release | First delivery is local and opt-in; no consumer sync, push or deployment. |
| A new scheduler, agent or provider platform | Extend existing catalog, router, preflight and task state. |

## Assumptions & Open Questions

| Decision | Default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| Default routing | Sol orchestration, OpenCode implementation, Ollama opt-in for eligible low-risk tasks | Preserve quality and owner routing preferences | yes |
| Local model | Initially qwen3.5:4b-mlx, only already-running runtime and already-loaded model | Avoid unexpected memory use | yes |
| Rollout | Shadow/read-only first; then enable in one isolated pilot | Preserve running projects | yes |
| Probe policy defaults | Up to 2 cloud probes per selection, bounded time, positive TTL 120 s, honor Retry-After | Prevent noisy or expensive selection | yes (proposed defaults, configurable) |

**Open questions: none for the local opt-in slice.**

## User Stories

### P1: Check before dispatch

**User Story**: As a maintainer, I want to know which approved models and environments can run my task before spending tokens.

1. REQ-01: WHEN a task is submitted THEN the framework SHALL report whether its harness, worktree agent config and required test runtime are ready; a missing required dependency SHALL block only affected tasks and name the remedy.
2. REQ-02: WHEN candidate models are listed THEN the router SHALL distinguish discovered from responsive using a bounded, minimal, no-tool synthetic probe on approved candidates only; it SHALL not send source, prompts, tokens or secrets in the probe or logs.
3. REQ-03: WHEN a provider returns 429 THEN the router SHALL honor Retry-After where known and suppress candidates in a verified shared quota group until expiry; an unknown-scope 429 SHALL not blacklist unrelated providers or assert shared quota without proof.
4. REQ-04: WHEN selecting a replacement THEN the router SHALL filter by task role, capabilities and allowed cost before using fresh cached readiness; probe work SHALL have a fixed deadline, concurrency and attempt cap.

### P1: Fall back to local execution safely

**User Story**: As a maintainer, I want a local option for simple coding without waking the daemon or filling memory.

1. REQ-05: WHEN local fallback is considered THEN the framework SHALL distinguish offline, installed, loaded and eligible; discovery SHALL not call model inference, start the daemon, pull or load a model.
2. REQ-06: WHEN Ollama is enabled, the model is already loaded, and the task is eligible THEN the router SHALL allow one local executor job at a time; it SHALL not make a 4B model the primary orchestrator, independent reviewer or QA authority.
3. REQ-07: WHEN no approved, capable model responds THEN the framework SHALL stop with a typed blocker and probable next retry time if known; it SHALL not silently escalate price, load a model or widen the approved set.

### P1: Resume and prove completion

**User Story**: As a maintainer, I want failures and independent reviews to resume the same task, not duplicate work or waive QA.

1. REQ-08: WHEN a process is interrupted, capped, or waiting for a reviewer THEN the framework SHALL persist a checkpoint with task id, plan revision, source fingerprint, session ids, attempt/exit status and retry time; it SHALL resume the same compatible checkpoint with an idempotent dispatch key.
2. REQ-09: WHEN a worker reports completion THEN the framework SHALL keep the task unverified until actual exit status and required checks match the current source fingerprint; the verifier SHALL differ from the author and cite test evidence, including a regression test that would fail before the fix.
3. REQ-10: WHEN a contributor views readiness and progress THEN the framework SHALL report concise reason codes, routed provider/model, elapsed time and checks passed, failed or blocked without logging raw requests or credentials.

## Edge Cases

- IF cached readiness expires, a tool-capability preflight fails, credentials change, or the first real call returns a transient failure THEN the router SHALL invalidate affected readiness rather than loop.
- IF two workers claim the same task and fingerprint THEN only one SHALL acquire a lease; IF evidence refers to changed code THEN the gate SHALL require re-verification.
- IF a local model is installed but unloaded or memory capacity is uncertain THEN the framework SHALL leave it untouched and explain the next safe action.

## Requirement Traceability

| Requirement ID | Story | Phase | Status |
| --- | --- | --- | --- |
| REQ-01 | Check before dispatch | Preflight | Accepted (T1) |
| REQ-02 | Check before dispatch | Readiness | Probe component accepted (T2); integration pending (T3) |
| REQ-03 | Check before dispatch | Readiness | Cooldown component accepted (T2); integration pending (T3) |
| REQ-04 | Check before dispatch | Readiness | Pending |
| REQ-05 | Local fallback | Ollama | Pending |
| REQ-06 | Local fallback | Ollama | Pending |
| REQ-07 | Local fallback | Ollama | Pending |
| REQ-08 | Resume and prove completion | State | Pending |
| REQ-09 | Resume and prove completion | Evidence | Pending |
| REQ-10 | Resume and prove completion | Pilot | Pending |

## Success Criteria

- [ ] Fakes prove shared-vs-unknown 429, timeout, stale cache and no unapproved spend.
- [ ] Fakes prove Ollama offline/unloaded cannot trigger inference, loading or installation; eligible loaded model is selected once.
- [ ] Tests prove no duplicate resume, rejection of stale evidence, and author/verifier independence.
- [ ] Real local pilot confirms preflight, routing and resume with consumable logs and opt-out. No rollout to running projects before review.
