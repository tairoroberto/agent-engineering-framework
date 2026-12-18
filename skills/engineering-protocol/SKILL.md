---
name: engineering-protocol
description: Shared, project-agnostic engineering orchestration for Codex and OpenCode.
---

# Engineering protocol

Approved task implementation authorizes local atomic commits only after gates,
required independent review, required QA and `passed`. Read `../../core/commits.md` before
committing. Use an isolated task/delivery branch, stage only owned paths, include
task status, and never commit in the primary/protected branch. Remote actions
still require explicit approval; read-only roles never commit.

Load only documents needed. Canonical policy lives in `../../core/`; do not copy or override it here.

1. Read project AGENTS.md and `.agent-framework.toml`.
2. Read relevant core policy: principles and communication always; spec-contract before any feature/fix that writes code; exploration for discovery; orchestration for delegation; verification for review/gates; memory for substantial/resumed work; handoff for transfer; Caveman for communication.
3. Read selected profile and project rules. Project rules choose commands, architecture, domain behavior, release policy.
4. Load `../../agents/` role guidance only for dispatched role.
5. Use `../../state/routing.py validate` before formal dispatch and `sync` to project task readiness/evidence. Resolver output is classification/discovery, not activity approval or a dispatch contract. Present an `agent-kit` ModelProposal, obtain approval and execute its DispatchPlan; record it with `state.py dispatch <feature> <plan-id>` so compaction/resume keeps the approved models; whole-diff reviews use `review-start/review-result <feature> FEATURE`. Omit `--provider` unless the user names one. Reviewer resolution requires `--developer-model` and returns REVIEW_PAIR_REQUIRED rather than a same-model or weaker Reviewer. Quota/rate-limit/unavailability advances only through its approved fallbacks. Explicit `auto` stays inside authorized providers; a named provider is strict. If native cancellation is unavailable, block dependent dispatch and request UI cancel. Sync/catalog refresh is separate installation maintenance, never a failover mutation of loaded configuration. Do not lower gates, capability or provider constraints to force a route.

Protocol owns the portable state baseline in `../../state/`: use it unless the
manifest declares a project-owned compatible state provider. State data remains
project-local at `.specs/features/<feature>/state.json`; it contains compact
evidence and handoff only, never harness sessions, transcripts, reasoning, or
credentials. Project rules own test commands, business rules, and any richer
state extension. Harness adapters explain discovery only. ai-memory is
historical context, never authority.

Before review, the Developer runs the required gates and returns scoped facts.
The Orchestrator verifies the evidence and records closure through the state
runtime on delegated work. A gate decision reuses only an identical PASS
for the same task boundary, source, kind, and command; it escalates an identical
FAIL instead of retrying it. Reviewer returns one `BLOCKER`/`MAJOR`/`MINOR`
batch. The state execution policy, not a harness turn limit, bounds review/fix
and no-progress loops. Use one Developer with mandatory tests for LOW/LOW unless stronger checks apply.
All other work requires a different, stronger Reviewer; Reviewer includes adversarial analysis. QA is conditional on explicit/persisted task/project acceptance
and only runs non-mutating verification.

Execution default: after plan/task approval, continue ready tasks without
routine continuation questions. `../../core/verification.md` selects only
impact-relevant or explicitly required checks: batch edits, format touched
supported files once if applicable, reuse evidence, fix concrete failures and
rerun only invalidated checks. Stop after required acceptance passes.

Runtime model changes use an approved `agent-kit` DispatchPlan and its listed
fallbacks. Use `dispatch run` for fresh per-invocation model selection; native
Task/subagent uses loaded adapters and cannot assume model overrides. Do not
rewrite agents, routing, plugins, permissions or gates to recover a failed
model. Cross-provider automatic fallback requires explicit `auto` within the
authorized list. Exhausted persistent circuits need a new approved proposal,
not repeated `continue --yes`. Missing effective model/effort evidence remains
unverified; requested configuration is not proof of execution.
