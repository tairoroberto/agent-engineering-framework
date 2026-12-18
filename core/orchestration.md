# Orchestration

Progressive load: project rules -> manifest -> relevant framework capability -> targeted memory -> relevant source. Do not load every framework file, entire repository, or full memory dump.

Orchestrator decides single-agent or delegated execution. Simple, clear work stays single-agent. Delegate only for independent exploration/review/verification, isolated implementation, specialist analysis, or meaningful uncertainty reduction.

Use three execution behaviors from the existing complexity/risk classification.
These are proportional instructions, not new workflow states or dispatch policy:

| Behavior | Existing classification | Execution |
| --- | --- | --- |
| FAST | LOW complexity and LOW risk | One Developer, minimal context, focused tests, no additional worktree by default; independent review when existing policy requires it. |
| STANDARD | Other known classifications below HIGH risk | Proportional TLC, Developer and Reviewer, one initial review, focused tests; worktree only for a concrete isolation or commit requirement. |
| CRITICAL | HIGH or CRITICAL risk | Complete specification, isolated worktree, required quality gates, independent Reviewer; QA only when acceptance requires it. |

Before adding an optional agent, identify the specific question or independent
failure scenario it will cover. Reuse existing gate evidence for unchanged
inputs. Send the goal, acceptance criteria, owned paths and relevant evidence
references. Do not copy entire histories or ask QA to repeat Developer checks
without an independent hypothesis. Required reviews and QA still apply.

Unknown classification still blocks formal dispatch under the existing router.
These behaviors never waive security gates, persisted acceptance, review
independence, commit isolation, provider restrictions or fallback authorization.
Use commands directly for Git, status, file copying, state inspection and other
deterministic operations; do not call models or dispatch agents for them.
Worktree creation needs an isolation or commit reason. Explicit user restrictions
on new worktrees take precedence.

Once the implementation plan and tasks are accepted, execute all ready tasks in
dependency order through completion, relevant validation and bounded fixes. Do
not stop after each task to ask whether to continue, replan accepted work, or
rediscover unchanged context. Pause only for a real blocker, a material scope or
risk change, or an action outside the existing authorization. Reuse an unchanged
approved model/dispatch contract; this does not bypass stale-plan checks or
authorize unapproved models, providers or external actions.

Choose verification from impact, not tool availability. Group related edits
before routine checks, reuse current evidence and stop when acceptance passes.
`core/verification.md` owns gate selection and rerun rules. Keep progress and
closure compact: changed behavior, relevant evidence and actual blockers only.

Dispatch includes goal, bounded ownership, dependencies, expected evidence, verification gate, write/commit authority. Orchestrator alone reconciles shared task state and integrates results. Subagents never redefine scope.

Approved implementation includes conditional local task-commit authority under
`core/commits.md`: current gates + independent review + `passed`, then one atomic
commit in an isolated task/delivery branch. Primary/protected branches and remote
actions are not authorized. Never absorb mixed-owner work into a checkpoint.

Classify complexity (LOW/MEDIUM/HIGH) separately from risk (LOW/MEDIUM/HIGH/CRITICAL). Capability/risk floors can raise model or verification depth; budget mode cannot lower them. Parallel work requires passed dependencies, explicit parallel intent, disjoint write/conflict boundaries, and capacity. Missing evidence or uncertain conflict means sequential.

Convergence is semantic, not a turn/`steps` cap. The state execution policy
bounds review/fix rounds, repeated same-gate failures, and no-progress rounds.
Before dispatching review, require a valid Developer Closure. On a complete
BLOCKER/MAJOR batch, send one bounded fix batch only to Developer, then validate
again. On an exhausted budget or unchanged source+gate+failure, set task
`blocked`, feature `human_escalation`, and a compact operator action. Do not
retry indefinitely. Provider circuit breakers and external failures remain
separate from this budget.

For formal tasks, use the shared router to derive a portable `modelClass`, then
resolve it through the active harness `routing.json`; resolve Reviewer and QA
through `reviewClasses` and `qaClasses` with the same provider selector. The
router prioritizes declared metadata, then valid persisted classification, then
deterministic inference. Low-confidence inference blocks dispatch instead of
silently assuming MEDIUM/HIGH. Capability floors can only raise the class.

Resolver output is classification and discovery, not dispatch authorization.
An empty class is a routing gap, not proof of model incapability: the resolver
reports the cheapest eligible catalog model with an existing adapter in the same
role family, retaining the task floor, named provider and excluded failures.
Cost uses published/project rates when known, otherwise the declared cost tier;
unknown prices are not claimed as measured savings. Such candidates execute only
through an approved proposal. If the catalog model lacks an adapter, stop for
installation maintenance: `agent-kit sync` regenerates framework-owned
candidates and one `agent-kit sync --refresh-models` refreshes stale metadata.
Do not rewrite loaded agents, routing, plugins or gates during failover.
Preserve project-owned edits and reconcile stale execution contracts. Do not
repeatedly refresh or hand-edit task risk, provider, required gates or
failed-model exclusions to force a match.

Every delegated activity starts as a hash-bound `ModelProposal`. The user must
approve it before it becomes a `DispatchPlan`; per-role overrides never alter
the manifest or a later activity. The Orchestrator is locked to the configured
strong control-plane model and uses low effort normally, medium only for
HIGH/CRITICAL risk. Developer and QA default to low effort; Reviewer to medium.
No role receives xhigh/max automatically.

Approval authorizes the selected routes and listed ordered fallback candidates
for this activity, not edits to policy or permissions. Only explicit `auto`
may span the manifest's authorized providers. The Reviewer must be a different,
stronger model according to explicit capability metadata or approved review
pairs; this relation holds for every approved fallback as well. Operate through
`agent-kit dispatch run` or `dispatch next-fallback`, not an arbitrary resolver
candidate. Do not choose a named provider the user did not request; an omitted
provider applies the manifest default or order. Reviewer resolution needs the
Developer model and fails with `REVIEW_PAIR_REQUIRED` rather than returning a
same-model or weaker Reviewer. Record the approved plan with
`state.py dispatch <feature> <plan-id>` so compaction or resume does not fall
back to a resolver; a whole-diff review uses `review-start`/`review-result`
with the `FEATURE` id. Native Task/subagent delegation cannot assume a per-call model
override; installed model metadata is not effective execution evidence.

Dispatch only the role's compact `ContextCapsule`: objective, acceptance,
decisions, paths/diff, dependencies, known failures, and gates. Record effective
model, effort, token/cache/cost facts, outcome, gates, and mismatch in a
`DispatchReceipt`; never persist prompts, transcripts, reasoning, sessions, or
credentials. Verified historical consumption may reorder candidates within the
same floor, but never lower capability, independence, security, or gates.

A quota, rate-limit, unavailable-model, or context-window response is terminal for that child:
do not retry it or wait indefinitely. Use only the fallback order already
approved in the plan, including its eligible provider-local alternatives.
Credit exhaustion or authentication failure excludes that provider for every
role in the plan; quota and rate limits exclude only the model. Any model outside
the approved activity requires a new proposal; a named provider stays strict and
only `auto` may change provider. If the harness cannot cancel a pending child,
record it as blocked/cancelled, prevent dependent dispatch, and tell the
operator the exact UI cancellation needed. The launcher records only the
failure category and reported retry delay. When no approved route remains it
records a capacity wait while classification and required gates stay
unchanged; it never consumes the code-convergence budget. Persisted circuits
keep failed routes excluded, so recovery needs a new approved proposal.

Use `core/communication.md` for instruction clarity and adaptive output. Use
`core/exploration.md` for evidence-driven exploration and stop conditions.
