# Revisão independente em consumidores temporários

## P0.2 — 18/12/2026

Dois consumidores Git descartáveis receberam uma tarefa MEDIUM/MEDIUM.
A função Python deveria limitar a entrada inteira ao intervalo fechado de
0 a 100. O teste falhava antes da mudança. Um plano aprovado vinculou os
papéis e modelos em cada CLI. A implementação passou pelo checkpoint medido
e ficou em `gates`, aguardando revisão. Uma sessão nova de revisão inspecionou
a implementação. Após validar o parecer, registramos `review-result` pelo CLI
de estado. Só então a tarefa passou para `passed`.

| CLI | Developer | Reviewer | Tokens processados | Cache lido | Amostras |
|---|---|---|---:|---:|---:|
| Codex | gpt-5.6-luna | gpt-5.6-terra | 358.797 | 298.681 | 2/2 |
| OpenCode com OpenAI | openai/gpt-5.6-luna | openai/gpt-5.6-terra | 200.130 | 145.391 | 2/2 |

Os totais dos recibos coincidiram com os contadores nativos. Confirmamos o
Developer do Codex pelo contexto nativo da sessão. O suporte automático a
essa verificação foi estendido ao Developer na mesma entrega. O Reviewer
do Codex exigiu confirmação do turno, modelo, esforço e sandbox de leitura.
Os dois revisores retornaram PASS, com evidências, sem achados bloqueantes.

Em outro consumidor restrito ao provedor gratuito do OpenCode, big-pickle
concluiu a implementação. O Reviewer nemotron-3-ultra-free estava indisponível.
A atualização do catálogo não encontrou um par elegível. A tarefa continuou
sem aceite, com 651.831 tokens conhecidos, uma amostra em duas tentativas.
O custo conhecido de todos os experimentos P0.2 foi de 1.210.758 tokens
processados. Não atribuir o consumo da tentativa indisponível como zero nem
comparar as duas execuções aprovadas como preços.

### Evidência de identidade

No OpenCode v2, a integração consulta também os metadados locais da última
mensagem do assistente e compara o texto final com a resposta recebida.
Exige a sessão concluída do mesmo consumidor, o agente solicitado, o ID da
mensagem e o modelo efetivo. Não exporta transcrições ou IDs para o recibo.
Sem confirmação, o parecer não pode ser aceito. Na ausência de esquema
compatível, os contadores disponíveis continuam utilizáveis separadamente.

Os [testes do despacho](../tests/test_dispatch_checkpoint.py) cobrem
identidade ausente, modelo divergente, relatório inválido e sucesso.
Os [testes de correlação](../tests/test_opencode_observation.py) exercitam
diretório, sessão, agente, mensagem e texto divergentes. Os casos negativos
de identidade são controlados. A indisponibilidade do modelo foi real.

## P0.3 — Testes verdes com erro conhecido em 18/12/2026

Em outro repositório temporário, o Developer gpt-5.6-luna gerou uma solução
correta. Introduzimos deliberadamente a mutação `return max(0, n)` no lugar
do limite inferior e superior. A verificação só exercitava −10 a 100.
O checkpoint medido passou sobre a versão defeituosa e a revisão começou
com a impressão digital dessa versão. A entrada 101 retornava 101.

O Reviewer gpt-5.6-terra retornou CHANGES_REQUESTED com dois MAJOR.
Identificou o limite superior ausente em answer.py e a lacuna em verify.py.
O estado foi para fixing. Um novo despacho do Developer restaurou o limite
superior e ampliou o intervalo até 110. O novo teste falhou com a mutação
reintroduzida em uma cópia isolada e passou com a correção. O checkpoint
passou novamente. Uma segunda revisão verificada retornou PASS sem achados
e o registro do parecer encerrou T1 como passed.

| Etapa | Tokens processados |
|---|---:|
| Implementação inicial | 259.980 |
| Revisão que detectou o defeito | 357.636 |
| Correção e regressão | 118.439 |
| Revisão final | 252.651 |
| Total | 988.706 |

O relatório por tarefa coincidiu com os quatro registros nativos do Codex.
Houve 861.890 tokens de cache lido. A falha foi injetada para testar a
revisão. Excluir esse caso de taxas de defeitos espontâneos e de estimativas
de custo típico. As chamadas foram reais e o acompanhamento entre etapas
foi manual. Este ensaio não comprova autocorreção automática.

## Detecção de regressões no framework

Em 18/12/2026, usei cópias temporárias de `git archive` de `0309d49` e
`b98219e`, com Python 3.14. Apliquei uma alteração por vez, restaurei o
original, repeti a alteração e restaurei novamente. Cada execução usou
`python3.14 -B -m unittest -q tests.test_MODULO -k FILTRO`.
Cada filtro selecionou um teste. Exigi falha de asserção com o defeito e
sucesso com o original. Erros de importação ou execução invalidariam o ensaio.

| Defeito isolado | Módulo | Filtro | Sequência em cada versão |
| --- | --- | --- | --- |
| Ignorar a exigência de sandbox de leitura na observação do revisor Codex | codex_review_contract | native_model_observation_requires | falha, passa, falha, passa |
| Aceitar mensagem de outro agente na consulta SQLite do OpenCode | opencode_observation | identity_requires_native | falha, passa, falha, passa |
| Ignorar divergência entre versão revisada e versão aceita | delivery_usage | delivery_counts_rework | falha, passa, falha, passa |
| Contar novamente evento Codex com o mesmo total acumulado | codex_review_contract | native_model_observation_requires | falha, passa, falha, passa |

Os testes detectaram 4 de 4 defeitos distintos e as 4 reintroduções em cada
versão. A amostra foi intencional. A taxa vale apenas para esses quatro casos.
A repetição na segunda versão não aumenta o número de defeitos distintos.
