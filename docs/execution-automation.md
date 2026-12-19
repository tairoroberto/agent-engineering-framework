# Execution Automation Contract

## Acceptance

- AUTO-01: opted-in Developer autocorrection reuses only the approved plan,
  reserves each fix in canonical task metrics before launch, defaults to three
  fixes and stops on non-code failures, unchanged failing source or exhaustion.
- AUTO-02: parallel execution accepts at most two explicit approved plans in
  existing leased worktrees of one Git repository. Task dependencies must pass,
  paths/resources must be independent, identities must match the leases, and
  failures cannot approve or merge work. Process environments stay child-local.
- AUTO-03: before compaction, persist a source-bound checkpoint and append only
  canonical artifact references to native compaction context. Resume reconciles
  source/state. Hooks never persist session IDs or invoke a model themselves.
- AUTO-04: all automation is opt-in. Unsupported runtime, invalid configuration,
  ambiguous task identity and reentrant hooks block rather than silently pass.

## Task Boundaries

T9 owns bounded autocorrection (`state/activity.py`, `state/automation.py`, tests).
T10 owns batch launch (`state/parallel.py`, CLI, tests).
T11 owns lifecycle hooks (`state/lifecycle.py`, generated plugin, tests).
Each requires focused tests, independent diagnostic review and the full suite.
Provider inference acceptance remains separate from synthetic-provider tests.

## Configuration

```toml
[quality.autocorrect]
enabled = true
max_attempts = 3

[lifecycle]
enabled = true
feature = "example"
task = "T1"
scope = ["src/example", "tests/example"]
checkpoint = "ready"
```

Autocorrection requires the existing `quality.dispatch_checkpoint`. It reserves
each fix before dispatch. A per-plan launch marker prevents repeated continuation
from creating additional writers after failure, restart or successful closure;
recovery needs explicit reconciliation and a new approved plan. Counter remains
task-local across plan replacement. External failures do not consume code fixes.

`agent-kit dispatch parallel --jobs jobs.json --json` accepts one or two objects
with `root`, `plan`, `owner`, `run`. Prepare each worktree using worktrees.py,
materialize its project configuration/spec/state and approve its own plan there.
Task metadata must explicitly declare Parallelizable and disjoint Where/conflict
boundaries matching leases. Resource leases are mandatory for shared services.
Workers retain execution locks; worktrees are never merged or removed by batch
execution. Each worktree keeps its own canonical execution evidence. Review and
integration of task results remain explicit; batch success is not feature PASS.

`python3 state/lifecycle.py before-compact|before-stop|resume|checkpoint` provides
deterministic entry points. `checkpoint` runs only configured read-only gates;
formatters still need an appropriate project adapter. OpenCode sync generates
`plugins/framework-reliability.js`; it does not modify ai-memory plugins. Disabled
lifecycle adds no context. Enabled V1 compaction awaits a checkpoint and appends
artifact references without replacing the native prompt. Enabled unsupported
runtimes throw an explicit error. Native runtime cancellation behavior is not established by unit tests. For V2, use the opt-in package below. Restart OpenCode after syncing the
plugin. No automatic compaction threshold or model inference is implemented.

Hard OS kill/power loss cannot run process cleanup. Catchable interruption and
timeouts terminate/reap harness process groups before ownership is released.
Stale markers/leases intentionally require reconciliation rather than blind retry.

## Validation

Full suite: 428 tests passed in 167.576 seconds. Twelve new tests cover persistent
fix budgets, rerun blocking, lifecycle recovery, two leased concurrent roots,
resource/identity admission and actual subprocess timeout/termination cleanup.
Independent diagnostic review found and verified corrections for exhausted-budget
reruns, malformed counters, stale leases, opt-out plugin behavior and orphaned
process groups. Final scoped review has no remaining BLOCKER/MAJOR findings.

The provider replies in batch/fix tests are synthetic. Git worktrees and signal
cleanup use real local processes. Native OpenCode V1 compaction invocation, V2
hook delivery and authenticated multi-model correction/parallelism remain
unvalidated. No consumer configuration was enabled or synced automatically.

## P2.3 real autocorrection

On 2026-12-19, two disposable Git consumers of 4c4e3dc used Codex
gpt-5.6-luna with LOW/LOW, an approved Developer, an isolated test checkpoint
and three permitted automatic fixes. The initial implementation omitted the
upper limit of 100 by design. Both consumers used the same 301 integer cases.

| Scenario | Developer calls | Fixes reserved | Measured gates | Outcome | Processed tokens |
|---|---:|---:|---|---|---:|
| Fix after first failure | 2 | 1 | FAIL, PASS | passed | 134,760 |
| Keep the same failing source | 2 | 1 | FAIL | blocked | 197,726 |

Both had token samples for both calls. Only the first appeared in
`acceptedDeliveries`. The second recorded one `noProgressStops` event and
escalated to a human before repeating an unchanged failed test. The CLI
reported a generic checkpoint block. Canonical state identified the reason.
This controlled exercise tests the recovery loop, not spontaneous error rates.

The [reservation tests](../tests/test_execution_automation.py) separately
verified persistence across reloads, three permitted fix reservations and a
blocked fourth. The initial implementation precedes this fix budget.

## P2.4 interruption and handoff

On 2026-12-19 a disposable consumer saved a synthetic clamp specification,
design decision, T1 and a Codex expression checked against 625 input pairs.
The explicit `before-compact` event retained the pending independent review.
A fresh process recovered READY and rebuilt the review input from these
artifacts. OpenCode returned PASS. Codex consumed 17,392 tokens and OpenCode
15,003. A separate replay terminated the lifecycle process with SIGTERM
after the event. A new process recovered the pending review and the state
file remained byte-identical. The event was invoked explicitly. This does
not prove automatic hook delivery by either product.

A lifecycle event previously replaced the pending review with a generic
resume action. It now checks the prior checkpoint and reports changed
source or state without overwriting evidence. Reconcile stale artifacts
before creating a new explicit checkpoint. Switching task or scope requires
a completed prior checkpoint with no pending actions. Resume never switches
implicitly. No Headroom dependency was added without measured savings.

## P2.6 live parallel worktrees

On 2026-12-19, two Codex gpt-5.6-luna Developers ran in a single batch in
separate leased worktrees of a disposable repository. Each edited its own
Python function, with +1 and +2 as separate requirements. Both checkpoints
passed (202,627 and 111,552 processed tokens). A competing change returning
n + 77 on a third branch produced an actual integration conflict detected by
`git merge-tree --write-tree`. The competing branch and a local untracked
note survived. Merging the two compatible branches passed all 402 checks.

If creation or release was interrupted, inspect the registry, then use the
existing explicit release with the original owner and run ID. For a missing
checkout, release clears only a transitional reservation with the expected
path and no matching Git worktree path or checked-out branch. An active
missing checkout remains blocked. A surviving Git add/remove subprocess
inherits the registry lock. The [tests](../tests/test_reliability_worktrees.py)
simulate the surviving child, interrupted stages and stale registration.

## P2.7 native OpenCode checks

On 2026-12-19, isolated homes and local servers ran OpenCode 1.19.6 and
2.1.2 with Python 3.14 on PATH. A single write tool invocation created a
lowercase sample in each. A [native formatter](https://opencode.ai/docs/formatters/)
uppercased it exactly once without a separate model request for formatting.
The sessions used a model to generate the write. The V1 command took longer
to exit than the write itself. Both processes exited successfully.

An explicit native summarization request on V1 and a compaction request on
V2 each produced a persisted checkpoint for T1. The local V1 adapter was
configured explicitly for this test. V2 requires a plugin directory. A bare
file was rejected and an empty second compaction had nothing to summarize.
The successful V2 event followed a new message. Native session totals at
inspection were 17,130 tokens for V1 and 23,384 for V2, including activity
beyond the formatter. They are not formatter costs.

For V2, sync the consumer, configure lifecycle as above and append
`./.agent-managed/agent-engineering-framework/harness/opencode-lifecycle-v2`
to the existing project-level `plugins` array in root `opencode.json`.
Restart OpenCode. The [V2 server plugin](https://opencode.ai/docs/build/plugins/server)
uses the host SDK. No global installation is needed. Keep the V1 plugin
for V1 only. Require Python 3.11+ as `python3` on PATH. Test the event in a
disposable checkout and confirm `state/lifecycle.py resume` reports READY.
Remove the entry to opt out. A hook failure does not prove the host
cancelled the underlying operation. Inspect state before resuming.
