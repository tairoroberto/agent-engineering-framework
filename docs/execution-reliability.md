# Execution Reliability

Current evidence and remaining gaps: [validation report](execution-reliability-validation.md).

These are opt-in foundations, not completion of the full evolution plan in
`docs/Prompt-revisado-Agent-Engineering-Framework.md`. No dependencies added.
Existing model selection, provider policy, fallback and independent review remain
unchanged. No consumer is silently upgraded.

## TLC Contract

```bash
python3 state/state.py spec-validate <feature>
```

The framework invokes installed TLC validators. Missing installation is BLOCKED.
Code-writing proposals with a spec also run these validators. Routing-only legacy
tasks remain readable. TLC warnings are not hidden, but structural success does
not resolve open business questions or prove test adequacy.

FL-07 repair changes planning metadata only: `Task Breakdown`, per-task `Tests`,
T-ID dependency diagram, an assumptions table and separation of external backend
IDs from app traceability. Existing app code and task completion state are untouched.

## Offline Gates

Declare actual project commands, not invented profile defaults:

```toml
[quality.gates.unit]
argv = ["python3", "-B", "-m", "unittest", "tests.test_behavior"]
kind = "focused-tests"
scope = ["src/behavior.py", "tests/test_behavior.py"]
workdir = "."
environment = "isolated-local"
timeout = 120
```

```bash
python3 state/state.py gate-run <feature> T1 unit
```

Supported boundary: macOS `sandbox-exec`, offline commands, read-only checkout,
temporary HOME/TMPDIR, no inherited application variables, no network access,
no ambient `.env*`, optional in-memory SQLite environment only. Missing sandbox
blocks execution. Flutter/Gradle/package runners needing network, caches or writes
must use a separately reviewed project isolation adapter; they are not silently
run unsandboxed. Formatters cannot use this read-only gate runner yet.

The runner records command, exit code, elapsed milliseconds, environment, commit,
branch, worktree and source fingerprint in the existing gate ledger. Raw output
is discarded to avoid storing personal data or credentials. Nonzero exit, timeout,
missing executable and source mutation never pass. Process groups are killed at
completion. A shared Git-directory lock prevents concurrent gate writers. A
reentrant hook is rejected. Repeated failure on unchanged source follows existing
no-progress convergence; there is no speculative retry or automatic model call.

Native hooks may invoke this command explicitly at checkpoints. No Git/OpenCode
hook is installed automatically. Import sorting, formatting, secrets and forbidden
file checks need explicit project commands and an appropriate isolated adapter.

## Runtime Files and Git

Operational artifacts under `.agent-managed/runtime/` stay local and are ignored
by Git. This boundary covers proposals, receipts, observations, audits, locks and
other generated execution data; it does not ignore managed source or configuration
outside that directory. Retention is an operator concern: untracking a runtime
path must use an index-only removal, preserving the file on disk and leaving
history unchanged. The regression fixture uses `git check-ignore` for inclusion
boundaries and `git ls-files` for a sanitized tracked-path inventory; it never
prints runtime contents.

## Managed sync safety

`agent-kit sync` stages framework assets before replacing the managed tree and
records an inventory of the actual framework-owned files. Doctor and diff
compare that inventory with the source, so metadata alone cannot hide a
missing or modified critical module. Unowned extensions inside the managed
tree and project files such as the manifest and `.ai-memory.toml` are
preserved; an unknown extension colliding with a framework path fails closed.
A legacy 1.9.0-era tree, whose metadata has no per-file inventory, is treated
as a verified framework install only after a retained migration backup is
written under `.agent-managed/backups/`; framework paths are then upgraded and
any unknown project extension is still carried across unchanged.
Python caches and generated runtime files are excluded from staging and
extension copying. A sync whose managed content is already current is a
no-op: it creates no replacement backup and does not rewrite adapters.
Each consumer serializes `init` and `sync` with a POSIX lock on
`.agent-managed/runtime/sync.lock`; contention fails closed instead of racing
the shared backup and rollback state. The whole transaction snapshots every
sync-owned path (agent file, OpenCode commands, harness adapters and ledger,
manifest, catalog and `.ai-memory.toml`) before writing. If any later step
fails, all of those paths are restored and the rollback is reported. If
restoration also fails, the transaction snapshot is retained as an explicitly
reported recovery backup. A retained recovery backup blocks later syncs until
it is restored or removed, so a double fault can never be silently discarded.

## Checkpoints

To run an explicit checkpoint after each successful Developer process, opt in:

```toml
[quality]
dispatch_checkpoint = "ready"
```

The named `[quality.checkpoints.ready]` must exist with a non-empty unique gate
list before dispatch. The existing approved plan binds this manifest. Dispatch
rechecks that plan before gates, records gate IDs in its receipt and returns
`TaskCheckpointFailed` with FAIL/BLOCKED when acceptance fails. A successful
checkpoint leaves `independent-review` pending; it does not approve the task.
Reviewer/QA and dry runs never execute this Developer checkpoint. Consumers
without the setting retain their existing workflow. Each gate owns its bounded
timeout and cleanup; there is no shorter outer timeout that can orphan it.

An explicit sequence combines measured gates, Developer Closure and recoverable
state without approving the task or dispatching a model:

```toml
[quality.checkpoints.ready]
gates = ["unit"]
```

```bash
python3 state/state.py task-checkpoint <feature> T1 ready
```

All gate definitions are validated before the first command. All gates share the
same task boundary and use distinct gate kinds. Execution stops at the first
non-PASS, clears previous Developer Closure and preserves a fix action in the
checkpoint. Success creates Developer Closure plus an `independent-review`
pending action, not `passed`. Identical measured PASS is reused only for the same
source, commit, worktree and configuration. A review PASS is rejected if its
Developer Closure no longer matches current source.

```bash
python3 state/state.py checkpoint <feature> T1 src/ tests/
python3 state/state.py recover <feature>
```

Checkpoints live in canonical `state.json`, never another task store. They bind
repository, branch, worktree, commit, task, artifact references/fingerprint, source,
gate references, handoff, model and pending actions. Acceptance/decisions stay in
canonical spec/design/handoff references; native session IDs remain outside state.
Recovery reports READY, SOURCE_CHANGED or STATE_CHANGED and never reverts work.
Capture checkpoints explicitly before compaction or model replacement. No native
session monitoring or automatic pre-compaction hook is claimed.

Context reduction now retains all supplied acceptance criteria, decisions,
dependencies and owned paths. Only bulky partial diff content is discarded.

## Worktrees

```bash
python3 state/worktrees.py create <feature> T1 --owner developer --run-id run-1 --scope src/a/ --resource android-emulator
python3 state/worktrees.py inspect
python3 state/worktrees.py release <feature> T1 --owner developer --run-id run-1
```

Leases and locks live in the Git common directory, shared across worktrees. Default
capacity is two; this initial implementation permits one or two. Declared path and
resource conflicts block creation. Reserve every external resource explicitly:
databases, simulators, ports, Docker, credentials/configuration, builds. Git itself
does not isolate them. Callers must validate task dependencies through the router
before creation. The worktree CLI does not launch agents or integrate branches.

Creation reserves leases before Git mutation. Interrupted creating/releasing
records stay reserved and inspect reports RECOVERY_REQUIRED. Missing trees remain
leased for explicit operator reconciliation; no automatic deletion or pruning.
Release requires matching owner/run and branch, an unchanged base HEAD, and no
tracked, untracked or ignored changes. Committed work is preserved too. Old unused
branches remain recoverable; new task attempts use distinct branch suffixes.

Parallel dispatch is not enabled. Existing global dispatch serialization remains.
Integration/merge is explicit and requires authorization. Run final gates on the
integrated target, not merely on each task branch. Reviewer must use its own
read-only context, not another worker's writable worktree.

## Validation Limits

Baseline on 2026-12-10: 362 tests in 76.376s. Automated acceptance uses temporary
Git repositories and real OS sandbox/processes; fake provider tests remain fake.
Unknown tokens now have an explicit `tokensUnknown` flag. No token, cost, CPU or
memory improvement percentage is claimed.

Remaining work from the full plan: authenticated real OpenCode takeover/resume,
automatic gate/fix coordination with three-attempt policy, parallel dispatch and
integration conflict workflow, native compaction monitoring, Headroom integration,
project-safe online/device validation adapters, automatic hooks and full metrics.
Headroom and ai-memory CLIs were not on PATH; ai-memory MCP was available.
No production calls, deployment, push, merge or automatic commits were performed.

Approved implementation now permits local atomic commits under
`core/commits.md` after current gates, independent review, required QA and
`passed`, only in isolated task/delivery branches. Push/PR/merge/deploy remain
separate approvals. The mixed historical working tree is not retroactively
divided into fabricated task commits.
