# Installation, model routing, and activity approval

## Ownership

`agent-kit` owns the managed framework copy, its marked `AGENTS.md` block,
generated harness adapters, their checksum ledger, the model catalog lock, and
ephemeral proposal/plan/receipt files under `.agent-managed/`.

The project owns `.agent-framework.toml`, `.ai-memory.toml` immediately after
bootstrap, `.specs`, evidence, metrics, handoffs, source, tests, documentation,
workflow hooks, and every harness extension not present in the ledger. Neither
`sync` nor `init --force` rewrites an existing `.ai-memory.toml`.

## Initial installation and repair

```bash
agent-kit init --profile flutter
agent-kit init --profile laravel --harness opencode --harness claude
agent-kit init --force --yes
agent-kit init --force --reuse-model-lock --yes
agent-kit init --force --orchestrator-model gpt-5.6-sol --yes
```

With a valid manifest, forced initialization reuses its profile and harnesses
unless flags override them. Without a valid manifest, `--profile` and at least
one `--harness` are required. Non-interactive forced initialization requires
`--yes`.

Before changing the project, a forced reinstall stages the selected harness
mappings and validates the model catalog. It inventories affected paths, writes
a recoverable snapshot under `.agent-managed/backups/reinstall-<id>/`, repairs
managed assets, removes only obsolete ledger entries, and runs `doctor`. Any
failure restores the inventory. It never recursively removes `.opencode`,
`.codex`, `.github`, or `.claude`.

## Local project memory (including restricted environments)

For a new project without ai-memory, run
`agent-kit init --profile generic --harness opencode --provider copilot --no-ai-memory`
(select the project's actual profile). Existing consumers set `ai_memory = false`
in the manifest, then run `agent-kit sync`. No memory bootstrap or environment
probe/repair is performed. This does not disable separately installed capture
plugins/MCP; verify that they are disabled in the corporate harness before
starting work. Do not use an external memory service for restricted projects.

Use the project's current ADR and history conventions, or `docs/adr/` and
`docs/engineering-history.md`. Read only relevant decisions or lessons; add
agreed decisions and reviewed reusable lessons with evidence links, not raw
sessions. These files are project-owned and survive sync/reinstall. See
`core/memory.md`. They work with ai-memory enabled too.

## ai-memory bootstrap

When `ai_memory = true`, `init`, `init --force`, and `sync` use the same
idempotent bootstrap. Output is `created`, `preserved`, `disabled`, or `invalid`.
Identity priority is explicit `--memory-workspace`/`--memory-project`, Git
remote/path inference, then normalized parent/repository names. Technology
profiles add sensitive-path defaults only during creation.

`doctor` fails on a missing or invalid enabled config and warns when minimum
`.env`, key, or secret protections are absent. It never repairs an existing
project-owned file. `diff` previews `create`, `preserve`, `disabled`, or
`invalid`.

## Catalog and classification

```bash
agent-kit catalog show
agent-kit catalog refresh
agent-kit catalog refresh --orchestrator-model <model-id>
agent-kit route explain T33 --harness opencode --provider openai
agent-kit route simulate T33 --harness opencode --provider openai --json
```

The lock records normalized `ModelDescriptor` facts: provider/model ID, display
name, input/output/reasoning price where available, cost tier, coding/review/
reasoning/tool capability, context/output limits, availability and metadata
source. Unknown models remain valid catalog entries; project-owned
`[model_metadata]` overrides can add facts without modifying routing code.

The default policy is intentionally asymmetric:

- Orchestrator: `CAPABILITY_FIRST`, prioritizing reasoning and tool capability,
  then cost among equivalent candidates.
- Developer, Planner, Reviewer, QA, Explorer, Researcher, Verifier and
  mechanical roles: `COST_FIRST`. Capability, tool support and context are
  constraints; expected execution cost is the optimization target.

When input/output prices are known, selection compares estimated execution cost.
Otherwise it uses `ECONOMY`, `STANDARD`, then `PREMIUM`. No production routing
rule depends on a model name.

Classification order is declared task metadata, valid persisted classification,
then deterministic inference. LOW-confidence inference returns
`CLASSIFICATION_REQUIRED`. Complexity and risk establish gates and required
capabilities; they do not automatically select a premium worker.

## OpenCode with GitHub Copilot provider

For corporate environments where OpenCode is the allowed harness and GitHub
Copilot is the only authorized model provider, configure the project once:

```bash
opencode
```

Inside OpenCode, run `/connect`, select GitHub Copilot, and complete the
OAuth/device login. Authentication stays with OpenCode; the framework never
reads, persists, or logs Copilot tokens. Then check `/models` to confirm the
entitled models.

Back in the terminal:

```bash
agent-kit init \
  --profile flutter \
  --harness opencode \
  --provider copilot
```

This persists `control harness = opencode`, `default provider = copilot`,
`allowed provider = copilot`, and `strict provider = true` in
`.agent-framework.toml`:

```toml
[provider]
default = "copilot"
allowed = ["copilot"]
strict = true
```

Re-running `agent-kit init --force` without `--provider` reuses the persisted
policy, like other persisted settings. Copilot models are discovered
dynamically through `opencode models --verbose` on V1 and
`opencode models --standalone` on V2 with local provider filtering (`github-copilot` is normalized to the framework provider
`copilot`); nothing is hardcoded because entitlements vary by company,
account, plan, policy, and region.

Diagnose and verify:

```bash
agent-kit env --check
agent-kit doctor
agent-kit catalog show
agent-kit route simulate T33 \
  --workflow continue \
  --harness opencode \
  --provider copilot \
  --json
```

In strict mode there is no silent fallback to another provider: quota,
rate-limit, or unavailable-model failures advance only within previously
approved Copilot fallbacks, otherwise `CIRCUIT_OPEN`. A missing or
unauthorized Copilot surfaces as `COPILOT_PROVIDER_UNAVAILABLE` in `doctor`
and `ORCHESTRATOR_UNAVAILABLE` when no entitled model meets the
control-plane floor. Omitting `--provider` resolves to the project default
(`copilot`), never to cross-provider `auto`.

## Per-activity proposal and approval

```bash
agent-kit continue T33 --harness opencode --provider openai --propose --json
agent-kit continue --approve <proposal-id>
agent-kit continue --approve <proposal-id> \
  --model developer=<model-id> \
  --model reviewer=<model-id>
agent-kit continue T33 --harness opencode --provider openai --yes
```

The proposal lists every discovered provider model. Models below the role floor
or without an executable route are shown disabled with a reason. Stronger
models may be selected without reclassification. The Orchestrator is locked;
change it persistently with `--orchestrator-model` during init/reinstall/catalog
refresh.

A proposal is bound to task, adjacent state, and catalog hashes. Changes make it
stale. Non-interactive execution without `--propose`, `--approve`, or explicit
`--yes` returns `INTERACTION_REQUIRED`. Provider names are strict; only `auto`
may cross provider boundaries. The approved plan contains the allowed fallback
order, so any unlisted fallback requires a new approval.

## Context and receipts

Each plan role contains a `ContextCapsule` with only objective, acceptance,
decisions, paths/diff, dependencies, known failures, and gates. Adapters load
that capsule, project rules, and relevant protocol sections instead of replaying
the full conversation or all skills.

```bash
agent-kit dispatch record \
  --plan <plan-id> \
  --role developer \
  --result PASS \
  --effective-model <model-id> \
  --input-tokens 1200 \
  --output-tokens 300 \
  --cache-tokens 800 \
  --gate "unit tests PASS"

agent-kit usage report --json
```

Receipts contain fact-only execution metadata. An unapproved effective model is
rejected as `MODEL_MISMATCH`. Prompts, transcripts, sessions, reasoning, and
credentials are not accepted or stored.

Workers receive a low/very-low context and output budget by default. The
Orchestrator has high context/reasoning and medium output budgets. Capsules pass
task, acceptance, owned paths, relevant decisions, gates and artifact references
only. Large command output is reduced to command, exit context, relevant error
lines and a full-log reference.

Escalation is progressive (`ECONOMY -> STANDARD -> PREMIUM`) and centrally
validated. It requires evidence such as missing capability/tool support,
insufficient context, an invalid patch, repeated implementation failure or review
convergence failure. One repair on the same model and at most two tier
escalations are allowed; exhausted work uses the existing human escalation path.

On a verified quota, rate-limit, or unavailable-model failure, advance the
plan's circuit breaker without inventing a route:

```bash
agent-kit dispatch next-fallback \
  --plan <plan-id> \
  --role developer \
  --failed-model <model-id> \
  --json
```

The command returns only the next approved route. Exhaustion returns
`CIRCUIT_OPEN` and requires a new proposal.

## Harness capability notes

- OpenCode uses project agents and bounded permissions; its model-specific
  routes dispatch the corresponding generated agent. The framework deliberately
  does not set `steps`, because that would terminate long orchestrations instead
  of letting approved activity budgets and circuit breakers govern cost.
- Codex keeps the root session unchanged and supplies explicit model and
  `model_reasoning_effort` to subagents.
- Copilot uses `.github/agents`, `.github/instructions`, and `.github/prompts`;
  effort remains a plan/receipt contract because its portable custom-agent
  frontmatter has no shared reasoning-effort field.
- Claude Code uses `.claude/agents` and `.claude/commands`, with model, effort,
  tools, and bounded worker turns; the Orchestrator has no fixed turn cap, and
  per-invocation model selection follows the approved plan.

Adapter formats track the official references: [OpenCode agents](https://opencode.ai/docs/agents),
[Codex subagents](https://developers.openai.com/codex/multi-agent),
[Copilot custom agents](https://docs.github.com/en/copilot/reference/custom-agents-configuration),
and [Claude Code subagents](https://code.claude.com/docs/en/sub-agents).

## Manifest renewal

Normal `agent-kit sync` removes the retired Decision Plane and rewrites the manifest only when obsolete settings are present. Existing provider restrictions, project rules, model approvals, and harness settings are preserved. A failed sync restores the previous manifest and managed generation. New manifests omit the Decision Plane entirely, along with unused historical defaults `orchestration = true`, `caveman = true`, `[project] rules = "AGENTS.md"` and `[verification] tests = true / analyze = true`. Sync removes only those exact generated defaults; custom values are preserved. Tests and review still follow project rules and risk, not these flags.

See [OpenCode 1/2 compatibility](opencode-compatibility.md) for agent, skill,
permission, CLI and plugin migration checks.
