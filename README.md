# Agent Engineering Framework

Local-first, language-neutral engineering behavior for AI agents. It keeps one versioned framework, thin harness adapters, technology profiles, and local project rules separate.

New implementation requests use [Engineer](docs/engineer.md) in the primary session. OpenCode users can type `/engineer`. Explicit legacy dispatch commands remain available.

[Checklist de evolução e próximas entregas](docs/checklist-evolucao.md)

## Layers and authority

`Framework -> technology profile -> project rules` is loading order. Authority: `framework invariants -> project AGENTS.md -> current source -> ai-memory history`. Memory is historical evidence, never a rules engine.

Framework owns how agents cooperate. A project owns architecture, commands, release policy, domain rules, and AGENTS.md outside managed block.

## Decision Plane (disabled by default)

The optional Decision Plane observes existing workflow without becoming workflow
authority. It stays disabled unless operators manually opt in. Its three-plane
boundary is:

```text
Deterministic Plane          Decision Plane                  Generative Plane
state + routing + gates  ->  Decision Engine -> Profile     -> proposal/approval
convergence authority        -> Policy -> Execution Tier    -> Model Router
                              -> fallback/confidence/audit  -> harness execution
```

The Decision Engine receives only bounded authoritative facts, normalizes them
into a task profile, and evaluates pure policy. Execution tiers map to the
existing model classes; the Model Router still selects the concrete model.
Provider attempts are ordered and one-shot: official Jev opt-in first, then
deterministic-safe fallback. `TYPESAFE_API_KEY` is environment-only. Unknown or
low-confidence evidence is recorded and can recommend
escalation, but cannot weaken deterministic floors. Fact-only audit records
capture confidence, fallback, recommendation, and comparison data without
prompts, payloads, transcripts, reasoning, credentials, or full diffs.

Configuration is opt-in and safe by construction: absent or `enabled = false`
means no decision context, provider, or audit work. The only accepted modes are
`disabled` and `shadow`; shadow mode may write runtime observations, but never
changes tasks, gates, convergence, roles, proposal identity, approval,
fallback order, model selection, harness commands, or dispatch. Decision output
has no influence on workflow. See the [Decision Plane design](.specs/features/decision-plane-foundation/design.md),
[specification](.specs/features/decision-plane-foundation/spec.md), and
[operator contract](docs/model-routing-and-installation.md) for details.

The official HTTP Jev adapter is available only through explicit operator
opt-in. It is disabled by default and runs shadow-only, non-authoritatively; see
the [operator contract](docs/model-routing-and-installation.md). Explicit
configuration uses the official adapter rather than an `UNSUPPORTED` placeholder.

## Install

```bash
/path/to/agent-engineering-framework/bin/agent-kit init --profile flutter
/path/to/agent-engineering-framework/bin/agent-kit init --force --yes
/path/to/agent-engineering-framework/bin/agent-kit install
/path/to/agent-engineering-framework/bin/agent-kit doctor
/path/to/agent-engineering-framework/bin/agent-kit sync
/path/to/agent-engineering-framework/bin/agent-kit env --check
```

`init` creates `.agent-framework.toml`, copies lazy-load assets to `.agent-managed/agent-engineering-framework/`, backs up AGENTS.md once, and adds only its marker block. When ai-memory is enabled it creates `.ai-memory.toml` only when absent; that file becomes project-owned immediately and is thereafter preserved byte for byte. `sync` uses the same idempotent bootstrap.

For consumers, run `agent-kit sync` to update managed runtime, adapters, and
documentation; it does not change project-owned configuration. Managed asset
sync never enables Jev: manifest opt-in and `TYPESAFE_API_KEY` remain manual.
Follow the [consumer sync procedure](docs/command-workflow-migration.md).

`agent-kit sync --update-manifest` is the one opt-in sync exception: it additively
fills missing canonical `[decision]`, `[decision.jev]`, `[decision.policy]`, and
`[decision.context]` keys or tables in `.agent-framework.toml` from the shipped
template. Plain `sync` never edits the manifest. The flag preserves every existing
value, comment, key order, unrelated section, and the file's newline style, and it
never flips `enabled` to true or writes a credential: a missing `enabled` is always
materialized as `false`. It is section-aware, so duplicate `[decision*]` headers,
duplicate keys, non-canonical keys inside a managed section, and value-type
mismatches are rejected before any managed write. On change it writes a one-time
exact backup to
`.agent-managed/backups/agent-framework.toml.before-update-manifest`, writes the
manifest atomically, reparses the result, and prints `MANIFEST: updated` or
`MANIFEST: unchanged` before continuing the normal sync. Repeat runs are
byte-identical no-ops. Enabling Jev afterwards remains manual: set
`[decision] enabled = true`, keep `providers` including `"jev"`, and export
`TYPESAFE_API_KEY` yourself.

In an interactive `init`, the CLI also offers `Adicionar agent-kit ao PATH ...? [y/N]` when its managed entry is absent. Zsh targets `~/.zshrc` and Bash targets `~/.bash_profile`. The default is no, the entry is idempotent, and non-interactive initialization never changes the shell profile, including with `--yes`.

`init --force` repairs a partial or corrupted managed installation. It reuses a valid manifest unless explicit profile/harness flags override it, stages and validates model selection before project writes, creates `.agent-managed/backups/reinstall-<id>/`, removes only obsolete ownership-ledger files, runs `doctor`, and rolls the inventoried paths back on failure. Non-interactive use requires `--yes`; `--reuse-model-lock` keeps a valid lock. It never recursively deletes harness directories or touches `.specs`, source, evidence, project extensions, or existing ai-memory configuration.

`sync` also installs discoverable adapters for OpenCode (`.opencode`), Codex (`.codex`), GitHub Copilot (`.github/agents`, instructions and prompts), and Claude Code (`.claude/agents` and commands). These define roles, bounded capabilities, compact-context loading, and harness-local model mechanics. Existing files are backed up on adoption. Later manual edits to a managed adapter are diagnosed instead of silently overwritten. A project with audited harness-specific state/gate adapters may declare `[harness] managed_adapters = false` and keep that override local.
If a framework-owned adapter must be restored, `agent-kit sync --replace-managed` first creates a timestamp-free managed backup and then restores only that managed file; it never alters project rules or source.

`install` registers the framework home in user configuration, never in a consumer repository. `status` reports selected profile/protocol/registry. `diff` is read-only and reports whether managed assets or routing block would change. `env --check` is also read-only: it diagnoses Node.js/npm/npx, ai-memory, Caveman, TLC Spec-Driven, and available harness integrations. Plain `env` previews only known repairs and asks for approval; `env --yes` applies that preview non-interactively. `env --json` emits a structured read-only report and cannot be combined with `--yes`. Managed project-local assets are intentional: current Codex/OpenCode discovery differs, while one agent-kit-generated copy gives both harnesses the same protocol without hard-coded consumer paths or manual copies.

The canonical `ModelRouter` applies one global default: the Orchestrator is
reasoning/capability-first; every other role is cost-first. Capabilities and
context are eligibility constraints, then the router selects the lowest expected
cost model from the current provider catalog. Complexity and risk select gates,
not premium worker models. `.agent-managed/model-catalog.lock.json` stores
normalized availability, capability and pricing metadata without vendor IDs in
the policy. A named provider is strict: no cross-provider fallback is allowed
unless a project explicitly requests `auto` with more than one allowed provider.

Corporate setups can run OpenCode as the harness with GitHub Copilot as the
only allowed provider: authenticate via `/connect` inside OpenCode, then
`agent-kit init --profile flutter --harness opencode --provider copilot`.
The project persists `[provider]` with `default/allowed/strict`, discovers
entitled Copilot models dynamically through `opencode models` (never stored
credentials), and refuses silent fallback to any other provider. See
[model routing and installation](docs/model-routing-and-installation.md) for
the full flow (`env --check`, `doctor`, `catalog show`, `route simulate`).

Before `continue`, `feature`, or `review` dispatches agents, `agent-kit` creates
a hash-bound model proposal for Orchestrator, Developer, Reviewer, and
explicit or persisted acceptance-required QA. The
user approves it or supplies per-role model overrides; these choices never leak
to another activity. Non-interactive execution requires explicit `--approve`
or `--yes`. Every role receives a compact `ContextCapsule`, and execution is
recorded as a fact-only `DispatchReceipt` with model, effort, token/cache/cost,
 result, and gates—never prompts, transcripts, sessions, or reasoning. Worker
 capsules have role budgets and reference canonical artifacts rather than copying
 state or logs; long tool outputs are compacted to actionable failure evidence.

Use `agent-kit tasks list` to show open tasks from every canonical feature state.
Add `--feature`, repeated `--status`, `--all`, or `--json` for focused and
machine-readable task views.

Use `agent-kit status` for a compact operational snapshot, or `agent-kit status
--json` for filenames, branch heads, commits outside local `main`, canonical task
states and recorded gate/review references per accessible Git worktree. This is
read-only and deterministic: no model calls, sync, pruning or integration. Task
counts are per worktree; duplicated feature copies remain visible. Recorded
validations are not a current-source approval. Missing processes, usage samples
or worktree paths remain unknown or unavailable. Process candidates expose only
names/PIDs; their project ownership is unknown. Token totals cover existing
receipts in the selected worktree, with partial coverage indicated in JSON.

## Ownership

Framework: `.agent-managed/agent-engineering-framework/**`, content between `agent-framework` markers in AGENTS.md, model lock/runtime contracts, ledger-listed generated harness profiles/configuration, and framework workflow adapters. Project: AGENTS.md outside markers, manifest values, existing `.ai-memory.toml`, `.specs`, source, architecture, tests, domain rules, state providers, workflow hooks, and non-ledger harness extensions.

## Harnesses, profiles, memory

Codex, OpenCode, Copilot, and Claude Code load the same managed core; adapters define discovery/capability only. `generic`, `flutter`, `laravel`, and `kotlin-multiplatform` contain reusable discovery/validation guidance only. Use ai-memory through targeted retrieval; current source and project rules win contradictions.

`skills/engineering-protocol` is the single shared protocol activation point. It composes canonical `core/` policy rather than duplicating it. Technology profiles and project extensions supply only their own layer.

OpenCode 1 and 2 share the same generated adapters. The framework detects the installed major for model discovery and isolated V2 dispatch, and `doctor` checks agent/skill contracts and migration risks. See [OpenCode compatibility](docs/opencode-compatibility.md) for validation commands and plugin limitations.

## Portable state and cross-harness continuation

Opt-in [execution reliability tools](docs/execution-reliability.md) add TLC
artifact validation, offline measured gates, source-bound checkpoints and explicit
worktree/resource leases. These foundations do not enable parallel dispatch or
automatic correction by themselves. Real model-switch acceptance remains separate.

The framework default stores compact, harness-neutral work state in
`.specs/features/<feature>/state.json`. The managed `state/` assets provide a
schema plus `state.py` and `validate_state.py`. Use `state.py new <feature>`,
`validate <feature>`, `get <feature> --json`, `mark`, `gate`, and `handoff`.
OpenCode and Codex read the same file, reconcile it with Git/source/project
rules, then resume. `lastHarness` is diagnostic only. State must never contain
sessions, transcripts, chain-of-thought, credentials, or secrets.

## Automatic routing recovery

An empty model class is a routing gap, not proof that no model can do the work.
When the provider has a capable catalog model with an existing adapter for the
same role, `routing.py resolve`/`resolve-class` reports the cheapest eligible
candidate with `selectionBasis: catalog-recovery`, preserving the provider,
capability floor and excluded failed models. Review and QA recover within their
own role families. A stronger discovered OpenCode model also populates supported
lower coding classes during sync, so a provider need not expose an
economy-labelled model to implement a small task.

Recovery is classification/discovery input, not dispatch authorization. The
candidate is executed only after it appears in an approved `ModelProposal`, and
recovered Reviewers still need a valid review pair: `resolve-class ... reviewClasses`
requires `--developer-model <model>` and returns `REVIEW_PAIR_REQUIRED` when no
candidate in the provider scope is a declared pair or explicitly stronger. A read-only resolve never
rewrites routing files. `agent-kit sync` materializes generated routes/agents
under existing ownership and backup rules; refresh a stale catalog once with
`sync --refresh-models`. No model ID, capability, price or authentication is
invented. If no capable executable candidate remains, report the actual missing
capability.

## Execution convergence

Opt-in [execution automation](docs/execution-automation.md) adds persistent
bounded corrections, explicit two-worktree batch dispatch and native V1
pre-compaction checkpoints. It never approves its own work or merges branches.

Approved implementation permits one local atomic commit per `passed` task after
required gates and independent review, only in an isolated task/delivery branch.
Push, PR, merge and deploy remain separately authorized. Existing mixed-owner
work is never absorbed. See [local commit policy](core/commits.md).

After plan/task approval, execute all ready tasks in dependency order without
routine continuation questions. Complete related edits before routine checks;
run only checks that cover changed behavior or explicit project requirements.
Gate classes are options, not a format/analyze/test/build checklist. Format only
changed supported files once when applicable. Reuse current evidence, batch
concrete fixes, rerun only invalidated checks, and stop after acceptance passes.

Developer Closure proves technical readiness, not review approval. The
Developer returns compact evidence for the selected gates before review. For
delegated work the Orchestrator records the gates and closure in canonical state.

The optional `**First Gate**`, `**Gate Workdir**`, `**Expected Evidence**`,
and `**Reference**` task fields carry the first command, project-relative
working directory, intended result, and local example into the initial
Developer capsule. The framework passes them as project guidance.

`agent-kit dispatch observe-opencode <session-export.json>` reports tool calls,
repeated lookups, visible permission denials, observed tokens, and time to the
first recognized test when timestamps are available. CLI-managed OpenCode
dispatches add available counts to their receipt. Counts reflect events exposed
by the harness and are advisory. The observer keeps no commands, paths, or logs.

Reviewer remains read-only, uses a different explicitly stronger model, and
includes adversarial analysis in one `BLOCKER`/`MAJOR`/`MINOR` batch. QA remains
non-mutating and is dispatched once at the required depth only for declared
(`qa-targeted`/`qa-adversarial`) or persisted independent acceptance, not merely
because risk is HIGH/CRITICAL.

Model/provider changes are activity-local operations on an approved dispatch
contract, not agent/configuration edits. Explicit `--provider auto` can fail over
across the authorized provider list; a named provider remains strict.
`provider.order` selects consumption priority (for example Copilot before
jarvix-gateway); `--provider-order` overrides it for one new proposal. Explicit
credit exhaustion skips that provider across roles in the approved plan.
Persisted circuits exclude failed candidates across continuation. Exhaustion requires a
new approved proposal after recovery. Model/effort configuration without an
effective receipt is reported as unverified. See the
[runtime selection guide](docs/runtime-selection.md) for curated review pairs,
permissions, exception gates and consumer migration.

Gate evidence is hash-bound to the task boundary, current source, class, and
command. An identical PASS can be reused; an identical FAIL is not retried
automatically. Review/fix, repeat-failure, and no-progress budgets live in the
portable execution policy. Exhaustion becomes `blocked` plus
`human_escalation`, never an endless loop. Provider quota and external/tool
failures stay separate from this budget.

A project with an audited richer state implementation may declare
`[state] provider = "project"` plus its command in `.agent-framework.toml`.
That implementation must keep the same authority boundary: project-local
evidence/handoff, no harness-owned continuation state.

## Daily operation

For a simple task, load project rules, relevant profile, and source; remain single-agent. For uncertain or broad work, the orchestrator may dispatch Explorer, Implementer, Reviewer, and Verifier with bounded ownership. Handoffs use `GOAL/STATE/FILES/DECISIONS/VERIFY/RISKS/OPEN`; no transcript or chain-of-thought transfer.

## Shared workflows and commands

The canonical workflows are `continue`, `feature`, and `review` under `workflows/`. They compose the engineering protocol; they do not duplicate its orchestration, Caveman, memory, review, or verification policy. `agent-kit sync` exposes them as OpenCode `/continue`, `/feature`, and `/review` adapters. `agent-kit install` exposes equivalent Codex global prompts as `/prompts:continue`, `/prompts:feature`, and `/prompts:review`; Codex custom prompts are global by product design, so no absolute framework path is written to consumers. Restart or open a new Codex session after installing prompts.

`/feature` is spec-first: unless the operator declares an untracked LOW/LOW edit with `--trivial`, the Orchestrator runs `tlc-spec-driven` Specify/Tasks into `.specs/features/<feature>/`, stops for approval, syncs `### T<n>:` tasks into state, and only then proposes models; `agent-kit feature|continue` enforces this with `TASKS_REQUIRED`/`TASKS_NOT_SYNCED`. See [spec and task contract](core/spec-contract.md).

Projects can add verification commands or workflow defaults through their rules/profile layer. A narrowly scoped, reviewed post-workflow hook may be declared in `[workflows.<name>]` in the project manifest when a project state owner must perform a final action; it may add project closure behavior but cannot remove framework verification/review requirements. Projects must not fork a workflow to do so. `agent-kit doctor` reports missing workflows, stale OpenCode adapters, and unavailable Codex prompts; `agent-kit diff` previews OpenCode adapter changes.

See [command workflow migration](docs/command-workflow-migration.md) for the Farm reference audit, ownership map, and semantic parity matrix.
See [installation and model routing](docs/model-routing-and-installation.md) for reinstall, ai-memory, proposal/approval, receipt, and four-harness operation.
See [guia de uso em português](docs/guia-de-uso.md) for step-by-step new-project setup, sync/force recovery, open-task listing, continuation, providers, and model selection.

## Add a profile or harness

Add `profiles/<name>.md` only for reusable technology discovery and validation. Add `harness/<name>.md` only for configuration discovery, tools, capability, and model-selection mechanics. Update `agent-kit` validation and tests. Product, company, language-specific architecture, and release rules do not belong in the core.

## Troubleshooting

Run `agent-kit doctor` for project installation integrity. Run `agent-kit env --check` for local prerequisites; it exits 0 only when required dependencies are ready and 1 when attention is required. It never installs Node.js. ai-memory automatic repair is available only on macOS and uses its fixed official release route after explicit approval; other platforms remain detection-only. Copilot receives ai-memory MCP configuration only, not lifecycle hooks. `agent-kit sync` repairs only framework-owned managed assets and its marker block.

## Upgrades and teams

Commit consumer-managed files in project. A teammate clones project plus a compatible framework release, then runs `agent-kit doctor`. Projects declare `framework_version = "1"`; incompatible majors fail doctor. Future packaging can retain this contract.

Communication uses [STE-inspired clarity](core/communication.md) before Caveman
compression. [Exploration](core/exploration.md) uses soft evidence-driven budgets
and the existing loop detector. [Mermaid](skills/diagrams/SKILL.md) loads only when
relationships benefit from a diagram. See the [evaluation procedure](docs/communication-evaluation.md)
for measuring outcomes and usage without assuming token savings.
