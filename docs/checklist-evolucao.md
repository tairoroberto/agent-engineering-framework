# Checklist de evolução do Agent Engineering Framework

Atualizado em 19/12/2026. A referência inicial é a [main em 65542f8](https://github.com/tairoroberto/agent-engineering-framework/commit/65542f8), com 496 testes aprovados em Python 3.14.

**31 de 31 itens concluídos.** Validação local da versão 1.9.0 na main, sem nova tag de distribuição.

Em cada entrega, atualizar este arquivo no mesmo PR ou commit da mudança. Marcar apenas o resultado demonstrado. Registrar data, teste ou experimento, resultado e link para a evidência. Se houver regressão, reabrir o item. Usar um link para o teste ou relatório quando o hash do próprio commit ainda não existir. Distinguir validação local, simulação e execução real. O checklist não autoriza operações em projetos consumidores.

## Entregas comprovadas nesta rodada

- [x] E1 — Remover a instalação do próprio framework e preservar seis especificações. [ac435de](https://github.com/tairoroberto/agent-engineering-framework/commit/ac435de)
- [x] E2 — Corrigir a média de tokens com amostras ausentes e separar consumo por tarefa e tentativa. [009908a](https://github.com/tairoroberto/agent-engineering-framework/commit/009908a)
- [x] E3 — Reproduzir e corrigir os três defeitos da T13 em consumidores temporários. [32 testes de sincronização](../tests/test_managed_sync.py) · [1d7ef73](https://github.com/tairoroberto/agent-engineering-framework/commit/1d7ef73)
- [x] E4 — Capturar uso nativo e tentativas com falha, validando modelos no consumidor. [ac0610b](https://github.com/tairoroberto/agent-engineering-framework/commit/ac0610b)
- [x] E5 — Distribuir Ponytail e distinguir implementação, revisão e pendências no status. [5bf0da1](https://github.com/tairoroberto/agent-engineering-framework/commit/5bf0da1)
- [x] E6 — Aplicar um Developer e testes obrigatórios a LOW/LOW. Manter revisão independente nas demais combinações e preservar exigências explícitas. [Testes de checkpoint](../tests/test_checkpoint_pipeline.py) · [bd72e25](https://github.com/tairoroberto/agent-engineering-framework/commit/bd72e25)
- [x] E7 — Comparar uma tarefa sintética em quatro consumidores e reconciliar seis sessões nativas. [Experimento e limitações](telemetria-low-low.md) · [65542f8](https://github.com/tairoroberto/agent-engineering-framework/commit/65542f8)

## P0 — Confirmar a entrega de ponta a ponta

- [x] P0.1 — Despachos reais LOW/LOW concluídos nas duas CLIs em 18/12/2026. [Resultados e cobertura parcial do Codex](telemetria-low-low.md)
- [x] P0.2 — Em 18/12/2026, Codex e OpenCode concluíram tarefas médias com modelos distintos. [Pareceres, bloqueios e consumo](validacao-revisao-independente.md).
- [x] P0.3 — Em 18/12/2026, o Reviewer rejeitou a mutação apesar do checkpoint aprovado. [Dois MAJOR, regressão e novo aceite](validacao-revisao-independente.md).
- [x] P0.4 — Em 18/12/2026, alinhadas as instruções dos quatro adaptadores e o [fluxo sem checkpoint](execution-reliability.md#checkpoints). [Teste de geração e bloqueio sem teste](../tests/test_agent_kit.py). Suíte completa com 496 testes aprovados.
- [x] P0.5 — Revalidar a T13 com revisão independente da versão atual. Testar alterações concorrentes durante a publicação, interrupção e recuperação com falha dupla. Documentar o limite entre verificar e gravar.
  - Em 18/12/2026, os [32 testes de sincronização](../tests/test_managed_sync.py) passaram, incluindo interrupção e falha dupla. Antes da correção, o rollback revertia permissões alteradas por outro processo e escrevia através de um hard link. Ambas as regressões foram reproduzidas e corrigidas. [Limite de concorrência](execution-reliability.md#concurrent-sync-edits). [Revisão independente aprovada](execution-reliability-validation.md#p05--revisão-independente-da-t13) em `d01df90`.
- [x] P0.6 — Em 18/12/2026, reconciliados T1–T6, T12 e T13. [Dependências e limites dos aceites históricos](execution-reliability-validation.md#p06--reconciliação-de-18122026).

## P1 — Medir qualidade, economia e assertividade

- [x] P1.1 — Em 18/12/2026, [aceites por versão e tentativas](../tests/test_delivery_usage.py) conferidos em seis consumidores temporários. Cinco aceites vinculados e uma revisão bloqueada sem aceite. A mutação somou duas implementações e duas revisões, sem duplicar os recibos.
- [x] P1.2 — Em 18/12/2026, dois consumidores LOW/LOW reais, uma tentativa e cinco chamadas observáveis cada. Codex registrou 141.620 tokens, 23.696 ms até o aceite e 85 ms de validação. OpenCode registrou 89.869 tokens, 30.670 ms e 79 ms. Totais conferidos nas fontes nativas. Preços desconhecidos em ambos. [Definições e cobertura](guia-de-uso.md#tempo-e-cobertura-por-entrega) e [testes](../tests/test_delivery_usage.py).
- [x] P1.3 — Medir aprovação na primeira revisão, correções, reaberturas, regressões e critérios comprovados. [Janela e denominadores](guia-de-uso.md#qualidade-por-entrega) definidos. Em 18/12/2026, oito consumidores temporários, dois aceites na primeira rodada entre três aceites revisados, uma correção provocada por defeito injetado, quatro aceites diretos e uma revisão bloqueada. Dez verificações comprovadas em dez exigidas nos sete aceites. [Testes](../tests/test_delivery_usage.py). Contadores de reabertura, regressão entre versões e critérios explícitos verificados em testes locais e [gate isolado](../tests/test_reliability.py). Revisão independente aprovada após preservar os critérios originais no fechamento.
- [x] P1.4 — Em 18/12/2026, [CPU, compactações e consultas repetidas](guia-de-uso.md#trabalho-observado-e-privacidade) com cobertura por entrega. Intervenções, retomadas e conflitos têm registro manual testado. Oito consumidores reavaliados, uma repetição em quatro tentativas OpenCode aceitas. [Teste de privacidade](../tests/test_delivery_usage.py) reproduziu e bloqueou credenciais simuladas, prompts e IDs de sessão nos agrupamentos. Revisão independente aprovada.
- [x] P1.5 — Em 19/12/2026, [comparação pareada](consumo-pareado.md) com 24 entregas aceitas, 44 sessões e 739.425 tokens. Redução de 52,11% e 49,42% em LOW. Sem economia consistente em MEDIUM ou HIGH.
- [x] P1.6 — Em 18/12/2026, [quatro defeitos isolados](validacao-revisao-independente.md#detecção-de-regressões-no-framework) detectados em quatro casos e nas quatro reintroduções. As restaurações passaram nas duas versões testadas.
- [x] P1.7 — Em 19/12/2026, [referências por porte e comparação por aceite](consumo-pareado.md#orçamentos-de-observação) para modelos Codex e OpenCode, inclusive gratuito. Jev 1.14 validado em shadow nos três portes após correção de compatibilidade revisada. Limites apenas observacionais.

## P2 — Simplificar a execução e validar recuperação

- [x] P2.1 — Em 19/12/2026, seis cápsulas de Developer, Reviewer e QA em dois consumidores. Codex passou de 4.063 para 3.721 bytes e OpenCode de 4.117 para 3.724. Campos preenchidos idênticos, cabeçalho único e listas opcionais vazias omitidas. [Teste de preservação](../tests/test_opencode_compat.py), 113 testes aprovados. Bytes não equivalem a tokens faturados.
- [x] P2.2 — Em 18/12/2026, [teste de integração em consumidor temporário](../tests/test_reliability.py) com execução local isolada. Developer, Reviewer e QA receberam o mesmo recibo de PASS nas três cápsulas. Três consultas idênticas preservaram um único gate. Código, timeout configurado, ambiente e escopo alterados produziram novos recibos. Sem chamadas de modelo neste teste.
- [x] P2.3 — Em 19/12/2026, [dois consumidores reais com falha induzida](execution-automation.md#p23-real-autocorrection). Um passou após uma correção, outro parou sem progresso. O limite de três correções e o bloqueio da quarta foram testados separadamente. 18 testes aprovados.
- [x] P2.4 — Em 19/12/2026, [interrupção, evento de compactação e retomada Codex → OpenCode](execution-automation.md#p24-interruption-and-handoff) com revisão preservada. Processo encerrado e estado idêntico após reinício. Evento explícito, não hook nativo. Revisão independente e 39 testes aprovados. A revisão integrada também corrigiu uma pendência indevida no primeiro checkpoint de uma tarefa já aprovada. [Regressão de troca para T2](../tests/test_execution_automation.py) e 512 testes aprovados.
- [x] P2.5 — Em 19/12/2026, [indisponibilidade simulada](../tests/test_execution_policy.py) com subprocesso HTTP 429. Só o revisor alternativo aprovado foi executado na retomada. PASS sem identidade bloqueado, identidade simulada válida liberou o parecer sem criar aceite. 74 testes aprovados.
- [x] P2.6 — Em 19/12/2026, [dois desenvolvedores em worktrees reais](execution-automation.md#p26-live-parallel-worktrees), 402 verificações após integração, conflito detectado e edições locais preservadas. Recuperação de reservas interrompidas e trava herdada pelo processo Git. Revisão independente e 510 testes aprovados.
- [x] P2.7 — Em 19/12/2026, [OpenCode 1.19.6 e 2.1.2](execution-automation.md#p27-native-opencode-checks) gravaram checkpoints nativos e executaram um formatador uma vez por escrita. Plugin V2 opcional revisado, com teste de falha e contexto intacto.
- [x] P2.8 — Em 19/12/2026, [isolamento local](execution-reliability-validation.md#p28--isolamento-local) verificado com serviço acessível, banco descartável, credenciais simuladas e proteção contra escrita. 20 testes passaram. Acesso online e dispositivo estão fora do escopo local.

## P3 — Adoção e fechamento

- [x] P3.1 — Em 19/12/2026, consumidor Laravel autorizado em worktree isolada. Instalação Codex e OpenCode, atualização via sync, status local e doctor PASS. Tarefa de baixo risco concluída na [conferência da configuração original](guia-de-uso.md#migração-de-consumidores-em-19122026). A primeira instalação substituiu a configuração Codex. Restauração byte a byte a partir da cópia e [regressão corrigida](../tests/test_managed_sync.py). Sync recusou divergência provocada no roteamento e --replace-managed recuperou apenas esse arquivo com backup. Segundo sync sem alterações. Sem execução externa de modelos.
- [x] P3.2 — Em 19/12/2026, [migração](guia-de-uso.md#migração-de-consumidores-em-19122026), [histórico](../CHANGELOG.md) e limites consolidados com links para os ensaios. Adoção real permanece na P3.1.
- [x] P3.3 — 19/12/2026, versão 1.9.0, [correção publicada](https://github.com/tairoroberto/agent-engineering-framework/commit/757f04a) e exemplos locais anonimizados. validate_framework PASS e 513 testes em 125,046 s com Python 3.14. Revisão independente local do conjunto e do delta após 9686be4, sem regressão identificada. Ressalva sobre evidências da P3.1 incorporada no guia. Sem publicação de pacote ou tag.

## Referências

[Plano original](Prompt-revisado-Agent-Engineering-Framework.md) · [Confiabilidade](execution-reliability.md) · [Automação e limites das simulações](execution-automation.md) · [Resultados históricos](execution-reliability-validation.md)

## Nova rodada — Engineer 1.10.0

Os 31 itens acima pertencem à rodada 1.9.0. Evidência em [testes do Engineer](../tests/test_engineer.py) e [protocolo](engineer.md).

- [x] P5.1–P5.6 — Um escritor planeja, implementa e corrige. TLC, consulta pontual de memória, Ponytail e comunicação curta no mesmo fluxo. Despacho anterior preservado.
- [x] P6.1–P6.7 — Matriz proporcional, QA antecipado por risco, revisão consolidada com revalidação, captura RED/GREEN e invalidação de evidência por versão.
- [x] P7.1–P7.3 — Orçamentos iniciais, limite por revisão reprovada e retomada pelo estado resumido.
- [x] P7.4 — Importar deltas de sessões OpenCode V2 e Codex exec por recibo.
- [x] P7.5–P7.6 — Retomada e geração de adaptadores para OpenCode, Codex e Copilot. Execução nativa dos três ambientes ainda não comparada.
- [x] P8.1 — Congelar a bateria comum da DEV-199 antes do novo desenvolvimento. SHA256 do manifesto f63d64b70e23fa1931f18d15192087d2a2debfc16cf7b7ef1237135cfd7d1d69.
- [x] P8.2–P8.5 — Experimento isolado até PR draft em 21/12/2026. Três sessões, 404.602 tokens sem cache por mensagem contra 2.606.960 antes. Supervisão parcial separada de 85.113. Foram 5.922 testes aprovados e 39 ignorados. Bateria externa original 105 de 112, variante assinada 112 de 112. Modelos e contexto diferentes limitam inferência causal.
- [ ] Consumidores — Dois projetos sincronizados com doctor e segunda sincronização sem alterações. Terceiro aguarda escolha do harness principal por conflito local.
- [x] P7.4a — OpenCode 2.5.1 mantém time_busy histórico. Reproduzido em sessão real, corrigido e coberto por teste com atividade anterior, simultânea e posterior a time_idle. Separar o total por sessão da soma de mensagens na comparação.

## Engineer 2 — 21/12/2026

- [x] P9–P12 — Matriz TLC proporcional, suíte independente congelada, impacto por símbolo e arquitetura, evidência de falha associada ao caso, gates ligados à revisão. [Testes](../tests/test_engineer_v2.py).
- [x] P13–P16 — Três agentes no perfil compacto OpenCode, retomada por próxima ação, importação de recibos nativos e candidatos de aprendizado locais. [Protocolo](engineer.md).
- [x] P17a — Comparação isolada contra três entregas anteriores. Primeira tentativa 90 de 112. Após reparos 105 de 112 na bateria original e 112 de 112 com respostas assinadas. Até o bloqueio foram 335.188 tokens sem cache em três sessões e 53.893 de supervisão.
- [x] P17b — PR de comparação aberto após reparo isolado do teste instável. QA e revisão aprovaram a mesma versão. Foram 5.890 testes aprovados e 39 ignorados. Até o PR, 441.016 tokens sem cache por mensagem (+9,0% sobre a versão anterior), 11.003.518 em cache e 107.902 separados no Codex, incluindo supervisão e reparos. A meta de 95% na primeira tentativa continua aberta.
- [x] P12a — Reconhecer diagnóstico Pest separado da linha do caso somente em falha individual inequívoca, com teste negativo para resultados ambíguos.

## Engineer 3

- [x] P0.1 — QA antes da revisão, evidência complementar separada de correção e comprovante automático.
- [x] P0.2 — Casos exatos, parametrizações, execução vinculada da suíte independente e documentos de evidência isolados.
- [x] P0.3 — Consumo por chamada, cache, etapa e releituras entre retomadas.
- [x] P1 — Decisões de domínio, impacto semântico, memória verificada, cenários independentes e mutação dirigida.
- [x] P2 — Retomada compacta, revisão incremental, skills sob demanda e verificações determinísticas.
- [x] P3.1 — Relatórios de consumo, falhas, tempo, intervenções e comparação por porte.
- [x] P3.2 — [Experimento sintético pareado por porte](engineer3-pares.md) em tarefa inédita, com e sem resumo de memória e Serena.
- [x] P3.3 — Ensaio isolado de login no OpenCode Desktop até o PR e comparação final.

### Medições da P3

- [x] Comparar busca textual com referências do Serena e recuperação de contexto no ai-memory em três consultas novas. Na revisão 19456b0, suite_hash, verify_cases e dispatch_tokens retornaram os mesmos três arquivos por símbolo nos dois métodos de busca. A busca textual produziu 2.435 caracteres, o Serena 7.785 com contexto adicional e a memória 9.564 no total de três consultas, limitadas a três registros cada. Medição de tamanho das respostas, sem inferência de custo por entrega. Começar com busca simples e expandir quando houver dúvidas.
- [x] Congelar os 112 IDs independentes antes da implementação. Base com 61 aprovações. Primeira tentativa com 93 aprovações em ambas as variantes (83,0%). Os sete testes do autor passaram com 101 asserções. As 19 falhas da variante assinada foram corrigidas.
- [x] Revalidar correções. A revisão independente detectou mais dois casos após a bateria externa passar. Ambos foram corrigidos e revalidados. Resultado final de 112/112 com respostas assinadas e 105/112 com as simulações originais. A suíte local passou com 5.837 testes e 39 ignorados.
- [x] Medir até o PR em rascunho. Foram 529.133 tokens sem cache nas 88 mensagens do OpenCode (+20,0% sobre a versão 2) e 7.553.580 em cache (−31,4%). Supervisão separada de 153.012, incluindo a pausa, retomada e outros trabalhos da comparação. A chamada inicial do autor após a pausa teve 125.627 tokens de entrada sem cache.

Metas ainda não atingidas — 95% de acerto inicial e 280 mil tokens sem cache no OpenCode. Investigar retomada do autor após perda de cache e revisão completa causada por arquivos locais fora do índice. Manter as verificações independentes.

## Engineer 3.1 — gestão de contexto

- [x] C1 — Retomada do Engineer com passagem explícita de autoria e consumo acumulado.
- [x] C2 — Contexto por papel, QA focado e revisão incremental com proteção de mudanças no índice.
- [x] C3 — Validar em consumidor temporário, repetir login em branch e PR separados e medir até o PR.
- [x] C3a — Transferir a autoria após interrupção, validar os 112 casos assinados e repetir QA. Na primeira tentativa foram 88/112. A revisão incremental identificou três arquivos alterados. Foram 483.712 tokens sem cache por mensagem até a segunda revisão, sem incluir a supervisão.
- [x] C3c — Recuperar os arquivos e reproduzir a bateria assinada original em outro worktree persistente. Resultado de 112/112 com 750 asserções antes da correção.
- [x] C3d — Checkpoints locais, recuperação testada após perda do worktree, preservação do consumo e revalidação obrigatória. Seis cenários dedicados e 547 testes aprovados no framework.
- [x] C3b — Duas falhas injetadas após a emissão da sessão reproduziram persistência parcial na criação e no vínculo. Ambas passaram após a correção. QA e revisão aprovaram a mesma versão. Suítes locais com 5.859 aprovações e 39 casos ignorados. Bateria assinada com 112/112 e original com 105/112.
- [x] C3e — Restaurar o checkpoint real em outro worktree e confirmar patch idêntico, consumo preservado e revalidação obrigatória.
- [ ] C3f — Investigar a divergência de medição. As 178 mensagens somaram 634.129 tokens sem cache, 19,8% acima da versão 3. Os acumuladores de sessão somaram 670.116, excedendo o limite de 650.000. A última revisão explica 27.392 dos 35.987 tokens de diferença. Manter a parada registrada.

## Engineer 3.1 — ensaio contínuo de 27/12/2026

- [x] C3g — Repetir da mesma base em um novo worktree persistente com checkpoints. A base passou em 61/112 casos assinados. Primeira implementação com 89/112 em ambas as variantes, contra 88/112 na execução interrompida e 93/112 na versão 3. Os testes do autor passaram em 6/22 na primeira tentativa. As 16 falhas tinham origem no mesmo auxiliar de teste.
- [x] C3h — Corrigir falhas de arquitetura e autenticação encontradas pelos testes locais. Após Rector e Pint, 2.805 testes unitários e 3.068 de funcionalidades passaram, com 39 ignorados. Os 40 testes focados estão incluídos nesse total. A bateria assinada detectou 20 falhas restantes.
- [x] C3i — Registrar o ponto anterior à divulgação de diagnósticos da bateria externa. Foram 299.302 tokens sem cache por mensagem, 301.413 na soma das sessões e 7.442.235 em cache. Medição parcial, sem revisão final ou PR. O orçamento deste ensaio é de 800 mil com referência em 650 mil.
- [x] C3j — Resolver as divergências externas, revalidar e obter QA e revisão independentes antes do PR.
- [x] C3k — Com autorização, comunicar somente diagnósticos resumidos após congelar a medição cega. O reparo atingiu 112/112 assinados e 105/112 na variante histórica. Após ajuste de uma simulação, 5.886 testes locais passaram e 39 foram ignorados. QA confirmou os 53 focados com 417 asserções. Até o primeiro parecer foram 418.166 tokens por mensagem e 450.846 por sessão acumulada, sem PR.
- [x] C3l — Provar que uma exceção na serialização final do perfil não deixa alterações persistidas. A revisão identificou esse risco após as consultas de imagem e preferências já estarem protegidas. Repetir controles, QA e revisão na versão corrigida.
- [x] C3m — Fechar a rodada com o PR em rascunho. Duas regressões reproduziram a persistência indevida por erro de codificação. A resposta agora é renderizada uma única vez dentro da transação. O QA repetiu 56 testes e 466 asserções. O revisor aprovou os cinco arquivos alterados na retomada. Foram 5.889 aprovações locais, 39 testes ignorados e 112/112 casos externos assinados.
- [x] C3n — Comparar o custo até o PR. Foram 458.536 tokens sem cache em 103 mensagens, 491.216 na soma das sessões e 13.229.042 em cache. A retomada após a primeira revisão adicionou 40.370 tokens por mensagem. Houve pausa para preservar cota. O resultado não isola o efeito de uma execução contínua. Comparado à versão 3, o custo sem cache caiu 13,3% e o acerto inicial caiu de 93 para 89 em 112. As metas de 95% e 280 mil tokens seguem abertas.
