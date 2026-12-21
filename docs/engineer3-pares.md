# Engineer 3 — análise de contexto por porte

Em 21/12/2026, seis execuções sintéticas produziram tabelas de decisão para
uma regra nova de contabilização de tentativas. O contexto adicional não
reduziu o consumo nesta amostra. A entrada do Engineer cresceu 47 tokens em
cada porte. Com um par por porte, a diferença não estima o efeito médio.

| Porte | Linhas | Sem contexto extra | Com contexto extra | Com contexto até o aceite |
|---|---:|---:|---:|---:|
| Pequeno | 7 | 1.001 | 1.134 | 1.134 |
| Médio | 14 | 2.265 | 2.359 | 2.359 |
| Grande | 28 | 4.081 | 4.092 | 4.422 |
| Total | 49 | 7.347 | 7.585 | 7.915 |

[Dados por sessão e etapa](engineer3-pares.csv). Somamos entrada sem cache,
saída e raciocínio. A rechecagem consumiu ainda 1.209 tokens de cache.
Ficaram fora as consultas do supervisor e a preparação do experimento.

## Protocolo

- OpenCode Desktop em CLI standalone, modo plan sem ferramentas, diretórios
  separados, uma sessão por papel em cada condição. Sol produziu a tabela.
  Terra verificou as respostas média e grande. Luna calculou a grande
  independentemente. Um verificador local comparou as linhas com a regra.
- No primeiro e terceiro porte começamos sem contexto. No segundo invertemos
  a ordem. A outra condição recebeu um resumo verificado da decisão do
  ai-memory de separar falhas externas e das referências de convergence_record
  no Serena. Medimos o efeito de incluir esse resumo no prompt. A consulta
  foi feita fora do OpenCode. Os dois recursos não foram isolados entre si.
- Casos em ordem de código, sucesso, diretório sujo, infraestrutura,
  ferramenta, provedor e base. No pequeno, descontar uma tentativa só por
  falha de código nova. No médio, também testar resultados repetidos, sem
  desconto. Esperar em condições externas, reutilizar sucesso idêntico,
  interromper falha de código idêntica e executar novamente nos demais casos.
  No grande, variar o saldo inicial entre 2 e 0, bloquear nova falha de código
  sem saldo e informar o restante. Cada linha começa com seu próprio saldo.
- Sol acertou todas as tabelas. No caso grande com contexto, Luna indicou
  saldo 1 em vez de 2 para falha repetida. Após receber a localização da
  divergência, recalculou as 28 linhas corretamente na mesma sessão.
  Terra avaliou a resposta de Sol. O erro do QA foi identificado pelo
  verificador local.

Os portes representam quantidade de condições. Este ensaio mede respostas
estruturadas, sem edição de repositório, integração ou PR. Para entregas
reais, consultar contexto adicional quando uma decisão ou referência estiver
faltando e confirmar os resultados no código.
