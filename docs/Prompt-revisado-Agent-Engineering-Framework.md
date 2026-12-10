# Agent Engineering Framework — Engineering Execution & Reliability

## 1. Missão

Evoluir nosso Agent Engineering Framework para aumentar a produtividade, autonomia, confiabilidade e eficiência na execução de tarefas de engenharia de software com múltiplos agentes de IA.

Repositório:

` /Users/u020858/Desktop/workspace/agent-engineering-framework`


Atue como responsável técnico pela entrega, utilizando OpenAI para orquestração, decisões arquiteturais e revisão, e OpenCode como executor principal de código.

Não se limite a produzir recomendações ou documentação. Audite, planeje, implemente, teste, revise e valide o funcionamento real das melhorias.

## 2. Restrições arquiteturais

- Preservar a arquitetura existente.
- Não reescrever o framework.
- Não adicionar dependências sem necessidade comprovada.
- Preservar TLC Spec-Driven, ai-memory, Caveman, RTK, Headroom e OpenCode.
- Preservar as melhorias relacionadas a ASD-STE100, exploration budget, stop conditions, Mermaid e adaptive output.
- Reutilizar funcionalidades nativas das ferramentas existentes.
- Priorizar código determinístico sobre chamadas de IA.
- Manter compatibilidade com os projetos que já utilizam o framework.
- Não utilizar modelos Pro.
- Preservar a política existente de seleção, troca e fallback de modelos.
- Utilizar Qwen3.5:4b-mlx apenas como fallback, conforme a política estabelecida.
- Não incluir HTML, Manim ou geração de vídeos neste escopo.
- Nunca inserir identificações ou labels de GPT ou IA em comunicações externas.

## 3. Fase 0 — Auditoria obrigatória

Antes de implementar qualquer alteração:

1. Inspecionar o repositório, branches, commits recentes e working tree.
2. Identificar alterações locais que ainda não foram integradas.
3. Consultar as especificações TLC e a memória persistente.
4. Identificar a arquitetura atual e os pontos de extensão.
5. Executar a suíte de testes existente em ambiente seguro.
6. Verificar o funcionamento e as versões das ferramentas instaladas.
7. Recuperar o estado da implementação de troca de modelos e retomada de sessões.

O último registro histórico informa 330 testes aprovados em 09/12/2026, com troca de modelos validada em simulação, mas ainda pendente de comprovação no OpenCode real.

Não assumir que esse é o estado atual. Confirmar diretamente no repositório.

Avaliar cada capacidade solicitada e classificá-la como:

- IMPLEMENTED
- PARTIALLY_IMPLEMENTED
- NOT_IMPLEMENTED
- IMPLEMENTED_BUT_NOT_VALIDATED

Para cada classificação, apresentar evidências concretas: arquivo, classe, função, commit ou teste.

Não duplicar componentes existentes.

Utilizar TLC Spec-Driven para criar a especificação, os critérios de aceitação e o plano de implementação conforme as convenções atuais do framework.

Após a auditoria, prosseguir com a implementação sem interromper o trabalho apenas para apresentar um plano.

## 4. Capacidade A — Git Worktree Management

Implementar ou evoluir o gerenciamento automático de worktrees para permitir execução paralela segura.

Requisitos:

- Criar uma worktree isolada por tarefa de implementação.
- Associar cada worktree a um identificador de tarefa, branch, agente, sessão e commit base.
- Suportar múltiplos agentes no mesmo repositório.
- Permitir execução paralela somente quando as tarefas forem independentes.
- Detectar dependências e possíveis conflitos entre tarefas.
- Preservar alterações locais existentes do usuário.
- Implementar locks e operações idempotentes.
- Detectar worktrees abandonadas.
- Permitir recuperação após reinício.
- Nunca remover automaticamente worktrees com alterações não preservadas.
- Nunca realizar force push, reset destrutivo ou merge não autorizado.
- Garantir que os revisores não alterem inadvertidamente o workspace dos desenvolvedores.
- Executar a validação final contra o estado integrado da branch de destino.

Iniciar com limite configurável de dois agentes desenvolvedores simultâneos, considerando o MacBook Pro M2 Pro com 16 GB de RAM.

Não assumir que Git Worktree isola recursos externos. Implementar controle de concorrência para recursos compartilhados, incluindo:

- Bancos de dados.
- Emuladores Android.
- Simuladores iOS.
- Docker e portas locais.
- Processos de build.
- Arquivos de configuração e credenciais.

## 5. Capacidade B — Context Lifecycle Management

Implementar gerenciamento inteligente do ciclo de vida de contexto.

Requisitos:

- Estabelecer orçamento de contexto por tarefa e modelo.
- Monitorar crescimento da sessão.
- Detectar leituras redundantes e exploração improdutiva.
- Integrar com os mecanismos existentes de exploration budget e loop detection.
- Reutilizar compactação nativa do OpenCode quando disponível.
- Utilizar RTK para reduzir saídas de comandos.
- Utilizar Headroom para otimização de contexto.
- Utilizar Caveman e ASD-STE100 para comunicação eficiente.

Antes de compactar, encerrar ou trocar uma sessão, preservar:

- Objetivo da tarefa.
- Especificação TLC.
- Critérios de aceitação.
- Decisões técnicas.
- Arquivos alterados.
- Último commit validado.
- Resultados de testes.
- Problemas encontrados.
- Pendências.
- Worktree e branch.
- Estado necessário para retomada.

Utilizar ai-memory para conhecimento persistente relevante e os mecanismos de estado do framework para informações operacionais da tarefa.

Não transformar a memória persistente em um depósito indiscriminado de logs ou históricos completos.

Implementar reconstrução de contexto a partir do estado persistido, permitindo que um novo modelo continue o trabalho sem reler desnecessariamente todo o repositório.

Validar a compactação sem perda de requisitos ou decisões importantes.

## 6. Capacidade C — Quality Gate Engine

Implementar ou evoluir um mecanismo determinístico de validação por projeto.

A tarefa não pode ser considerada concluída apenas porque o agente afirma que terminou.

O framework deve suportar perfis configuráveis de validação para:

Flutter:
- Análise estática.
- Formatação.
- Testes unitários e de widgets.
- Build quando aplicável.

Android/Kotlin:
- Lint.
- Testes unitários.
- Compilação.
- Verificações específicas do projeto.

PHP/Laravel:
- Pint.
- Análise estática.
- Pest ou PHPUnit.
- Verificação de segurança do ambiente.

Python:
- Ruff.
- Type checking.
- Pytest.

Node.js/TypeScript:
- Lint.
- Type checking.
- Testes.
- Build.

Os comandos devem respeitar a configuração real de cada repositório, sem assumir que todos os projetos possuem os mesmos scripts.

Cada execução deve registrar:

- Comando executado.
- Exit code.
- Duração.
- Resultado.
- Evidências.
- Ambiente utilizado.
- Commit validado.

Implementar autocorreção controlada:

1. Executar a validação.
2. Identificar a falha.
3. Classificar o erro.
4. Encaminhar ao agente somente o contexto relevante.
5. Corrigir.
6. Executar novamente.
7. Interromper ou escalar ao atingir os limites configurados.

Utilizar inicialmente três tentativas de autocorreção por falha como valor configurável.

Detectar repetição do mesmo erro e interromper antecipadamente quando não houver progresso.

### Proteção obrigatória de ambientes

Nunca executar testes destrutivos contra bancos de staging ou produção.

Não executar migrations, resets, seeds destrutivos ou comandos equivalentes sem verificar o ambiente.

Quando não for possível comprovar que o ambiente de testes é seguro, bloquear a execução e informar o motivo.

Uma validação bloqueada ou não executada não pode ser classificada como aprovada.

Não permitir que agentes removam testes, desabilitem validações ou reduzam critérios de aceitação apenas para obter aprovação.

## 7. Capacidade E — Deterministic Hooks

Implementar ou evoluir mecanismos automáticos para verificações recorrentes.

Utilizar hooks nativos do OpenCode, Git ou mecanismos existentes no framework, conforme a arquitetura atual.

Automatizar:

- Formatação.
- Organização de imports.
- Lint.
- Validação de sintaxe.
- Detecção de segredos.
- Verificação de arquivos proibidos.
- Identificação de alterações fora do escopo.

Executar verificações rápidas após alterações relevantes e verificações completas nos checkpoints ou na entrega.

Evitar executar toda a suíte de testes após cada edição individual.

Impedir loops causados por hooks que alteram arquivos e disparam novamente os próprios hooks.

Garantir que falhas não sejam silenciosamente ignoradas.

Não depender exclusivamente de hooks locais para garantir qualidade. O orquestrador deve verificar explicitamente os resultados obrigatórios antes da aprovação.

## 8. Capacidade F — Checkpoint & Recovery

Evoluir os mecanismos existentes de checkpoint, persistência e retomada.

Cada etapa validada deve possuir um checkpoint recuperável contendo:

- Task ID.
- Repository.
- Branch.
- Worktree.
- Commit SHA.
- Spec reference.
- Acceptance criteria.
- Validation results.
- Provider.
- Model.
- Session ID.
- Status.
- Pending actions.
- Timestamp.

Adaptar esses campos ao formato de estado existente, evitando criar uma segunda fonte de verdade.

Gerar commits pequenos e atômicos nas branches isoladas, após as validações necessárias para cada etapa.

Não criar commits automáticos em branches protegidas ou na working tree principal do usuário.

Garantir recuperação após:

- Falha do agente.
- Indisponibilidade do provider.
- Esgotamento de quota.
- Timeout.
- Encerramento inesperado.
- Reinício do framework.
- Compactação de contexto.
- Reinício do OpenCode.
- Troca de modelo.

O próximo agente deve continuar a partir do último checkpoint válido, preservando alterações ainda não commitadas quando houver.

Validar obrigatoriamente a troca de modelos e a retomada usando OpenCode real.

Testes simulados são necessários, mas insuficientes como evidência final de funcionamento.

## 9. Independent Review

Preservar a separação entre implementação e revisão.

O Developer não pode aprovar a própria entrega.

O Reviewer deve receber contexto independente contendo:

- Especificação.
- Critérios de aceitação.
- Diff.
- Evidências de testes.
- Decisões arquiteturais relevantes.

O Reviewer deve avaliar:

- Correção funcional.
- Arquitetura.
- Segurança.
- Regressões.
- Complexidade desnecessária.
- Compatibilidade.
- Cobertura dos critérios de aceitação.
- Confiabilidade das evidências apresentadas.

O Manager deve coordenar correções e impedir a conclusão enquanto existirem problemas bloqueantes.

## 10. Observabilidade e métricas

Adicionar ou reutilizar mecanismos de telemetria para medir:

- Tokens de entrada e saída por tarefa.
- Tokens por tarefa concluída.
- Custo por tarefa, quando disponível.
- Tempo total de execução.
- Tempo de validação.
- Quantidade de chamadas ao modelo.
- Quantidade de leituras de arquivos.
- Leituras redundantes.
- Compactações de contexto.
- Trocas de modelo.
- Tentativas de autocorreção.
- Intervenções humanas.
- Aprovação na primeira revisão.
- Recuperações bem-sucedidas.
- Conflitos entre agentes.
- Consumo de CPU e memória, quando disponível.

Não inventar métricas indisponíveis.

Registrar valores desconhecidos explicitamente.

Criar uma baseline antes das alterações e compará-la com os resultados posteriores.

Não estabelecer ganhos percentuais arbitrários sem evidência.

## 11. Ordem de implementação

Fase 0:
- Auditoria.
- Baseline.
- Especificação TLC.
- Identificação de capacidades existentes.

Fase 1:
- Quality Gates.
- Proteção de ambientes.
- Checkpoints.
- Recuperação e fallback.

Fase 2:
- Git Worktree Management.
- Controle de concorrência.
- Execução paralela segura.

Fase 3:
- Context Lifecycle Management.
- Compactação.
- Reconstrução de contexto.
- Integração com memória.

Fase 4:
- Deterministic Hooks.
- Métricas e otimização.

Fase 5:
- Validação integrada.
- Revisão independente.
- Documentação.
- Preparação da entrega.

Adaptar a sequência caso a auditoria identifique dependências técnicas ou funcionalidades já implementadas.

## 12. Validação obrigatória

Executar testes unitários, testes de integração, testes de recuperação e testes end-to-end.

Comprovar os seguintes cenários:

1. Dois agentes implementam tarefas independentes no mesmo repositório, utilizando worktrees distintas.
2. Uma falha de teste é detectada e corrigida automaticamente.
3. Uma falha persistente interrompe a autocorreção sem entrar em loop.
4. Uma sessão é compactada e retomada sem perda dos critérios de aceitação.
5. Um modelo fica indisponível e outro assume a tarefa.
6. O framework é reiniciado e recupera corretamente a execução.
7. Uma worktree com alterações pendentes é preservada.
8. Um conflito de integração é identificado e tratado.
9. Um ambiente de staging é protegido contra testes destrutivos.
10. Um hook de formatação é executado sem consumir uma chamada de IA desnecessária.
11. Uma tarefa é rejeitada pelo Reviewer mesmo após aprovação nos testes.
12. Uma tarefa completa é executada pelo OpenCode real, do planejamento à revisão.

Utilizar repositórios temporários e ambientes isolados para cenários destrutivos ou de falha.

Não confundir simulação com validação real.

Após validar o framework, executar uma tarefa real, de baixo risco, em um projeto autorizado que já utilize o framework.

Projetos candidatos:

- /Users/u020858/Desktop/workspace/XPInc.App.Flutter
- /Users/u020858/Desktop/workspace/backend/login/fp-auth-np-credential
- /Users/u020858/Desktop/workspace/backend/login/fp-authentication-apims

Não realizar alterações em produção nem publicar código sem autorização.

## 13. Definition of Done

A implementação estará concluída somente quando:

- A auditoria estiver documentada.
- As cinco capacidades estiverem implementadas ou comprovadamente atendidas pelo código existente.
- A suíte de testes estiver aprovada.
- A execução real no OpenCode estiver comprovada.
- A retomada real após falha estiver comprovada.
- A execução paralela estiver comprovada.
- Os mecanismos de segurança estiverem validados.
- A revisão independente estiver aprovada.
- Não houver regressões nas funcionalidades existentes.
- A documentação estiver atualizada.
- As decisões relevantes estiverem persistidas.
- As métricas disponíveis estiverem registradas.
- Os commits estiverem organizados.
- As limitações restantes estiverem explicitamente identificadas.

Não realizar merge na main sem autorização aplicável.

## 14. Forma de trabalho e comunicação

Assuma responsabilidade pela entrega de ponta a ponta.

Utilize OpenCode para implementar, o orquestrador para coordenar e um agente independente para revisar.

Não me interrompa para decisões operacionais triviais.

Escale somente bloqueios reais, riscos relevantes, conflitos arquiteturais ou ações que necessitem de autorização.

Se o Mac ou o repositório estiver indisponível, preserve o estado da tarefa e utilize os mecanismos de retomada efetivamente disponíveis. Não informe que houve execução sem evidências.

Forneça atualizações objetivas contendo:

- Fase atual.
- O que foi implementado.
- Evidências reais.
- Testes executados.
- Bloqueios.
- Próxima ação.

Ao finalizar, entregue um relatório comparando o estado anterior e posterior do framework, incluindo arquivos alterados, commits, testes, validações reais, métricas e limitações.

A prioridade é melhorar minha produtividade real como engenheiro, não aumentar a complexidade do framework ou a quantidade de agentes.

Inicie pela auditoria e prossiga com a execução.
