# Verification

During implementation, run focused tests. Run the full suite once at final
integration. Earlier full runs need an explicit mandatory gate or a concrete
shared-contract, security or regression reason; record it once. A later change
invalidates only evidence covering that change. Re-review corrected deltas;
expand scope only for a changed shared contract or acceptance requirement.
Keep one initial independent review outside the single-agent path. Use the existing convergence ledger and
automatic-fix counter: at most three correction attempts, with an earlier stop
on identical source/gate/failure or no progress. Never create another counter
or relax mandatory security acceptance to fit this budget.

For a defect, reproduce the failing behavior before the fix when feasible.
Run the same check after the fix and retain the failing and passing outcomes
in existing evidence. If reproduction is impractical, state the gap and the
closest observable check. For high-risk changes, exercise a distinct failure
path such as interrupted publication or conflicting edits. Reuse an existing
regression test when it detects the original failure. A passing suite alone
does not establish that the reported defect was fixed.

Opt-in measured gates use `state.py gate-run <feature> <task> <configured-name>`
and the project's `[quality.gates.<name>]` configuration. They are separate from
agent-supplied evidence. See `docs/execution-reliability.md` for the supported
offline sandbox boundary. Unknown environments block, never pass. No automatic
hook installation, code correction, integration or model dispatch is implied.

Project rules select commands and acceptance depth. Profiles provide discovery guidance only. Implementers run targeted gates; independent review and verification occur when scope/risk warrants them. A passing command proves only that command. Record command, result, scope, executor, and the evaluated source boundary.

Choose the smallest verification that can detect a defect in the changed
behavior. Gate classes (`format`, `static-analysis`, `lint`, `focused-tests`,
`required-tests`, `build`) are options, not a mandatory checklist. Select the
applicable subset from acceptance, affected code/dependencies, risk and explicit
project requirements. A configured tool or an available test suite alone does
not make it relevant. Do not add tests for reversible copy, documentation or
mechanical changes when they would only mirror the edit; inspect the diff and
run an applicable structural check instead. Preserve explicitly required gates.

Implement the approved work before routine validation. Group related edits and
run each relevant command once at the task/batch boundary; validate earlier only
when a dependency, risky assumption or project rule needs the result to proceed.
A shared command may supply evidence for several tasks only when its actual
coverage and final source boundaries are recorded for each; do not rerun it just
to produce another receipt. Do not mark a task complete before its required
acceptance and evidence are satisfied.

Formatting is Developer-only and applies only to changed files supported by the
project formatter. Run it once after the edits, before affected checks; do not
alternate formatter and formatting-check commands or format the whole repository
for a local change. Reviewer and QA reuse current formatting evidence. If no
applicable formatter or relevant tests exist, record that compactly; do not
invent a command or run unrelated tests to fill a checklist.

Developer Closure is technical readiness, never self-approval. For formal state,
require only selected gate classes; PASS or an explicitly justified SKIP must
refer to the same scoped source. A project-required gate cannot be skipped just
to save time. A small local task needs concise inline evidence, not additional
planning/state ceremony unless the project requires it.

On a concrete failure, fix the cause in one bounded batch and rerun only the
checks invalidated by that fix. Broaden to a full suite/build only for explicit
project requirements, affected shared contracts/dependencies, high risk, or a
failure that focused checks cannot resolve; state the reason once. After the
selected gates pass, proceed to closure instead of adding speculative checks.

Reuse a prior PASS only when gate class, command, and explicit task boundary
fingerprint are identical. A recorded identical FAIL is no reason to rerun
automatically. It is `NO_PROGRESS` and follows the convergence budget. Missing
or ambiguous ownership means execute normally and do not deduplicate. Provider,
quota, tool, infrastructure, baseline, and external-worktree failures are
classified separately; they never consume code-convergence budget.

Before a global gate, record the worktree and task boundary. If it fails only on a
path outside the dispatched task's owned paths/diff, report
`EXTERNAL_DIRTY_WORKTREE` with the path and command. It blocks a *clean
worktree/global-release* verdict, but is not a defect or task-gate failure for
the evaluated task. Do not edit, format, revert, or absorb that other work.
The Orchestrator must retain the scoped PASS/FAIL evidence and schedule the
unrelated task or a clean-worktree gate separately. If ownership cannot be
shown, treat the gate as BLOCKED rather than guessing.

For LOW complexity and LOW risk, use one Developer with no separate
Orchestrator or Reviewer dispatch. Require a passing focused-tests or
required-tests gate against current source. For tracked work, use a measured
task checkpoint. Without test evidence leave the task open. For an untracked
inline change run the relevant test directly and report the command and result.
Never treat a successful model exit as test evidence. Preserve explicit review,
QA, and existing stronger obligations. A requested review remains independent.

All other implementation tasks require Developer -> fresh independent Reviewer -> closure.
Developer executes selected tests and gates. Reviewer uses a different model
with higher explicit review capability or a project-approved stronger pair;
price and model names are not capability evidence. Its single review includes
requirement fit, correctness, test adequacy, regressions, architecture, security,
data/concurrency concerns and adversarial scenarios relevant to the risk.
Return one evidence-bearing `BLOCKER`/`MAJOR`/`MINOR` batch per round.
BLOCKER/MAJOR may reopen Developer; MINOR does not reopen automatically.

QA is an exception for explicitly required independent execution, such as
critical security acceptance or real environment/device/backend validation.
It runs only when the task declares the depth in Verification (`qa-targeted`
or `qa-adversarial`) or state already persists required verification; risk or
security domain alone adds specialist review and gates, not another agent.
Run one QA at the required depth, never ordinary QA then adversarial QA then
unconditional re-review. Material fixes invalidate
only affected gates/review evidence. Previously persisted required verification
is retained on sync until explicitly reconciled by the project state owner.
Missing required execution is BLOCKED, never PASS. Stronger review does not
substitute for an explicitly required independent run. Preserve scoped evidence
across harnesses and rerun only stale or changed-scope checks.

QA may reuse Developer PASS evidence for unchanged scoped content, command and gate kind. Use the existing gate ledger and source fingerprints; do not add another evidence store. Independently required execution still requires an independent receipt. A JSON parse cannot be replaced by reading object closures. A denied check is BLOCKED unless valid reusable evidence satisfies that requirement. Stop equivalent command retries after denial and report the missing capability.
