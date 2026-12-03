# Runtime provider readiness design

**Baseline:** [spec.md](spec.md) at `295b119`. Delivery is opt-in and local to this worktree.

## Integration

Extend the existing environment, catalog, activity and state boundaries. Do not introduce a scheduler or a second source of gate evidence. A detached diagnostics command alone would not protect dispatch; replacing the router would discard the existing provider and capability contracts.

| Boundary | Responsibility | Existing seam |
| --- | --- | --- |
| Task preflight | Report harness executable, selected worktree adapter/config and explicitly required test executables. Block the affected task only; return reason and remedy. No repairs or test execution. | `state/environment.py` check results and injected environment; `state/activity.py` selects the task and launcher. |
| Cloud readiness | Start with approved candidates, then filter role, capability floor and allowed cost before any cache lookup or probe. Discovery is not proof of responsiveness. | `state/catalog.py`, `state/model_router.py`, `state/routing.py`, and approved activity routes. |
| Local readiness | Inspect only an explicitly enabled, already-running Ollama through loopback read-only installed/loaded queries. No inference during discovery. | Same readiness selection boundary; separate local executor policy. |
| Checkpoint and evidence | Bind dispatch to task, plan revision, source fingerprint and role. Reconcile existing receipts/gates against that identity. | `state/activity.py` launch/receipts and `state/state.py` gate ledger. |
| Operator report | Expose check statuses, route, elapsed time, blockers and known retry time without raw output. Run the isolated pilot; preserve the opt-out. | Existing activity/dispatch reporting. |

## Readiness contract

- Disabled by default. Shadow mode reports without changing dispatch. A real probe needs explicit authorization and an approved adapter capable of a one-turn, fixed synthetic request with a small output cap and tools disabled. No task prompt, source, raw authentication material or request bodies cross the readiness/logging interface. An incapable or unavailable adapter remains unverified. Start with injected transports and a clock.
- Cloud selection defaults to two attempts, concurrency one, a fixed overall deadline (initially five seconds), and a positive TTL of 120 seconds. A transport must enforce the remaining deadline; do not start work after it expires or sleep awaiting quota. Cache keys include route/model and a non-secret credential/config generation; invalidate on expiry, generation change, failed tool preflight or first transient real-call failure.
- Classify 429 without retaining raw response data. Parse `Retry-After` delta seconds and HTTP dates. Suppress a verified quota group only when configured identity and scope evidence agree; otherwise suppress only the responding candidate. Keep the earliest known time when an eligible candidate can be retried; do not invent a provider reset time. Never broaden the provider, allowed cost or model set on failure.
- Ollama is off unless explicitly enabled. Report offline, installed-but-unloaded, loaded-but-ineligible and eligible. Initially allow only `qwen3.5:4b-mlx`, confirmed loaded, with known acceptable memory and low-risk developer work. Do not grant reviewer, QA or orchestrator authority. Hold at most one local executor lease; do not start, pull, load or warm the model. No responsive approved candidate yields a typed blocker.

## Resume and acceptance contract

- Persist a checkpoint before launch under a stable key derived from task, plan revision, source fingerprint and role. Track opaque native session identifiers in the local activity runtime checkpoint only, when the runtime actually returns them; keep them out of portable `state.json` and gate receipts. Track attempt/exit state, pending role and retry time. Store no session content. Take an exclusive lease atomically before starting work. Unknown launch outcome requires reconciliation, not another launch.
- Worker text is not completion evidence. Actual exit status, required check results and source fingerprint must agree. Author and verifier identities must differ. Stale evidence forces re-verification; it does not waive a gate. Verifier derives expected outcomes from the spec and runs a regression or a behavior mutation in disposable scratch, with unchanged real-tree status.
- Reports identify each check as passed, failed or blocked, with reason codes and measured elapsed time. A local pilot uses opt-in and opt-out in an isolated root, runs only authorized no-tools cloud probes, and verifies a bounded resume. If actual readiness cannot be proven under the constraints, record `BLOCKED`, not `PASS`.

## Risks & concerns

| Risk | Mitigation |
| --- | --- |
| Harness output can imply success without patch or tests (`state/activity.py`). | Gate and exit evidence bind separately to a current fingerprint. |
| Shared quota inferred from model names or 429 wording. | Require verified group evidence. Test that unknown 429 leaves an unrelated provider eligible. |
| A preflight command, probe or local check could mutate the environment. | Inspect dependencies without repairs; constrain probe adapters; test unexpected Ollama calls as failures. |
| Ghost workers or release after crash can duplicate work. | Atomic lease, dispatch key and explicit uncertain-state reconciliation; test concurrent claims. |
| Framework worktree routes are currently provider-locked. | Resolve formal contracts before dispatch. Do not switch to paid models or bypass a denied provider. |

## Rollout handoff

Do not sync any consumer before independent pilot acceptance and separate rollout approval. First enumerate projects from the operator's workspace roots by `.agent-framework.toml`, deduplicating worktrees by repository and recording branch, framework version, harness, provider policy, managed/local drift and dirty paths. Record skipped or inaccessible roots; do not claim complete coverage without it.

For each eligible repository, preserve the original working tree. Run `git status --porcelain=v1 --untracked-files=all` and inspect staged, unstaged and relevant untracked paths. If managed paths overlap local edits, stop for owner review. Use the pinned release's `agent-kit --root <checkout> diff` for the read-only summary. Use an isolated clean copy for any authorized trial sync; show the resulting path-scoped Git diff and distinguish managed updates from project-owned changes. Review changes to credentials, model policy and opt-in flags as exclusions. After explicit approval, sync one pilot consumer, run its documented gates, and capture before/after status and rollback commit. Expand to small batches only after that pilot passes; stop the batch on unexpected diffs, blocked gates or drift. Do not push or deploy as part of the sync plan.
