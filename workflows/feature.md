# Feature workflow

Intent: take a product or technical feature, or a fix, from requested outcome to proportionately verified result.

1. Load project rules, manifest, selected profile, and only relevant `engineering-protocol` sections.
2. Use targeted ai-memory only when a prior decision, subsystem history, failed approach, or handoff could change the scope. Treat it as historical evidence, never authority.
3. Size the work before writing code (see `core/spec-contract.md`): an untracked change the operator declares LOW/LOW may run inline with `--trivial`; the request text never grants that. Everything else goes through the spec path below. `agent-kit feature|continue` enforces this: it refuses a proposal with `TASKS_REQUIRED` or `TASKS_NOT_SYNCED` until tracked tasks exist.
4. Spec path, all under `.specs/features/<feature>/` with no extra instruction from the user:
   - Specify with `tlc-spec-driven`: discover facts in code/docs yourself, ask the user only real decisions (scope, behavior, trade-offs), and write `spec.md` with numbered requirements/scenarios and open questions. Add `design.md` only when the size calls for it. A bug fix uses a short spec: defect, expected behavior, regression scenario.
   - Tasks: write `tasks.md` in the framework task contract (`### T<n>:` with Complexity, Risk, Depends on, Where/Owned paths, Requirement, Done when, Tests, Gate, First gate).
   - Run `state.py spec-validate <feature>` before presenting spec/design/tasks for approval. Fix structural errors first. Blocking open questions stay blocking; validator success never resolves them.
   - After approval: `state.py new <feature>` (first time), `routing.py validate .specs/features/<feature>/tasks.md`, `routing.py sync <feature>`. Re-run `sync` after any tasks.md change.
5. Generate and present `agent-kit feature <feature> --harness <active> --propose --json` (add `--provider` only when the user names one); execute only its approved `DispatchPlan` and record it with `state.py dispatch <feature> <plan-id>`. Low-confidence classification blocks until complexity and risk are declared.
6. Keep simple, clear, local work single-agent. For complex, uncertain, independently parallelizable, or review-sensitive work, have the orchestrator selectively delegate with bounded ownership and Caveman handoffs.
7. Implement each task through project architecture and profile guidance. The Developer runs task-required gates and returns scoped facts. The Orchestrator records verified closure (`developer-close`) before dispatching review (`review-start`/`review-result` per task). Before rerunning a gate, use the convergence decision; do not repeat an identical PASS or FAIL against unchanged scoped source. Send each role only its compact `ContextCapsule` using `core/delegation.md`; project rules select tests, commands, releases, and business constraints. Record effective model, effort, consumption, result, and gates as a fact-only `DispatchReceipt`.
8. Use one Developer with mandatory tests for LOW/LOW unless stronger checks apply. Otherwise require Developer gates plus one fresh independent, stronger Reviewer, including adversarial analysis. BLOCKER/MAJOR findings go to one Developer fix batch; MINOR findings do not reopen automatically. One QA at the required depth runs only for explicitly required independent/environment acceptance or persisted verification. Do not add duplicate QA or unconditional post-QA review. Required independent execution cannot be replaced by review.
9. After each task's current gates, required independent review and required QA pass, mark it `passed` and create its local atomic commit under `core/commits.md`. Approved implementation supplies this conditional authority only in an isolated task/delivery branch. Include code/tests/task status together; never absorb pre-existing work. Remote actions still need explicit authorization. Close with feature-level review when useful, full gates, `validation.md`, and `state.py close`.
10. Record only authorized durable memory and leave a compact handoff when continuation is needed.

Do not force ceremony, delegation, or a full memory read for trivial work.

After spec/task approval, continue all ready tasks through implementation,
relevant validation and bounded fixes without routine continuation questions.
Apply `core/verification.md` for impact-selected checks, batched edits, evidence
reuse and stopping after acceptance. Preserve project requirements and approval
boundaries; pause for real blockers or material scope/risk changes only.
