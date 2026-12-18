# Consumo por entrega LOW/LOW

Medição de 18/12/2026 em quatro consumidores temporários. Cada entrega
produziu uma expressão Python que limita um inteiro ao intervalo fechado
de 0 a 100. As quatro expressões passaram pelos 301 casos de −100 a 200.
A verificação local interpretou somente constantes, a variável n e chamadas
a min e max. Nenhum código gerado foi executado diretamente.

| CLI | Antes, 5bf0da1 | Depois, bd72e25 | Redução observada |
|---|---:|---:|---:|
| Codex 0.172.0 | 39.434 | 19.716 | 50,00% |
| OpenCode 2.1.2 | 32.865 | 16.600 | 49,49% |

## O que foi medido

A unidade é o total de tokens processados por entrega aceita no experimento,
incluindo leituras de cache. Não representa o preço pago. Para cada versão,
foi instalado o perfil genérico em um novo repositório por CLI. O roteamento
LOW/LOW determinou os papéis. Um script local coordenou as chamadas, sem
cobrar uma chamada adicional de orquestração. A versão anterior teve uma
segunda sessão para revisar a expressão. Ambas as revisões retornaram PASS.
A versão nova teve apenas a implementação. O teste externo foi idêntico.

A chamada direta usou Codex com sandbox de leitura, configuração pessoal
ignorada e esforço baixo, e OpenCode standalone em modo plan. Cada CLI
manteve o mesmo modelo nas duas versões e na revisão de controle
(gpt-6.3-astra e deepseek-v4.1-flash-free, respectivamente). Isso isola o
efeito de uma sessão adicional. Não valida a seleção de pares de modelos
mais fortes nem o fluxo integral de aprovação e despacho.

| CLI e etapa | Entrada sem cache | Saída | Raciocínio adicional | Cache lido | Total |
|---|---:|---:|---:|---:|---:|
| Codex antes, implementação | 7.545 | 14 | 0 | 12.160 | 19.719 |
| Codex antes, revisão | 7.550 | 5 | 0 | 12.160 | 19.715 |
| Codex depois, implementação | 7.542 | 14 | 0 | 12.160 | 19.716 |
| OpenCode antes, implementação | 14.914 | 23 | 158 | 1.536 | 16.631 |
| OpenCode antes, revisão | 14.631 | 4 | 191 | 1.408 | 16.234 |
| OpenCode depois, implementação | 14.480 | 24 | 176 | 1.920 | 16.600 |

As gravações em cache foram zero. Uma rodada piloto do OpenCode ficou
fora da comparação porque a CLI associou as sessões ao diretório pai.
Os totais excluem a preparação do experimento e a conversa de desenvolvimento.

## Conferência dos recibos

Os eventos reais foram reprocessados pelo coletor atualizado, com um plano
de teste para gravar recibos temporários sem atestar identidade de modelo.
O comando `agent-kit usage report --json` coincidiu com os totais nativos
das seis sessões agrupadas nas quatro entregas. O Codex inclui raciocínio na
saída. O OpenCode informa esse contador separadamente.

Nos três fluxos OpenCode válidos faltou o evento final de contagem. Quando
disponível, a integração lê somente contadores da tabela local session_v2 em
modo de leitura. A consulta exige uma sessão única, o diretório do consumidor
e o início da execução dentro do intervalo da sessão finalizada. Se o banco
ou o esquema não estiver disponível, só etapas completas fornecem totais.
O recibo não armazena o identificador da sessão nem seu conteúdo.

Compare `tasks[...].processedSamples` com `runs` antes de usar
`processedTokens`. Se a cobertura for parcial, a soma representa somente
as amostras completas. O histórico sem contadores não é preenchido por estimativa.

Uma execução por condição permite validar a contagem e quantificar este caso.
Para estimar economia típica, alterne a ordem das versões em várias tarefas,
mantendo critérios de aceite, modelo e ambiente. Inclua tentativas falhas e
retrabalho no total de cada entrega. Não extrapole este resultado para tarefas
que continuam exigindo revisão independente.
