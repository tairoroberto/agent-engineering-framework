# Changelog

## Unreleased

## 1.15.0 — Engineer 3 (local project memory)

- Make project ADRs and concise local history a first-class, on-demand memory source; add `init --no-ai-memory` for restricted consumers without creating an external memory config. Preserve project-owned history and existing external memory settings.

## 1.14.0 — Engineer 3 (validated baseline)

- Promote the measured Engineer 3 candidate O and the validated manifest simplifications. Supersede the 1.13.0 experimental checkpoint/brief path without rewriting history. Dynamic model-pair selection is a separate future change.

- Honor `ai_memory = false` in environment diagnostics and repairs; keep global setup unchanged outside projects, and never alter separately installed hooks or MCP automatically.

- Retire the unused Decision Plane and regenerate consumer manifests on sync without its settings or unused historical template defaults. Preserve existing model/provider authorization and transactional rollback.

- Clarify QA disposition for demonstrated defects versus conflicting requirements or missing proof; exercise the existing same-source supplement and renewed handoff, without bypassing independent gates.

- Keep the approved QA design risk observation in compact bundle and digest-bound handoff, even after edits; no extra gate or hidden cases.

- Engineer 3.0.1: report native assistant-message deltas and the gap between authoritative ledger counters and partial step streams; legacy receipts remain readable.

- Give fresh OpenCode V2 role sends local titles to avoid a model call solely for naming. Keep cumulative session totals as the budget counter and explain auxiliary usage in stream gaps.

- Keep a managed-only AGENTS.md byte-identical on the first repeat sync while preserving local project rules.

- Reject a reserved {report} argument outside structured independent QA before creating new V3 ledgers or executing existing V3 gates; prevent accidental literal output files and wasted runs.

- Engineer 3.0.1: investigate existing contracts and architecture first, compact handoffs with full evidence retained locally, and summarize measured ledger usage per role. Preserve the Engineer 3 acceptance gates, approved models and prior ledger format.
- Recognize exact unittest and Flutter expanded outcomes, including sequential multi-file Flutter runs. Reject ambiguous repeated progress identities; preserve evidence gates.

- Bind V3 independent verdicts to the latest verified native prompt when a model omits or truncates a digest; reject conflicting hashes and preserve exact independent execution and frozen-suite checks.

- Preserve explicit side-effect counts while guarding lifecycle after synchronous callbacks and ownership before result publication; no new execution stage or mandatory test category.

- Clarify existing risk-based role defaults and deliberate QA opt-in; regression coverage ensures high/critical QA cannot be disabled. No gate-policy change.

## 1.13.0 — Engineer 3.1 (previous experimental release)

- Added role-specific briefs, explicit cold writer transfers, and incremental review. Superseded by the validated Engineer 3 baseline in 1.14.0.

## 1.12.0 — Engineer 3

- Add strict independent verification, compact resumptions, per-call usage and reports. Existing ledgers retain their protocol.

### Delivery quality and operating costs — 2026-12-19

- Track attempts through acceptance, measured checks, fixes, timings and sample coverage. Preserve unknown costs and distinguish observations from manual counters.
- Keep tests mandatory for single-developer LOW/LOW work. Preserve independent review for higher classes and verify the reviewer against native evidence.
- Support Jev 1.14 rounded responses in shadow mode. Reduce repeated dispatch context and protect pending reviews across compaction.
- Add an optional OpenCode V2 lifecycle package and safer recovery for interrupted worktree reservations. See [migration notes](docs/guia-de-uso.md#migração-de-consumidores-em-19122026) and [paired measurements](docs/consumo-pareado.md).

- Restore runtime-selection contracts that were documented and tested but missing from `main`: `review_pairs` (Reviewer must be a different, explicitly stronger model; missing pair blocks with `REVIEW_PAIR_REQUIRED`), `provider.order` consumption priority and `--provider-order`, provider-scoped `credits_exhausted`/`authentication` failover, proposal/plan `contractHash` integrity, configuration fingerprint invalidation, preserved persisted QA requirements on sync, serialized CLI dispatch and unverified model/effort receipts.
- Accept `jarvix-gateway` as a manifest provider and ship default `reviewPairs` in generated OpenCode, Codex and Claude routing.
- When the router's cheapest Developer has no declared review pair, propose the next eligible Developer that has one instead of blocking.
- `init --force --provider <name>` reselects an orchestrator lock that falls outside the new provider allowlist.
- `routing.py resolve-class ... reviewClasses` now requires `--developer-model` and applies the same review-pair contract as proposals (`reviewPairs`, `[review_pairs]`, explicit `[model_metadata]`); it fails with `REVIEW_PAIR_REQUIRED` instead of returning a same-model or weaker Reviewer from configured order.
- Review-only proposals (no Developer) prefer a declared review-pair target or explicitly stronger Reviewer over the cheapest one, and keep only equally strong Reviewer fallbacks.
- Sync orders reviewClasses only by explicit reviewCapability metadata and drops Reviewers the project declares `low` (unless the class would be empty).
- Orchestrator adapter and protocol: omit `--provider` unless the user names one, treat resolver output as discovery only, and persist the approved plan across compaction.
- State: `state.py dispatch <feature> <plan-id>` records the approved DispatchPlan (plan/proposal ids, contract hash, role agent/model/provider/fallbacks, bounded history) after verifying its contract hash; `review-start/review-result <feature> FEATURE` record a whole-feature review in `featureReview` with per-plan round limits and the `reviewer` gate.
- Spec-first execution: `agent-kit feature|continue` refuses proposals with `TASKS_REQUIRED` unless the operator passes `--trivial` for an untracked LOW/LOW change, or the target has `### T<n>:` tasks (request text never grants the exemption; `--trivial` is refused when a feature folder exists), and with `TASKS_NOT_SYNCED` until those tasks are in state. `review` is unaffected. New `core/spec-contract.md` defines tlc-spec-driven vs framework ownership, proportional fix sizing and the task format; the feature workflow runs Specify/Tasks into `.specs/features/<feature>/` and stops for approval before dispatch.
- `state.py close` also requires a recorded review round per task that needs a Reviewer (a PASS feature review counts for every task), and focused/required tests in the Developer Closure of HIGH/CRITICAL tasks.
- `routing.py sync` removes tasks deleted from `tasks.md` (refusing tasks still in progress) instead of failing validation.
- Breaking for direct resolver use: installed Orchestrator guidance from older syncs calls `resolve-class ... reviewClasses` without `--developer-model`, which now exits with `REVIEW_PAIR_REQUIRED`; only placeholder-free `[model_metadata]` (project overrides) counts as explicit reviewCapability.
- Consumers: in-flight features whose tasks are not `### T<n>:` (or not synced) now need `tasks.md` migrated to the task contract plus `routing.py sync` before `feature`/`continue` proposals; whole-diff `review` keeps working.
- Consumers: run `agent-kit sync`, then declare `[review_pairs]` or `reviewCapability` metadata for project models; approve a new proposal afterwards.

## 1.9.0

- Add shadow-only Decision Plane contracts, policy, audit, and loop lifecycle: the plane observes and records without changing dispatched execution or routing.
- Add the official TypeSafe/Jev HTTP provider with environment-only key resolution, strict bounded transport, and deterministic fallback behavior.
- Ship safe Decision Plane manifest defaults and documentation, and validate consumer sync against them.
- Add additive, backed-up, idempotent `agent-kit sync --update-manifest` migration that preserves existing project values and requires explicit manual activation.

## 1.8.0

- Add `agent-kit dispatch run` to launch fresh Codex, OpenCode, Claude Code, and GitHub Copilot sessions from an approved plan.
- Rebuild role-specific context capsules from current source and state, forwarding current review findings and scoped partial changes to a fresh Developer.
- Normalize quota, rate-limit, model-unavailable, and context-window failures; advance approved routes and preserve a recoverable capacity wait with retry timing.
- Allow approved `auto` fallback across configured harnesses while preserving strict named-provider boundaries.
- Verify effective model receipts and reject an unapproved effective model.

## 1.7.0

- Add Execution Convergence and Developer Closure to portable task state without introducing a parallel state machine.
- Let Developer run discovered project gates, including touched-file formatting, while Reviewer remains read-only and QA remains non-mutating.
- Record scoped gate/source/failure facts, reuse an identical PASS, and escalate an identical FAIL/no-progress instead of cycling automatically.
- Require one complete `BLOCKER`/`MAJOR`/`MINOR` review batch; bound review/fix rounds and use `blocked` plus `human_escalation` on exhaustion.
- Keep provider, tool, baseline, and external-dirty-worktree failures outside the code-convergence budget.
- Keep LOW-risk fast paths to Developer Closure plus Reviewer unless QA is explicitly required by risk, task verification, project policy, or acceptance.

## 1.6.0

- Bootstrap project-owned `.ai-memory.toml` idempotently with profile safety defaults, identity inference, doctor validation, and diff visibility.
- Add transactional `agent-kit init --force` repair with model preflight, recoverable inventory backups, ownership-ledger pruning, doctor validation, and rollback.
- Add a fingerprinted four-harness model catalog plus deterministic classification that blocks low-confidence inference instead of silently choosing MEDIUM/HIGH.
- Add per-activity model proposals, explicit approval, stronger-model overrides, compact context capsules, stale-input protection, strict providers, approved fallbacks, fact-only dispatch receipts, and usage reporting.
- Generate bounded adapters and workflow entry points for OpenCode, Codex, GitHub Copilot, and Claude Code.
- Leave OpenCode `steps` unset so the Orchestrator is not forcibly stopped mid-activity; cost control comes from approved routing, compact context, effort, and receipts.
- Use verified cost/token history to reorder eligible candidates without reducing model floors, review independence, safety, or gates.
- Offer an init-only `y/N` bootstrap for an idempotent `agent-kit` PATH entry in `.zshrc` or `.bash_profile`.
- Add `agent-kit tasks list` with feature/status/all/JSON filters and a Portuguese step-by-step operating guide.

## 1.5.1

- Make QA classify global gate failures outside a dispatched task boundary as `EXTERNAL_DIRTY_WORKTREE`, not a false task defect.

## 1.5.0

- Permit OpenCode QA to execute a small profile-specific allow-list of non-mutating verification gates while retaining read-only artifact permissions.

## 1.4.9

- Make managed harness synchronization preflight all adapters before writing.
- Add explicit, backed-up `agent-kit sync --replace-managed` recovery for a locally altered framework-owned adapter.

## 1.4.8

- Route Reviewer and QA through provider-aware candidates, including managed OpenAI OpenCode profiles.
- Treat quota, rate-limit, and unavailable-model errors as terminal child failures; document bounded fallback and pending-child handling.

## 1.4.7

- Make provider selection a hard OpenCode dispatch contract and add developer-side provider mismatch refusal.

## 1.4.6

- Require generated OpenCode orchestrators to forward `/continue` provider selection into formal routing.

## 1.4.5

- Add managed OpenCode OpenAI developer profiles and routing candidates using locally discovered OpenAI model IDs.

## 1.4.4

- Accept established compact task IDs (`T1` through `T999`) alongside zero-padded task IDs in portable routing/state.

## 1.4.3

- Add strict optional provider selection (`auto`, `openai`, `opencode`, `openrouter`, `copilot`) to continuation and formal routing.

## 1.4.2

- Add ordered, harness-local model candidates and safe quota/unavailability failover for formal task dispatch.

## 1.4.1

- Add deterministic harness resolution from portable task `modelClass` to the configured local agent/model.
- Generate and validate Codex/OpenCode routing maps with `agent-kit`.

## 1.4.0

- Promote the full V2 portable state runner from the Farm reference implementation into the framework.
- Support optional project routing/closure extensions without making a project own state runtime.
- Convert Farm state scripts into thin compatibility wrappers over the managed framework runtime.

## 1.3.0

- Add a versioned, harness-neutral portable feature-state baseline under `state/`.
- Add stdlib state creation, validation, compact gate/handoff recording, and cross-harness continuation tests.
- Let projects retain an audited compatible state provider through `[state] provider = "project"`.

## 1.2.0

- Make OpenCode and Codex agent profiles, harness configuration, and OpenCode gates adapters managed `agent-kit` assets.
- Preserve audited project-specific harness implementations through an explicit manifest override.

## 1.1.0

- Add canonical `continue`, `feature`, and `review` workflows.
- Generate thin OpenCode project command adapters and managed Codex global prompt adapters.
- Extend `agent-kit` status, diff, and doctor with workflow/adapter checks.

## 1.0.0

- Initial local-first framework: roles, Caveman, handoff, verification, memory protocol, Codex/OpenCode adapters, Flutter/Laravel profiles, `agent-kit`.
