# Execution Reliability Validation

## Continuation 2026-12-10

Local commit policy changed with explicit user approval: implementation approval
permits one local atomic commit per passed/reviewed task in an isolated branch.
Push, PR, merge and deploy remain separate authorizations. Canonical policy is
`core/commits.md`, linked by orchestration/protocol/feature/continue contracts.

Policy-only commit: `80b3808`, branch
`agent/execution-reliability/T7-7a2709d5`, separate registered worktree under the
Git common directory. Only `core/commits.md` and `core/orchestration.md` are in
that commit. Main was not merged or committed. Planning status stays local
because `.specs/` is intentionally ignored; no force-add or ignore change.
Other documentation links and checkpoint runtime changes remain uncommitted in
the original mixed checkout to avoid absorbing historical work.

New `state.py task-checkpoint <feature> <task> <configured-name>` connects
configured gates to Developer Closure and recovery checkpoints. It preflights
all gate definitions, requires identical task boundaries/distinct gate kinds,
stops on non-PASS, clears obsolete closure on failure/no-progress, and leaves
independent review pending on success. It never sets `passed` by itself.

Measured PASS reuse now checks source, configuration, worktree, commit and task
evidence cutoff. Gate receipts bind the pre-execution manifest; mutation during
execution produces EXTERNAL, not PASS. Measured Developer Closure retains that
binding and review refuses stale source/configuration. Diagnostic independent
review found these gaps and confirmed the fixes with no remaining findings in
the targeted change. Formal model-dispatch acceptance remains outstanding.

Final continuation suite: `python3 -m unittest discover -s tests -q`,
**399 tests passed in 126.194s**. Eleven new checkpoint tests cover happy path,
preflight-before-launch, failure, stale closure cleanup, exact PASS reuse,
configuration invalidation, risk cutoff, source mutation and config mutation
during execution/review. TLC artifact validation and diff whitespace check pass.

The original plan remains partial: native real-model takeover/resume, parallel
dispatch/integration, hook wiring, bounded automatic model fixes and Headroom
still need implementation/acceptance. Nothing was pushed, deployed or synced into
consumer managed installations. The following sections preserve the prior
iteration's baseline and findings, not the latest cumulative test count.

## Verdict

PASS for the tested opt-in primitives. PARTIAL for the full evolution plan.
No release-readiness, authenticated model-takeover or integrated parallel-agent
acceptance is claimed. No code was committed, pushed, merged or deployed.

## Baseline

2026-12-10, HEAD `a4274f1`, branch `main`, existing dirty work preserved.
`python3 -m unittest discover -s tests -q`: 362 tests, PASS, 76.376s.
OpenCode 1.18.18. Python/RTK available. Headroom/ai-memory CLIs absent from PATH;
ai-memory MCP available. Token/cost/CPU/RAM baseline unknown.

## Before And After

| Capability | Before | Delivered evidence | Remaining gap |
| --- | --- | --- | --- |
| TLC artifacts | routing-only validation | installed TLC invoked by spec-validate and spec-backed proposals | legacy routing-only consumers are intentionally not forced into migration |
| Measured gates | caller-supplied receipts | offline macOS sandbox runner writes execution metadata into existing ledger | online/device/project-specific adapters and automatic correction |
| Environment safety | executable preflight only | unknown environment blocked; no ambient app env; network and checkout writes denied | safe disposable external-service provisioning |
| Checkpoints | atomic state, handoff, fallback circuits | validated source/artifact/canonical-state fingerprints in state.json | automatic pre-compaction and restart orchestration |
| Worktrees | routing conflicts and global dispatch lock | common-directory lifecycle/resource leases, capacity two, interrupted reservations retained | parallel agent launcher, integration/conflict workflow, abandonment timeout policy |
| Context | truncation at 12 and decisions dropped on reduction | supplied acceptance/decisions/dependencies/scope retained | actual session-growth budgeting, Headroom/native compaction |
| Hooks | no quality hook runner | explicit deterministic offline gate entry point with reentrancy guard | hook wiring and formatter/import/security adapters |
| Metrics | token absence could resemble zero | explicit tokensUnknown alongside existing costUnknown | task-duration/cost baseline comparison and unavailable host metrics |

## Tests

Final full suite: `python3 -m unittest discover -s tests -q`.
Result: **388 tests, PASS, 113.167 seconds**. The increase of 26 tests is coverage,
not an efficiency claim. A previous full-suite attempt exceeded 120 seconds;
the final attempt completed with a 240-second timeout. Expected negative-test
diagnostics include unsupported TOML and provider mismatch messages.

| Acceptance | Evidence |
| --- | --- |
| REL-01 TLC | tests/test_reliability.py: test_rel01_installed_tlc_rejects_missing_tests_and_section, test_rel01_missing_validator_is_blocked |
| REL-02 environment | GateExecutionTests: unknown environment, remote database, ambient credentials, OS network denial, out-of-scope writes, timeout/nonzero |
| REL-02 source proof | test_rel02_edit_during_recording_cannot_reuse_pass_for_untested_source; atomic pre-source receipt/ledger |
| REL-03 recovery | checkpoint stale source preserves uncommitted changes; changed canonical blocker returns STATE_CHANGED; malformed checkpoint rejected |
| REL-03 context | test_rel03_context_reduction_keeps_acceptance_and_decisions with 20 acceptance items |
| REL-04 worktrees | tests/test_reliability_worktrees.py: distinct trees, capacity, common-directory resources, path conflicts, dirty preservation, release/recreate, interrupted reservation |
| REL-05 hooks | test_rel06_hook_reentrancy_blocks; no model call in gate executor |

Both feature artifacts pass installed TLC validators. FL-07 tasks: zero errors,
zero warnings. FL-07 spec: zero errors; unresolved-question warning remains
intentional. The bridge reports structural success without claiming those
business questions are resolved.

## Independent Review

A read-only reviewer identified seven concrete safety issues in the first
implementation: excessive checkout write permission, post-run fingerprints,
unvalidated checkpoints, stale canonical state, release identity, lifecycle crash
windows and recreation after release. These were corrected. A second review
reproduced one remaining PASS-reuse race; the recorder now writes pre-execution
fingerprint plus metadata atomically to the receipt and ledger in one save.
Final targeted independent verification passed both race and measured-PASS tests.
This review did not use an approved per-activity model dispatch contract and is
not presented as formal model-policy acceptance.

## Real Execution Boundary

Git integration tests use actual temporary repositories/worktrees. Gate tests
execute actual OS-sandboxed Python children. Native `opencode --version` and
`opencode run --help` succeeded. These are **not** authenticated inference or
takeover tests. A read-only review proposal was generated but never approved or
dispatched; runtime proposal/audit artifacts may therefore appear in the worktree.
No approved model contract or provider configuration was changed.

The framework's managed installation and the Flutter installation were not
resynced. Canonical-source changes require reviewed `agent-kit sync` maintenance
before use from generated managed paths. FL-07 validation used the absolute
canonical `state/state.py` path from the Flutter repository; no app tests ran.

## Remaining Work

The full source plan is not done. Its five capability groups still have partial
automation and the real OpenCode acceptance conditions remain unmet. Formal
state stays open. Do not equate 388 passing local tests with that Definition of
Done. The immediate follow-up is an approved real-model activity in an isolated
consumer, then integration of these primitives into dispatch/compaction/hooks.

Audit, spec, tasks and continuation state also exist locally under
`.specs/features/execution-reliability/`. This repository ignores `.specs/`;
this tracked-location report preserves the delivery facts outside that directory.

## P0.6 — Reconciliação de 18/12/2026

A referência de código desta conferência é 14dcdd5. O plano histórico
execution-reliability e o estado da worktree de consolidação de 11/12/2026
foram consultados em leitura. São uma fotografia anterior às mudanças da
main. As seis especificações preservadas em docs/specs pertencem a outros
planos. O repositório fonte continua sem instalação local ou estado recriado.

O encadeamento registrado foi T1 → T2 → T3 → T4 → T5 → T6 e, em paralelo,
T12 → T13. Os IDs abaixo só identificam tarefas desse plano. Conferimos a
ancestralidade dos commits citados na main. Uma implementação ou um teste
recente não substitui o aceite histórico.

| Tarefa e dependência | Evidência atual | Limite de aceite |
|---|---|---|
| T1, sem dependência | Limite TLC em [spec_contract.py](../state/spec_contract.py), sem diferença desde 2de44e6. [Testes REL-01](../tests/test_reliability.py). | Aparecia como ready. Faltam comprovação do autor e revisão específica. O T1 de 16404d7 trata de propostas de modelos e não fecha este item. |
| T2, após T1 | [Gates protegidos e ambiente REL-02](../tests/test_reliability.py). | Bloqueada no plano antigo. Não avançar seu estado sem aceite de T1. |
| T3, após T2 | [Recuperação e contexto REL-03](../tests/test_reliability.py). | Bloqueada. Retomada nativa ainda precisa de validação em P2.4. |
| T4, após T3 | [Worktrees e reservas REL-04](../tests/test_reliability_worktrees.py). | Bloqueada. Fluxo paralelo real e conflito continuam em P2.6. |
| T5, após T4 | Proteção de reentrada em [test_reliability.py](../tests/test_reliability.py). O commit dba262c implementou status operacional. | Bloqueada. O T5 no título desse commit não comprova os hooks do plano. Validar em P2.7. |
| T6, após T5 | [Checkpoints](../tests/test_checkpoint_pipeline.py) e despacho em 986b894. [Execuções reais P0.1](telemetria-low-low.md). | Bloqueada no histórico. Evidência funcional atual não altera as dependências anteriores. |
| T12, sem dependência | bfecf7b e [política de arquivos locais](../tests/test_managed_runtime_policy.py). | Passed na fotografia de 11/12. Desde ac435de o próprio repositório também ignora instalações locais. |
| T13, após T12 | 35afc10, 1d7ef73 e 14dcdd5. [Testes de segurança da sincronização](../tests/test_managed_sync.py). | T12 atendida. T13 aprovada na [revisão independente da P0.5](#p05--revisão-independente-da-t13). |

Para retomar formalmente a cadeia antiga, recuperar evidências originais
verificáveis ou validar novamente cada fronteira em consumidor isolado.
Não atribuir modelos por inferência nem transferir o aceite do experimento
clamp/T1 para execution-reliability/T1. Prosseguir pelo
[checklist atual](checklist-evolucao.md) sem reabrir tarefas por coincidência de IDs.

## P0.5 — Revisão independente da T13

Em 18/12/2026, o Codex externo (gpt-5.6-terra) em sessão efêmera somente
leitura aprovou a cópia isolada de `d01df90`. Apenas `bin/agent-kit`,
`tests/test_managed_sync.py` e `docs/execution-reliability.md` foram fornecidos.
A comparação byte a byte confirmou a versão. A revisão estática verificou
publicação atômica, preservação de permissões, rejeição de hard links na
recuperação, interrupção e retenção dos backups após falha dupla.
O revisor não identificou bloqueios. Permanece a [janela entre verificação e
gravação](execution-reliability.md#concurrent-sync-edits) para editores que
ignoram a trava.

Separadamente, os 32 testes de sincronização passaram em Python 3.14 em
consumidores temporários. A revisão registrou 48.278 tokens de entrada sem
cache, 271.575 de entrada em cache e 4.134 de saída, total de 323.987.

## P2.8 — Isolamento local

Em 19/12/2026, os [testes de isolamento](../tests/test_reliability.py)
rodaram em macOS com Python 3.14. Um serviço de loopback aceitou uma conexão
de controle. Dentro do gate, o mesmo endereço gerou PermissionError. Uma
porta fechada já não basta para aprovar esse teste. Um banco SQLite sintético
fora do projeto permitiu consultar a linha de controle. A tentativa de apagar
a linha falhou e a conferência externa encontrou o dado original. Nenhum
ambiente de staging real foi acessado.

O processo não herdou as variáveis DATABASE_URL, AWS_SECRET_ACCESS_KEY ou
OPENAI_API_KEY simuladas. Também foram testadas a recusa de configuração
remota e a proteção contra gravações dentro e fora do escopo. A permissão
de leitura continua disponível. O isolamento não garante sigilo de arquivos
que o usuário local consegue ler. Use um checkout sem segredos. Validações
online, bancos remotos e dispositivos físicos precisam de adaptadores e
ambientes próprios. Estes resultados cobrem apenas gates locais isolados.
