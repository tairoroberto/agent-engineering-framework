# Runtime selection and verification

Formal work defaults to Developer (implementation and applicable gates), then
one fresh independent Reviewer with adversarial analysis. One additional QA at
the required depth runs only when the task declares `qa-targeted`/`qa-adversarial`
Verification or state persists required verification — for example critical
security acceptance or real device/backend/environment checks. Risk still
selects gate depth and security/specialist concerns, but does not automatically
add agents.

## Approval and selection

Roles and permissions are installed configuration. Models are activity-local
dispatch choices. Providers must identify the native endpoint: OpenCode
`github-copilot` normalizes to `copilot`; `jarvix-gateway` is a separate provider,
not a Copilot alias. Authorization never follows an agent filename.

Example project-owned manifest additions (model availability/authentication
must already be configured in OpenCode; do not put credentials here):

```toml
[provider]
default = "auto"
allowed = ["copilot", "jarvix-gateway"]
order = ["copilot", "jarvix-gateway"]
strict = true

[review_pairs]
"jarvix-gateway/glm-5.3" = ["jarvix-gateway/gpt-6.1-sol"]
```

`review_pairs` is the operator's explicit assertion that listed reviewers are
stronger than that developer, not a benchmark claim made by the framework.
Alternatively enrich catalog descriptors through project-owned `model_metadata`
tables keyed by native model ID, setting `reviewCapability` to `low`, `medium`
or `high`. The reviewer must have a strictly higher known level and a different
model ID. Cost/name heuristics do not establish superiority. A missing pair
blocks selection rather than silently choosing the same model for both roles.
Shipped adapter reviewPairs provide explicit defaults for shipped models;
project review_pairs override them. Override both roles when selecting a
developer incompatible with the recommended reviewer.

```sh
agent-kit continue T1 --harness opencode --provider auto --propose --json
agent-kit continue --approve <proposal-id> --model developer=<model> --model reviewer=<model> --json
agent-kit dispatch run --plan <plan-id> --role developer --json
agent-kit dispatch run --plan <plan-id> --role reviewer --json
```

Approval authorizes the displayed eligible fallback set, not arbitrary model,
provider, permission or gate changes. Every approved Developer fallback is
compatible with every approved Reviewer fallback. Manifest, routing, loaded
agent definitions, project rules, policy and catalog changes invalidate the
contract. Source/evidence may advance inside the approved task boundary.
Old contracts without integrity binding require a new proposal; they are never
silently upgraded into broader authorization.

## Failover

`provider.order` is consumption priority, separate from authorization in
`allowed`. When configured it must list every allowed provider exactly once.
Selection starts with the first provider with an eligible model; capability
and cost select models within that provider. Without order, existing global
cost/capability selection stays unchanged. A configured orchestrator lock and
explicit role model overrides still take precedence. Named `--provider copilot`
never crosses to the gateway; use `auto` for ordered cross-provider fallback.

Change order permanently in the manifest, or for one new proposal only:

```sh
agent-kit continue T1 --provider auto --provider-order jarvix-gateway copilot --propose --json
```

This does not edit agents or the manifest. Review and approve the new proposal;
existing plans retain their original order. Approved model overrides try that
provider first, then the remaining ordered providers. Credit exhaustion or
authentication failures exclude that provider for all roles in the plan.
An explicit reported credit/billing failure is distinct from a model rate limit.
No balance API is queried and dollar budgets are not inferred from token usage.
If you already know that a provider has no credits, order the other first, or
record the known failure against an approved route:

```sh
agent-kit dispatch next-fallback --plan <plan-id> --role developer --failed-model <approved-copilot-model> --failure-kind credits_exhausted --json
```

Provider exclusions last for this plan, not every project or future activity.
Create a new approved plan after replenishment. Review-pair constraints may
remove incompatible fallback candidates; order never weakens those constraints.

The launcher starts fresh CLI children and advances only through approved
routes. Persisted circuits identify harness/provider/model. Authentication and
credit exhaustion exclude that provider's candidates across roles; model quota/rate
limits exclude the model. A named provider never crosses providers. `auto` only
uses the already authorized list. Capacity failures do not consume code-fix
budgets. Repeated dispatch does not reset circuits: after exhaustion, recover
capacity and create/approve a new proposal.

Native Task/subagent delegation does not expose the same per-call model
contract as `opencode run --model`. Do not rewrite agent Markdown, plugins or
routing during a running session to simulate hot reload. Config changes need
a restart/new session. In OpenCode V1, restart the CLI/TUI session after
managed adapter sync. In OpenCode V2, use the officially supported
reload/restart operation for the installed client; if that client exposes no
reload, start a new session. Filesystem replacement alone does not reload a
running agent. A native pending writer must be cancelled before a new writer
starts; where cancellation is unavailable, stop and request UI cancel.
The CLI launcher waits for its direct child to exit; it does not manage detached
processes spawned by tools. CLI dispatches are serialized by a POSIX consumer
lock across plans; unsupported locking platforms fail closed. Do not dispatch
overlapping write boundaries or bypass the lock with native pending writers.

Receipts distinguish requested from verified effective models. Missing effective
metadata is `unverified`, not PASS evidence of the selected model. Codex receives
the requested effort override; other harnesses retain installed settings and
report effort as unverified until an effective receipt is available. Offline
tests prove command construction, not authenticated model/effort precedence.

## Acceptance exceptions

Declare `**Verification**: qa-targeted` or `qa-adversarial` in tasks.md when
independent execution is required, alongside the exact scenario and project
command. Never substitute review for missing required environment validation.
Do not run ordinary QA plus adversarial QA plus unconditional re-review.
Material fixes rerun affected checks and reopen review only where invalidated.

`routing.py sync` preserves previously persisted requiredVerification/qaRequired.
For existing features, the project state owner must explicitly reconcile old
acceptance before removing requirements. A plain upgrade never drops pending QA.
Readiness still requires all applicable evidence and the existing state gates.

## Consumer migration

Inspect `agent-kit diff` and customized adapters before syncing. Move persistent
customizations to non-ledger project extensions (or declare managed_adapters =
false for an audited project-owned harness). Plain sync refuses modified managed
adapters; explicit `--replace-managed` backs them up. The orchestrator template
allows planning/state writes and explicit maintenance of `.opencode`, `.github`,
`routing.json`, gates documents and `.agent-managed`. Production remains denied.
These permissions do not authorize changing acceptance, permissions or loaded
configuration during failover; maintenance invalidates affected approvals.

`orchestrator_model = "auto"` selects an authorized model; an explicit native
model ID locks the primary control harness. Repeating the same harness list on
reinstall preserves that lock. Secondary OpenCode adapters use authorized catalog
models, never the free default outside the provider allowlist. To use a gateway
orchestrator as the primary, put `opencode` first and explicitly select
`--orchestrator-model jarvix-gateway/gpt-6.1-sol` with a policy allowing the gateway.
`init --provider copilot` restricts authorization to Copilot, not both providers.
Reinstall discovery runs in the consumer project; generated routing remains staged
until the preflight succeeds.

Correct provider labels and refresh the catalog as explicit maintenance, then
restart OpenCode and approve a new contract. Do not automatically rewrite a
consumer's manifest, credentials, customized agents or existing acceptance.
