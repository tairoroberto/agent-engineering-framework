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
runtimes throw an explicit error. Native runtime cancellation behavior and V2
delivery are not established by unit tests. Restart OpenCode after syncing the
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
