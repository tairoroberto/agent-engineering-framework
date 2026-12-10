# Spec and task contract

The framework owns execution; `tlc-spec-driven` owns specification content.
This file defines where they meet.

## Ownership

| Concern | Owner |
| --- | --- |
| `spec.md`, `design.md`, `tasks.md` content, EARS requirements, traceability | `tlc-spec-driven` (Specify, Design, Tasks phases) |
| Location | `.specs/features/<feature>/` (the manifest `[state] path`) |
| Model selection, dispatch, fallbacks | approved `agent-kit` DispatchPlan |
| Gates, Developer Closure, review rounds, closure | framework state (`state.py`, `routing.py`) |
| Reviewer | the plan's Reviewer, not a separate TLC Verifier sub-agent |
| `validation.md` | written once at closure; must satisfy `state.py close` |
| Local task commits | conditional authority from implementation approval; `core/commits.md` |
| Pushes, PRs, merges, deploys | separate explicit authorization |

When both workflows are active, TLC Execute steps that duplicate the framework
(its own verifier dispatch and `STATE.md` as the source of
truth) yield to the framework. TLC's discrimination idea is still welcome as
a Reviewer/QA technique.

TLC's atomic task commits are retained with the framework's ordering: gates,
independent review, required QA, `passed`, then commit code/tests/status together
in an isolated task branch. See `core/commits.md` for ownership checks and ignored
planning/state artifacts.

## Proportional sizing

| Work | Artifacts | Verification |
| --- | --- | --- |
| Trivial: copy, typo, config value; declared LOW complexity and LOW risk with `--trivial`, no feature folder | none; inline task | fast gates + reviewer |
| Bug fix | short `spec.md` (defect, expected behavior, regression scenario) + `tasks.md` with 1-3 tasks | regression test that fails first + reviewer |
| Feature, or any fix touching auth, payments, personal data, persistence or migrations | `spec.md` + `design.md` when needed + `tasks.md` | per risk (`riskVerification` in the routing policy) |

Size comes from declared Complexity and Risk, never from the words "fix" or
"small". The trivial path needs an explicit `--trivial` flag: request text is
never classified as trivial, so "delete all files" or "rename token logic"
still needs tasks. `--trivial` is refused when a feature folder or tracked task
exists. When unsure, choose the larger path.

## Task format

Only `### T<n>:` headers (and `FIX-T<n>-NN` follow-ups) are tracked by state.
Other identifiers, such as another team's `BE-01`, belong in plain tables.

```markdown
### T3: Show generic copy for unknown business errors
**Where**: `lib/src/presentation/utils/`
**Owned paths**: `lib/src/presentation/utils/`, `test/src/presentation/utils/`
**Depends on**: T2
**Complexity**: MEDIUM
**Risk**: HIGH
**Requirement**: REQ-04, S07
**Done when**: empty errors, missing or UNKNOWN type show local copy; adversarial tests cover backend title/detail.
**Tests**: unit, widget
**Gate**: full
**First gate**: flutter test --no-pub test/src/presentation/utils
```

Complexity and Risk are mandatory: without them inference may be low
confidence and the proposal fails with `CLASSIFICATION_REQUIRED`.

## Enforcement

- Run `state.py spec-validate <feature>` before presenting artifacts. This invokes
  installed TLC `validate_spec.py` and `validate_tasks.py`; unavailable scripts
  block validation. Do not copy their schemas into the router.
- Code-writing proposals with `spec.md` invoke the same validation. Legacy
  routing-only tasks remain readable; new features must include both artifacts.
  Tasks require `Test Coverage Matrix`, `Gate Check Commands`, `Execution Plan`,
  `Task Breakdown`, and per-task `Tests` plus `Gate`. Dependency diagrams use T IDs.

- `agent-kit feature|continue --propose` fails with `TASKS_REQUIRED` when a
  non-trivial target has no trackable tasks, and `TASKS_NOT_SYNCED` when
  `tasks.md` tasks are missing from state. `review` works on any diff.
- `routing.py sync` keeps state equal to `tasks.md`; it refuses to drop a task
  that is still in progress.
- `state.py close` requires, per task, Developer Closure, a recorded review
  round when a Reviewer is required (a feature review with status PASS counts for every task), and focused or required tests in the
  closure of HIGH/CRITICAL tasks.
