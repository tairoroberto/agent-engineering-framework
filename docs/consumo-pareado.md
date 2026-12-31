# Comparação por entrega em 19/12/2026

O ganho se concentrou nas tarefas pequenas, que passaram de duas sessões para
uma. As tarefas médias e grandes mantiveram revisão independente. Com duas
observações por condição, a variação entre pares não estima o ganho típico
de projetos reais.

## Tokens processados por entrega

Cada célula de versão mostra a mediana e, entre parênteses, a amplitude
(máximo menos mínimo). A variação compara medianas. O custo por aceite
divide todos os tokens da condição pelo número de aceites, inclusive o
consumo de falhas. Sem preço verificado, o custo financeiro é desconhecido.

| CLI | Porte | Antes | Depois | Variação | Falhas antes/depois | Tokens por aceite antes/depois |
|---|---|---:|---:|---:|---:|---:|
| codex | LOW | 37.113,5 (13) | 17.775,5 (19) | -52,11% | 0 / 0 | 37.113,5 / 17.775,5 |
| codex | MEDIUM | 37.245,5 (45) | 37.270 (4) | +0,07% | 0 / 0 | 37.245,5 / 37.270 |
| codex | HIGH | 37.590 (4) | 37.613,5 (13) | +0,06% | 0 / 0 | 37.590 / 37.613,5 |
| opencode | LOW | 31.351,5 (45) | 15.859 (2) | -49,42% | 0 / 0 | 31.351,5 / 15.859 |
| opencode | MEDIUM | 27.012,5 (109) | 26.882,5 (71) | -0,48% | 0 / 0 | 27.012,5 / 26.882,5 |
| opencode | HIGH | 31.206,5 (7.775) | 32.792,5 (343) | +5,08% | 0 / 0 | 31.206,5 / 32.792,5 |

Foram 44 sessões, 24 aceites em 24 entregas e 739.425 tokens. [Amostra completa](consumo-pareado.csv).

## Desenho do ensaio

Cada medição foi feita em um consumidor Git temporário com instalação
genérica de `5bf0da1` ou `d26315f`. O roteamento da respectiva versão
determinou as sessões. No caso 1 a versão antiga veio primeiro em LOW e
HIGH, e a nova em MEDIUM. No caso 2 a ordem foi invertida. O modelo de cada
papel permaneceu fixo nos pares da mesma CLI.

- Codex em leitura, esforço baixo, gpt-5.6-luna e revisor gpt-5.6-terra.
- OpenCode standalone em plan, opencode/deepseek-v4.1-flash-free e revisor
  opencode/big-pickle. A disponibilidade gratuita no catálogo não estabelece
  um preço monetário por entrega.

Os pedidos sintéticos exigiram um array JSON de expressões Python para dois
inteiros, sem ferramentas. Cada caso usou k igual a 10 ou 15 e b igual a 4k.
LOW exigiu limitar x a [−k,b]. MEDIUM acrescentou limitar a soma a [0,b] e
calcular a diferença absoluta multiplicada por k com teto b. HIGH acrescentou
três regras condicionais com precedência, igualdade, limite e sinais.
Esses portes variam o número de regras em um exercício curto. HIGH aqui
não representa o tamanho de uma migração ou implementação de produção.

O verificador interpretou apenas operações aritméticas, comparações, condições
e min, max e abs, sem executar código gerado. Comparou cada regra com uma
implementação de referência em 625 pares de entradas, incluindo fronteiras.
O aceite exigiu sucesso de todas as regras e PASS em sessão independente
quando a política exigia revisão. Não houve ferramentas nem edição de arquivos
pelos modelos. O ensaio isola a política de sessões, sem medir despacho
integral, integração, duração ou custo de orquestração.

O CSV registra entrada sem cache, saída, raciocínio adicional e cache de
leitura e escrita. A soma desses cinco campos resulta em total. O campo
developer já está incluído. No Codex a saída inclui raciocínio e a fonte foi
turn.completed. No OpenCode a fonte foi a sessão nativa concluída, conferida
por diretório, identificador e modelo. A ausência de step_finish no fluxo
foi resolvida consultando a mesma sessão, sem repetir o trabalho.

Em HIGH com OpenCode, o caso 1 aumentou de 27.319 para 32.964 tokens e o
caso 2 caiu de 35.094 para 32.621. A amplitude histórica de 7.775 excede a
diferença de medianas de 1.586 tokens. A causa permanece indeterminada.

Para repetir, use x e y no produto cartesiano de {-101, -16, -15, -14,
-11, -10, -9, -2, -1, 0, 1, 2, 9, 10, 11, 14, 15, 16, 39, 40, 41, 59, 60,
61, 101}. As regras extras de HIGH são as seguintes.

1. Retorne zero se x for negativo. Caso contrário, retorne 2x se y > k,
   ou x + y nos demais casos.
2. Retorne b se x = y, ou max(0, max(x,y) − k).
3. Se ambos forem positivos, retorne min(b, xy). Senão, retorne −|x + y|.

## Orçamentos de observação

Para exercícios equivalentes aos dois casos de cada porte, use o maior total
aceito em `d26315f` arredondado para cima ao milhar como referência inicial.
Ultrapassar o valor indica que vale investigar a sessão. Essa referência não
interrompe testes ou revisão e não altera o roteamento de outros projetos.

| CLI | Porte | Média por chamada de papel | Média por aceite | Referência por entrega |
|---|---|---:|---:|---:|
| Codex | LOW | 17.775,5 | 17.775,5 | 18.000 |
| Codex | MEDIUM | 18.635 | 37.270 | 38.000 |
| Codex | HIGH | 18.806,75 | 37.613,5 | 38.000 |
| OpenCode | LOW | 15.859 | 15.859 | 16.000 |
| OpenCode | MEDIUM | 13.441,25 | 26.882,5 | 27.000 |
| OpenCode | HIGH | 16.396,25 | 32.792,5 | 33.000 |

O denominador por chamada é a quantidade de sessões de implementação e
revisão. A medida por aceite inclui todas essas sessões. Na comparação de
pares elegíveis, minimizar tokens por sessão ou por aceite favoreceu o par
OpenCode em cada porte. Não houve falhas para distinguir taxas de retrabalho.
Para LOW no OpenCode, comparar versões por sessão favoreceria a antiga
(15.675,75 contra 15.859), embora ela tenha consumido 31.351,5 por aceite.
Uma sessão barata pode, portanto, inverter a decisão. Os dados não separam
efeito do modelo e da CLI e não justificam trocar o provedor padrão.

## Jev em observação

Em 19/12/2026, as três primeiras consultas caíram em `deterministic-safe`.
O Jev 1.14.0 retornava HTTP 200 com o campo `choice` e números arredondados.
O adaptador foi corrigido naquele experimento para aceitar o formato e preservar as verificações. O Decision Plane foi posteriormente retirado; esta seção permanece como registro histórico.

Após a correção, o Jev analisou o caso 1 dos três portes em modo shadow.
A rota antes e depois da consulta permaneceu idêntica. Cada linha representa
uma consulta adicional antes da execução, fora das 44 sessões do comparativo.

| Porte | Entrada | Saída | Total | Latência | Recomendação |
|---|---:|---:|---:|---:|---|
| LOW | 912 | 181 | 1.093 | 229 ms | BALANCED, escalonar |
| MEDIUM | 946 | 181 | 1.127 | 212 ms | BALANCED, escalonar |
| HIGH | 1.036 | 181 | 1.217 | 242 ms | REASONING, escalonar |

Não há evidência de economia ao automatizar essas sugestões. O total de
3.437 cobre só as três consultas válidas. As consultas de diagnóstico e as
primeiras tentativas rejeitadas não têm medição completa de uso no relatório.
