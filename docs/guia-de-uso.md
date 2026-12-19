# Guia de uso do Agent Engineering Framework

Este guia parte de uma regra simples: execute os comandos na raiz do projeto
consumidor. O framework mantém política e adapters gerenciados. O projeto
continua dono do código, regras, `.specs`, evidências e `.ai-memory.toml`.

## 1. Conceitos rápidos

- **Harness** é o ambiente que executa os agentes: `opencode`, `codex`,
  `copilot` ou `claude`.
- **Provider** é o provedor usado na atividade. Um provider explícito é
  estrito. `auto` permite escolher entre os providers aprovados no catálogo.
- **Modelo** é escolhido por papel: Orchestrator, Developer, Reviewer e QA.
- **Profile** adiciona orientação tecnológica: `generic`, `flutter`, `laravel`
  ou `kotlin-multiplatform`.
- A ordem de `--harness` importa. O primeiro é o harness de controle e define o
  modelo persistente do Orchestrator.

## 2. Primeiro uso e acesso global ao `agent-kit`

Na primeira execução, use o caminho absoluto do binário:

```bash
cd /caminho/do/meu-projeto
/caminho/para/agent-engineering-framework/bin/agent-kit init \
  --profile generic \
  --harness opencode \
  --harness codex
```

Em terminal interativo, o `init` pode perguntar pela identidade do ai-memory e
depois mostra uma pergunta separada:

```text
ai-memory workspace [minha-organizacao]:
ai-memory project [meu-projeto]:
Adicionar agent-kit ao PATH em /Users/me/.zshrc? [y/N]:
```

Responda `y` ou `sim` para adicionar o diretório `bin` do framework ao PATH.
Enter ou `N` não altera o arquivo. Zsh usa `~/.zshrc`; Bash usa
`~/.bash_profile`. A entrada possui marcadores e não é duplicada em execuções
seguintes.

Carregue o profile alterado na sessão atual:

```bash
# Zsh
source ~/.zshrc

# Bash
source ~/.bash_profile
```

Confirme que o comando está acessível:

```bash
command -v agent-kit
agent-kit version
```

O ajuste do PATH só é oferecido por `init` e `init --force`. `sync`, `doctor`,
`diff` e `install` nunca alteram o profile do shell. Em execução sem terminal
interativo, a alteração é ignorada mesmo quando `--yes` é usado.

## 3. Projeto novo

### 3.1 Inicializar

Exemplo genérico com OpenCode como harness de controle:

```bash
cd /caminho/do/projeto
agent-kit init \
  --profile generic \
  --harness opencode \
  --harness codex
```

Exemplo Flutter com identidade explícita para o ai-memory:

```bash
agent-kit init \
  --profile flutter \
  --harness opencode \
  --harness codex \
  --memory-workspace flexidrive \
  --memory-project app-aluno
```

Exemplo instalando os quatro harnesses:

```bash
agent-kit init \
  --profile generic \
  --harness opencode \
  --harness codex \
  --harness copilot \
  --harness claude
```

O comando cria ou atualiza os assets gerenciados, adapters, catálogo de modelos
e `.ai-memory.toml`. Um `.ai-memory.toml` preexistente é sempre preservado.

### 3.2 Validar a instalação

```bash
agent-kit doctor
agent-kit diff
agent-kit catalog show
```

Resultado esperado:

```text
DOCTOR: PASS profile=generic framework=1.x.x
```

Se usar os prompts globais do Codex, registre também o framework no ambiente do
usuário:

```bash
agent-kit install
```

Depois reinicie a sessão do Codex para carregar os prompts globais.

### 3.3 Diagnosticar e reparar o ambiente local

Use este diagnóstico antes de atribuir um problema ao projeto. Ele verifica
Node.js, npm, npx, ai-memory, Caveman, TLC Spec-Driven e as integrações dos
harnesses encontradas no PATH:

```bash
agent-kit env --check
```

`--check` nunca instala, configura ou inicia serviços. A saída é `0` quando
todas as dependências obrigatórias estão prontas e `1` quando há pendência.
Para automação de inventário, use a mesma checagem em formato estruturado:

```bash
agent-kit env --check --json
```

`--json` também é somente leitura e não pode ser combinado com `--yes`.
Erros internos ou uso inválido de flags retornam `2`.

Quando houver uma ação conhecida e segura, rode o comando sem flag em um
terminal interativo. Ele mostra o plano antes de qualquer download, instalação
ou alteração de configuração:

```bash
agent-kit env
# revise PLANNED CHANGES
# responda y somente se quiser aplicar o plano
```

Para uma automação já revisada, use:

```bash
agent-kit env --yes
```

O comando só executa rotas oficiais fixas. Ele não instala Node.js, não usa
`curl | sh`, não avalia conteúdo baixado como shell e não aceita URLs
informadas pelo usuário. Reexecutar o mesmo plano é seguro: serviços são
recarregados sem duplicar o LaunchAgent, e instaladores de skills precisam
validar o resultado antes de serem reportados como concluídos.

No macOS, um ai-memory ausente pode ser instalado da release oficial para a
arquitetura `arm64`/`aarch64` ou `x86_64`, inicializado e registrado como
LaunchAgent. `ai-memory init` prepara os dados; o LaunchAgent é a etapa que
inicia o serviço. Em Linux e Windows, o comando diagnostica ai-memory, mas não
faz instalação automática.

As integrações de ai-memory seguem a capacidade de cada harness:

- Codex: MCP e hooks.
- OpenCode: MCP e plugin de ciclo de vida.
- Copilot: somente MCP em `.vscode/mcp.json`; hooks não são suportados.

Caveman é verificado pelo CLI oficial quando disponível e por diretórios
globais conhecidos. TLC Spec-Driven só é aceito como instalado quando a origem
oficial `tech-leads-club/agent-skills` também pode ser verificada; uma skill de
nome parecido ou copiada sem origem não é tratada como sucesso. Se Node.js,
npm ou npx estiver ausente, instale-os fora do `agent-kit` e execute
`agent-kit env --check` novamente.

### 3.4 Iniciar uma feature

No OpenCode:

```text
/feature cadastro de fazendas
```

No Codex:

```text
/prompts:feature cadastro de fazendas
```

Nos demais harnesses, invoque o prompt/comando `feature` instalado no projeto.
Cole junto o levantamento (PBI, contratos, regras, dúvidas). Não é preciso
pedir `tlc-spec-driven` nem indicar pasta: o fluxo é spec-first por padrão.

1. **Specify/Design/Tasks** (`tlc-spec-driven`): o Orchestrator lê o código,
   pergunta só o que é decisão sua e grava `spec.md`, `design.md` (quando
   necessário) e `tasks.md` em `.specs/features/<feature>/`.
2. **Aprovação**: ele para e mostra os artefatos. Responda ou ajuste.
3. **State**: `state.py new`, `routing.py validate` e `routing.py sync` criam as
   tasks `T1..Tn` no estado.
4. **Proposta de modelos**: `agent-kit feature <feature> --propose`; aprove e
   ele grava o plano com `state.py dispatch`.
5. **Execução**: cada task passa por Developer, gates, fechamento e Reviewer.

O `agent-kit` recusa a proposta com `TASKS_REQUIRED` ou `TASKS_NOT_SYNCED` se
as etapas 1-3 forem puladas. Só uma mudança declarada LOW/LOW pelo operador com
`--trivial` (sem pasta de feature) roda direto; o texto do pedido nunca concede essa exceção. Um bug fix usa spec curta
(defeito, comportamento esperado, cenário de regressão). Formato das tasks e
divisão de responsabilidades: [`core/spec-contract.md`](../core/spec-contract.md).

## 4. Projeto existente: diagnóstico e `sync`

Use esta sequência quando o framework já está instalado e o projeto precisa
receber uma atualização normal:

```bash
cd /caminho/do/projeto
agent-kit status
agent-kit diff
agent-kit doctor
agent-kit sync
agent-kit doctor
agent-kit diff
```

`diff` não modifica arquivos. `sync` atualiza somente assets registrados como
pertencentes ao framework. Código, `.specs`, regras do projeto, extensões não
gerenciadas e `.ai-memory.toml` permanecem intactos.

Se um adapter gerenciado foi editado manualmente, `sync` para com uma mensagem
de proteção. Revise o arquivo e, somente quando quiser restaurar a versão do
framework, execute:

```bash
agent-kit sync --replace-managed
```

O conteúdo substituído recebe backup em `.agent-managed/backups/`.

### `sync --update-manifest`: completar um manifesto antigo

O `sync` puro nunca edita `.agent-framework.toml`. Se o projeto foi criado antes
do Decision Plane, a opção abaixo preenche o que falta:

```bash
agent-kit sync --update-manifest
```

O comportamento é aditivo e por seção:

- Preenche apenas chaves e tabelas ausentes de `[decision]`, `[decision.jev]`,
  `[decision.policy]` e `[decision.context]`, usando o template do framework.
- Preserva byte a byte valores, comentários, ordem das chaves, seções não
  relacionadas e o estilo de quebra de linha do arquivo (LF ou CRLF).
- Nunca ativa o Jev: um `enabled` ausente é sempre gravado como `false`, um
  `enabled = true` existente é preservado, e nenhuma credencial é lida ou escrita.
- Recusa, antes de qualquer escrita gerenciada, seção `[decision*]` duplicada,
  chave duplicada, chave não canônica dentro de uma seção gerenciada, tipo de
  valor incompatível, valor no lugar de tabela e TOML malformado. Nesse caso o
  `sync` inteiro aborta sem tocar no manifesto nem nos assets gerenciados.
- Quando há mudança, grava um backup único e exato em
  `.agent-managed/backups/agent-framework.toml.before-update-manifest`, escreve de
  forma atômica, revalida o resultado e imprime `MANIFEST: updated` ou
  `MANIFEST: unchanged`, seguindo com o sync normal.
- Repetir o comando não muda mais nada.

A ativação continua sendo manual. Depois do preenchimento, edite o manifesto:

```toml
[decision]
enabled = true
providers = ["jev", "deterministic-safe"]
```

e exporte `TYPESAFE_API_KEY` no ambiente. Detalhes em
[docs/model-routing-and-installation.md](model-routing-and-installation.md).

## 5. Projeto existente: reinstalação com `init --force`

Use `--force` quando a instalação estiver incompleta, corrompida ou quando for
necessário trocar profile/harnesses.

### 5.1 Reinstalar usando o manifesto atual

```bash
agent-kit init --force
```

O comando mostra todos os paths afetados e pergunta:

```text
Reinstall framework-owned configuration? [y/N]:
```

Depois da reinstalação, caso o PATH ainda não esteja configurado, ele faz a
pergunta independente sobre `~/.zshrc` ou `~/.bash_profile`.

### 5.2 Trocar profile ou harnesses

```bash
agent-kit init --force \
  --profile flutter \
  --harness opencode \
  --harness claude
```

### 5.3 Reutilizar o catálogo validado

```bash
agent-kit init --force --reuse-model-lock
```

### 5.4 Automação sem TTY

```bash
agent-kit init --force --yes
```

`--yes` confirma a reinstalação do projeto, mas não autoriza alteração do shell
profile. O PATH só é alterado após resposta interativa específica.

Toda reinstalação cria um snapshot em
`.agent-managed/backups/reinstall-<id>/`. Se uma etapa falhar, o inventário
anterior é restaurado.

## 6. Ver tarefas em aberto

Liste tarefas cujo status ainda não é `passed`:

```bash
agent-kit tasks list
```

Exemplo de saída:

```text
OPEN_TASKS: 2
FEATURE TASK STATUS COMPLEXITY RISK TITLE
checkout T33* implementing MEDIUM MEDIUM Implementar pagamento
checkout T34 blocked HIGH HIGH Validar isolamento
```

O `*` identifica a tarefa atual da feature.

Filtre por feature:

```bash
agent-kit tasks list --feature checkout
```

Filtre por um ou mais status:

```bash
agent-kit tasks list --status blocked
agent-kit tasks list --status ready --status implementing
```

Inclua tarefas concluídas:

```bash
agent-kit tasks list --all
```

Consuma o resultado por script:

```bash
agent-kit tasks list --json
agent-kit tasks list --feature checkout --status blocked --json
```

A listagem lê o estado canônico em `.specs/features/*/state.json`, ou no
`state.path` project-owned configurado no manifesto. Estado inválido é
reportado em vez de ser ignorado silenciosamente.

## 7. Continuar uma tarefa

### 7.1 Fluxo recomendado dentro do OpenCode

```text
/continue T33 --provider=openai
```

O Orchestrator apresenta uma matriz para os papéis envolvidos:

```text
ROLE          RECOMMENDED             PROVIDER  EFFORT
orchestrator  modelo de controle      opencode  low
developer     modelo econômico apto   openai    low
reviewer      modelo de revisão       openai    medium
qa            modelo de QA            openai    low
```

Escolha uma ação:

```text
1=approve 2=change-models 3=show-justification 4=cancel
```

### 7.2 Deixar framework escolher provider e modelos

```bash
agent-kit continue T33 --harness opencode
```

Sem `--provider`, vale o `provider.default` do manifesto; sem default, a
lista `allowed` (com `strict = true`) é usada como `auto` restrito. O
framework usa classificação, piso de capacidade, catálogo, `provider.order` e
histórico de consumo para recomendar cada papel. Com `provider.order`, o
primeiro provider com modelo elegível é consumido primeiro:

```toml
[provider]
allowed = ["copilot", "jarvix-gateway"]
order = ["copilot", "jarvix-gateway"]
strict = true
```

`order` precisa listar todos os providers de `allowed` exatamente uma vez. Para
inverter a prioridade apenas numa nova proposta:

```bash
agent-kit continue T33 --provider auto --provider-order jarvix-gateway copilot --propose
```

Para aprovar automaticamente as recomendações:

```bash
agent-kit continue T33 --harness opencode --yes
```

### 7.3 Fixar somente o provider

```bash
agent-kit continue T33 \
  --harness opencode \
  --provider openai
```

Providers explícitos são estritos para todos os papéis, incluindo o
Orchestrator, que resolve dentro do provider solicitado. O modelo de controle
persistido na instalação continua valendo quando pertence ao escopo
solicitado. Nesse exemplo, Developer, Reviewer e QA não podem migrar
silenciosamente para outro provider.

Exemplos usuais por harness:

```bash
agent-kit continue T33 --harness codex --provider openai
agent-kit continue T33 --harness copilot --provider copilot
agent-kit continue T33 --harness claude --provider claude
```

### 7.4 Selecionar modelos manualmente

Primeiro gere a proposta sem aprová-la:

```bash
agent-kit continue T33 \
  --harness opencode \
  --provider openai \
  --propose
```

Copie o identificador exibido em `MODEL_PROPOSAL` e aprove com os overrides:

```bash
agent-kit continue \
  --approve <proposal-id> \
  --model developer=<model-id> \
  --model reviewer=<model-id> \
  --model qa=<model-id>
```

É permitido escolher um modelo acima do piso. Um modelo abaixo do piso aparece
desabilitado e é recusado. Os overrides valem somente para essa atividade.

O Reviewer precisa ser um modelo diferente e mais forte que o Developer. Declare
isso no manifesto com `review_pairs` (lista explícita por Developer) ou com
`model_metadata` (`reviewCapability` estritamente maior, ambos declarados):

```toml
[review_pairs]
"github-copilot/claude-haiku-5.5" = ["jarvix-gateway/gpt-6.1-sol"]

[model_metadata."jarvix-gateway/gpt-6.1-sol"]
reviewCapability = "high"

[model_metadata."github-copilot/claude-haiku-5.5"]
reviewCapability = "low"
```

Sem par válido, a proposta tenta o próximo Developer elegível que tenha par e,
se nenhum tiver, retorna `REVIEW_PAIR_REQUIRED`. Um override de Reviewer igual
ou mais fraco também é recusado, e os fallbacks aprovados mantêm a mesma regra.

Para integração com scripts:

```bash
agent-kit continue T33 \
  --harness opencode \
  --provider openai \
  --propose \
  --json
```

Em ambiente sem TTY, use `--propose`, `--approve` ou `--yes`. Caso contrário, o
comando retorna `INTERACTION_REQUIRED`.

### 7.5 Entender a recomendação antes de executar

```bash
agent-kit route explain T33 \
  --workflow continue \
  --harness opencode \
  --provider openai

agent-kit route simulate T33 \
  --workflow continue \
  --harness opencode \
  --provider openai \
  --json
```

### 7.6 Alterar o modelo persistente do Orchestrator

O modelo do Orchestrator não muda por atividade. Atualize-o de forma explícita:

```bash
agent-kit catalog refresh --orchestrator-model <model-id>
```

Ou durante uma reinstalação:

```bash
agent-kit init --force \
  --orchestrator-model <model-id>
```

Se o modelo não estiver disponível ou não alcançar o piso do control plane, o
comando retorna `ORCHESTRATOR_UNAVAILABLE` sem downgrade silencioso.

### 7.7 OpenCode com provider GitHub Copilot

Em ambientes corporativos onde somente o GitHub Copilot é autorizado:

```bash
opencode
```

Dentro do OpenCode, execute `/connect`, selecione GitHub Copilot e autentique.
A autenticação é do OpenCode; o framework nunca salva ou loga tokens. Confira
os modelos liberados em `/models` e configure o projeto:

```bash
agent-kit init \
  --profile flutter \
  --harness opencode \
  --provider copilot
```

Isso grava no `.agent-framework.toml`:

```toml
[provider]
default = "copilot"
allowed = ["copilot"]
strict = true
```

Diagnóstico e teste de routing:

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

Sem `--provider`, o framework usa o default do projeto (`copilot`), nunca
`auto` cross-provider. Falhas de quota ou indisponibilidade usam apenas
fallbacks Copilot aprovados, ou retornam `CIRCUIT_OPEN`; sem modelo elegível,
`ORCHESTRATOR_UNAVAILABLE` ou `COPILOT_PROVIDER_UNAVAILABLE` — nunca
downgrade silencioso para outro provider.

## 8. Catálogo, consumo e fallback

Atualize e consulte os modelos conhecidos:

```bash
agent-kit catalog refresh
agent-kit catalog show
```

Veja o consumo registrado:

```bash
agent-kit usage report
agent-kit usage report --json
```

Após amostras suficientes, custo conhecido ou tokens históricos reordenam os
candidatos elegíveis. O histórico nunca reduz pisos, gates ou independência de
Reviewer/QA.

Quando um modelo aprovado falhar por quota ou indisponibilidade, o Orchestrator
usa apenas a próxima opção que já estava no plano aprovado. Falta de crédito
(`credits_exhausted`) ou falha de autenticação exclui o provider inteiro para
todos os papéis daquele plano; quota e rate limit excluem só o modelo. Operação
manual para diagnóstico:

```bash
agent-kit dispatch next-fallback \
  --plan <plan-id> \
  --role developer \
  --failed-model <model-id> \
  --json

# provider sem crédito conhecido
agent-kit dispatch next-fallback \
  --plan <plan-id> \
  --role developer \
  --failed-model <model-id> \
  --failure-kind credits_exhausted \
  --json
```

Sem fallback aprovado, o resultado é `CIRCUIT_OPEN` e uma nova proposta deve ser
gerada.

## 9. Sequências completas

### Projeto novo com OpenCode e seleção interativa

```bash
cd /caminho/do/projeto
/caminho/para/framework/bin/agent-kit init \
  --profile generic \
  --harness opencode
# responda y quando quiser configurar o PATH
source ~/.zshrc
agent-kit doctor
```

Depois, no OpenCode:

```text
/feature minha feature
/continue T1 --provider=auto
```

### Projeto existente com atualização normal

```bash
cd /caminho/do/projeto
agent-kit diff
agent-kit sync
agent-kit doctor
agent-kit tasks list
```

### Projeto existente com instalação corrompida

```bash
cd /caminho/do/projeto
agent-kit init --force
# revise os paths e confirme a reinstalação
agent-kit doctor
agent-kit diff
```

### CI usando recomendações automáticas

```bash
agent-kit init --force --yes
agent-kit doctor
agent-kit continue T33 \
  --harness opencode \
  --provider openai \
  --yes \
  --json
```

O último comando cria um `DispatchPlan` aprovado. A execução efetiva continua no
harness. O CLI não finge que executou um agente quando apenas propôs ou aprovou
o plano.

## 10. Diagnóstico rápido

Comece pelo estado operacional e pelo próximo passo indicado:

```bash
agent-kit status
```

Use `agent-kit usage report --json` para consultar `tasks` por funcionalidade e
tarefa. Compare `tokenSamples` e `costSamples` com `runs` antes de usar os totais.
Os despachos automáticos do Codex separam entrada sem cache, saída e leituras
de cache. O OpenCode fornece esses contadores por etapa. Valores ausentes
continuam desconhecidos. O relatório agrega tentativas, inclusive falhas.
A conclusão de uma execução não comprova o aceite da entrega. Os totais
cobrem os recibos locais e as métricas registradas, sem estimar preços nem
incluir automaticamente sessões externas ao despacho.

O campo `acceptedDeliveries` mostra o último aceite registrado por tarefa
com recibos vinculados à versão testada. O relatório considera o estado
`passed`, o fechamento do Developer, os IDs dos gates e, quando exigido,
o parecer aprovado para a mesma impressão digital. Não certifica o conteúdo
atual do disco. As tentativas anteriores ao aceite incluem correções, QA
e falhas, sem somar novamente a projeção de métricas do Developer.
Uma tarefa em revisão, reaberta ou sem vínculos suficientes continua em
`tasks` e fica fora de `acceptedDeliveries`. O custo financeiro fica nulo
quando falta o preço de alguma tentativa.

### Qualidade por entrega

A janela começa na criação da feature e termina no último aceite registrado
por tarefa. Para medir aprovação na primeira revisão entre entregas aceitas,
divida a quantidade de `firstReviewPassed` verdadeiro pela quantidade de
valores booleanos. Aceites diretos e históricos sem rodadas têm valor nulo.
Tarefas bloqueadas ficam fora da taxa. Uma rodada começa em `review-start`,
mesmo que a execução seja interrompida. `fixRounds` conta rodadas de correção
registradas após a revisão. Some apenas valores conhecidos.

`verifiedChecks / requiredChecks` mede classes distintas de gates exigidas no
fechamento do Developer, acrescidas da revisão quando obrigatória. Só PASS
comprova uma classe. SKIP permanece no denominador. Sem lista de classes,
ambos os valores ficam nulos. Os números não comprovam automaticamente
critérios funcionais escritos em linguagem natural.

Para ligar um critério funcional ao teste, inclua identificadores como
`**Verification**: ac-1, ac-2` na tarefa antes do roteamento e declare
`criteria = ["ac-1", "ac-2"]` no gate de teste correspondente do manifesto.
Use `ac-` seguido de um a oito dígitos. O vínculo é opcional. Declare apenas
o que o teste realmente verifica. O relatório conta cada identificador uma
vez em `verifiedCriteria / requiredCriteria` quando há saída zero no teste
vinculado ao fechamento aceito. O fechamento preserva a lista exigida mesmo após novas sincronizações. Sem critérios explícitos no fechamento, ambos ficam nulos.

`reopenings` conta saídas de `passed` até o aceite mais recente. Uma tarefa
ainda aberta fica fora dos aceites. Para a taxa de reabertura, divida as
entregas com pelo menos uma reabertura pelas entregas com contador conhecido.

`testRegressions / passingBaselines` compara execuções consecutivas de testes
da tarefa com a mesma configuração e ambiente, versão de código diferente
e resultado anterior aprovado. Uma saída positiva após sucesso é um sinal
de regressão do teste. Pode haver instabilidade ou falha de infraestrutura.
Timeout, sinal, ferramenta ausente e alterações durante a execução ficam
fora das comparações. Sem comparação elegível, o numerador fica nulo.

### Trabalho observado e privacidade

Em `acceptedDeliveries`, cada contador automático tem um campo com sufixo
`Samples`. Compare-o com `runs` antes de comparar totais.

- `repeatedLookups` usa o observador OpenCode. Conta buscas ou leituras
  equivalentes entre as últimas cinco consultas consecutivas de descoberta.
- `compactions` conta eventos de compactação durante o turno confirmado
  do Codex. Os textos e identificadores da sessão ficam fora do relatório.
- `childCpuMs` mede a variação do tempo de CPU de processos filhos concluídos
  durante o despacho, inclusive o supervisor. Em um mesmo processo com filhos
  concorrentes, o valor pode incluir trabalho simultâneo.

Para eventos que dependem de confirmação humana, use o comando `set` do
estado com totais cumulativos por tarefa até o aceite. Por exemplo,
`state.py set exemplo metrics.tasks.T1.humanInterventions 1`. Aplique o mesmo
formato a `resumptions` e `conflicts`. Registre uma intervenção quando uma
pessoa precisar agir, uma retomada quando o trabalho interrompido continuar
e um conflito quando houver disputa efetiva por uma alteração. Cada comando
substitui o total anterior. Sem registro, o valor é nulo. Não inclua motivos,
prompts ou identificadores de sessão.

O relatório de uso só agrega contadores selecionados. Rótulos inválidos,
IDs de sessão reconhecidos e padrões de credenciais detectados são agrupados
em `unknown`. Use nomes públicos de modelos e tarefas. A filtragem por
padrões não identifica todo segredo possível.

### Tempo e cobertura por entrega

`elapsedMs` mede do primeiro início registrado até o aceite, incluindo
esperas. Fica nulo se faltar algum início. `processMs` soma o tempo dos
processos. `validationMs` soma uma vez cada gate vinculado com duração
conhecida. Testes internos sem gate próprio não são cronometrados à parte.
Esses intervalos podem se sobrepor.

`observedModelCalls` conta totais cumulativos positivos distintos no Codex
e mensagens do assistente na sessão verificada do OpenCode. É uma aproximação
das chamadas, sem garantia de equivalência às requisições faturadas.
Compare `modelCallSamples`, `processSamples` e `costSamples` com `runs`,
e `validationSamples` com `validationGates`. Somas parciais cobrem apenas
as amostras presentes. Um custo informado de zero é válido.

Para comparar entregas, use `processedTokens` apenas se `processedSamples`
for igual a `runs`. O [experimento LOW/LOW](telemetria-low-low.md) detalha
a contagem por CLI, o acesso local aos contadores e os limites da comparação.

Para consultar o mesmo estado em formato estruturado:

```bash
agent-kit status --json
```

Leia o próximo passo na saída; no JSON, consulte `nextAction`. Execute apenas
o diagnóstico adicional necessário para esse passo:

- `agent-kit doctor`: integridade da instalação gerenciada.
- `agent-kit env --check`: requisitos do ambiente, sem reparos.
- `agent-kit diff`: diferenças nos arquivos gerenciados, sem aplicá-las.
- `agent-kit tasks list`: tarefas e bloqueios registrados.
- `agent-kit catalog show`: catálogo de modelos disponível.
- `agent-kit usage report`: consumo registrado e lacunas de medição.

`agent-kit sync` altera a instalação gerenciada: é manutenção explícita,
planejada e aprovada após o diagnóstico. Não faz parte da consulta de status
nem substitui a resolução de um gate bloqueado.

## 11. Convergência: validar antes de revisar

O Developer continua sendo o único papel que altera código. Depois da alteração,
ele descobre os comandos do projeto e executa somente os gates necessários para
a tarefa: normalmente formatar os arquivos tocados, analisar/lintar e rodar os
testes focados. Reviewer não formata nem corrige código. QA só executa
verificação não mutante quando a tarefa, risco, aceitação ou regra do projeto o
exige.

Para uma tarefa formal com fronteira explícita, o Orchestrator registra os
fatos de gate e a closure. Exemplo Flutter conceitual:

```bash
FRAMEWORK_STATE=.agent-managed/agent-engineering-framework/state/state.py

python3 "$FRAMEWORK_STATE" gate-decision design-system T1 format \
  --command "dart format lib/text_field.dart" \
  --scope lib/text_field.dart

dart format lib/text_field.dart
python3 "$FRAMEWORK_STATE" gate design-system developer-format PASS \
  --task T1 --role developer --kind format \
  --scope lib/text_field.dart \
  --command "dart format lib/text_field.dart" \
  --evidence "formatted"

flutter analyze
python3 "$FRAMEWORK_STATE" gate design-system developer-analyze PASS \
  --task T1 --role developer --kind static-analysis \
  --scope lib/text_field.dart \
  --command "flutter analyze" --evidence "pass"

flutter test test/text_field_test.dart
python3 "$FRAMEWORK_STATE" gate design-system developer-tests PASS \
  --task T1 --role developer --kind focused-tests \
  --scope lib/text_field.dart \
  --command "flutter test test/text_field_test.dart" --evidence "pass"

python3 "$FRAMEWORK_STATE" developer-close design-system T1 \
  --require format,static-analysis,focused-tests \
  --scope lib/text_field.dart
```

O `gate-decision` retorna `REUSE_PASS` quando o mesmo gate já passou para a
mesma fonte e escopo. Depois de um FAIL idêntico, ele retorna bloqueio de falta
de progresso em vez de testar novamente sem mudança relevante. Altere a fonte,
rode os gates afetados e gere uma nova closure.

Depois, a revisão recebe uma única rodada e devolve um lote de findings:

```bash
python3 "$FRAMEWORK_STATE" review-start design-system T1
python3 "$FRAMEWORK_STATE" review-result design-system T1 CHANGES_REQUESTED \
  --findings '[
    {"severity":"MAJOR","file":"lib/text_field.dart:42","issue":"caso obrigatório sem validação"},
    {"severity":"MINOR","file":"lib/text_field.dart:17","issue":"mensagem pode ser mais clara"}
  ]'
```

`BLOCKER` e `MAJOR` retornam uma única correção ao Developer. `MINOR` fica
registrado, mas não abre outro ciclo automaticamente. Após o limite de rodadas
ou de falta de progresso, a tarefa fica `blocked` e a feature entra em
`human_escalation`; o operador decide o próximo passo. Falhas externas, como
quota, ferramenta indisponível ou `EXTERNAL_DIRTY_WORKTREE`, são registradas
separadamente e não consomem o budget de convergência.

## 12. Execução limpa e recuperação de capacidade

O launcher inicia cada papel em uma sessão nova. Ele não usa `resume`,
`continue` ou `fork`. A cápsula é refeita antes de cada tentativa com o estado,
o escopo e o diff atuais. Quando Review ou QA devolvem achados, a próxima rodada
do Developer recebe somente esse lote, os gates e as alterações parciais atuais.

Depois de aprovar o plano, é possível conferir a execução sem chamar um
provedor:

```bash
agent-kit dispatch run --plan <plan-id> --role developer --dry-run --json
```

Remova `--dry-run` para iniciar o harness previsto no plano. Quota, rate limit,
modelo indisponível e janela de contexto insuficiente encerram aquela tentativa.
O launcher tenta a próxima rota já aprovada. Provider nomeado continua estrito;
somente `--provider auto` pode usar uma rota de outro provider ou harness.

Quando a última rota falhar, o launcher grava uma espera recuperável em
`.agent-managed/runtime/capacity-waits/`. Se o provedor informou uma espera,
ela aparece como `retryAfterSeconds`. A tarefa mantém seu estado e seus gates
e o orçamento de convergência do código não é consumido. Os circuitos do plano
continuam excluindo as rotas que falharam: repetir `dispatch run` não as
reabre. Depois que a capacidade voltar, gere e aprove uma nova proposta.

Propostas e planos carregam `contractHash`. Editar o arquivo manualmente, ou
alterar manifesto, agentes, regras, política ou catálogo, invalida o contrato
(`PROPOSAL_INTEGRITY`, `PLAN_INTEGRITY` ou `PLAN_STALE`); gere uma nova proposta.

## Migração de consumidores em 19/12/2026

1. Comece por uma cópia descartável autorizada. Registre a versão instalada,
   o estado Git e as personalizações. Confira a configuração e as pendências
   antes de sincronizar. Preserve backups de sincronizações interrompidas.
2. Siga o fluxo de atualização do projeto existente. Confira o diff dos
   adaptadores e do manifesto. Mantenha decisões e revisões já exigidas.
   LOW/LOW só fecha diretamente com teste medido. Para trabalho de maior
   risco ou complexidade, valide também a identidade do revisor.
3. Declare critérios de teste conforme [qualidade por entrega](#qualidade-por-entrega).
   O histórico sem contadores continua incompleto. Confira amostras, cache
   e preço antes de comparar com os [ensaios sintéticos](consumo-pareado.md).
4. No OpenCode, siga [a configuração por versão](execution-automation.md#p27-native-opencode-checks).
   O plugin V2 exige adesão explícita. Jev permanece opcional e em observação.
5. Execute uma tarefa pequena e uma revisada, interrompa e retome uma etapa
   e confira recibos, decisões e pendências. Se houver conflito, preserve os
   arquivos locais e siga a [recuperação](execution-reliability.md#concurrent-sync-edits).
   Os [limites do isolamento](execution-reliability-validation.md#p28--isolamento-local)
   continuam aplicáveis. Em 19/12/2026, em um consumidor Laravel real, a tarefa de
   baixo risco foi conferir a configuração Codex original após instalar e
   atualizar os adaptadores. A comparação byte a byte passou após a correção
   757f04a. O ensaio de recuperação preservou a edição local em backup.
   A execução de agentes externos não fez parte desse ensaio.
