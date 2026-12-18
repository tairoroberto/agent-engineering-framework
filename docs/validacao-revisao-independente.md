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
