# Feature workflow

Intent: take a product or technical feature from requested outcome to proportionately verified result.

1. Load project rules, manifest, selected profile, and only relevant `engineering-protocol` sections.
2. Use targeted ai-memory only when a prior decision, subsystem history, failed approach, or handoff could change the scope. Treat it as historical evidence, never authority.
3. Discover the relevant source and documentation. Define scope, acceptance outcome, complexity, risk, dependencies, and required verification before implementation. Before dispatch, generate and present `agent-kit feature <feature-or-intent> --harness <active> --propose --json` (add `--provider` only when the user names one); execute only its approved `DispatchPlan` and record it with `state.py dispatch <feature> <plan-id>`. Low-confidence classification blocks until complexity and risk are declared.
4. Keep simple, clear, local work single-agent. For complex, uncertain, independently parallelizable, or review-sensitive work, have the orchestrator selectively delegate with bounded ownership and Caveman handoffs.
5. Implement through project architecture and profile guidance. The Developer runs task-required gates and returns scoped facts. The Orchestrator records verified closure before dispatching review. Before rerunning a gate, use the convergence decision; do not repeat an identical PASS or FAIL against unchanged scoped source. Send each role only its compact `ContextCapsule` using `core/delegation.md`; project rules select tests, commands, releases, and business constraints. Record effective model, effort, consumption, result, and gates as a fact-only `DispatchReceipt`.
6. Default formal work to Developer gates plus one fresh independent, stronger Reviewer, including adversarial analysis. BLOCKER/MAJOR findings go to one Developer fix batch; MINOR findings do not reopen automatically. One QA at the required depth runs only for explicitly required independent/environment acceptance or persisted verification. Do not add duplicate QA or unconditional post-QA review. Required independent execution cannot be replaced by review.
7. Record only authorized durable memory and leave a compact handoff when continuation is needed.

Do not force ceremony, delegation, or a full memory read for trivial work.

After plan/task approval, continue all ready tasks through implementation,
relevant validation and bounded fixes without routine continuation questions.
Apply `core/verification.md` for impact-selected checks, batched edits, evidence
reuse and stopping after acceptance. Preserve project requirements and approval
boundaries; pause for real blockers or material scope/risk changes only.
