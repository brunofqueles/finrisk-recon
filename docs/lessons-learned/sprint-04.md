# Lições aprendidas: Sprint 4 (30/11 a 04/12/2026)

Registro feito na retrospectiva de 04/12/2026 (RECON-41). Os fatos vêm dos registros em `docs/validation/`, dos comentários do Jira e do Git; o que não foi conferido sai marcado como suposição. O modelo e as regras de escrita estão em `README.md`.

## O que deu errado

### S04-01 Calendário de feriados escrito de memória

- **Contexto:** 03/12, RECON-35 (gerador de débito).
- **O que aconteceu:** a primeira lista de feriados do gerador foi escrita de memória pelo assistente e estava incompleta: faltavam a segunda e a terça de Carnaval e o Corpus Christi. O Bruno pediu o calendário bancário nacional, e a lista foi substituída por uma pesquisada (Febraban 2026, lida em republicação; Resolução CMN 4.880/2020; calendário da Prefeitura de São Paulo). Por decisão do Bruno, 25/01 e 09/07 de São Paulo contam como dias não úteis.
- **Causa:** fato: a lista saiu sem fonte.
- **O que fazemos agora:** premissa de calendário só entra com fonte. O que a fonte não confirma fica marcado como `[PREMISSA]` no código e no registro (2027 derivado; efeito dos feriados de São Paulo no pagamento da adquirente). Registro: `docs/validation/recon-35-gerador-de-debito.md`.

### S04-02 PR mesclado antes de o CI ser visto

- **Contexto:** 03/12, PR #30 (RECON-35).
- **O que aconteceu:** o PR foi mesclado antes de o CI ser confirmado; o print mostrou o CI verde depois. No PR #31 o merge esperou o CI verde (17 s). Em 02/12, o PR #27 também foi mesclado antes de o CI terminar (S04-15).
- **Causa:** fato: o repositório privado no GitHub Free não tem proteção de branch, então um CI vermelho não bloqueia o merge (provado no PR #28, descartável, com um `import` sem uso).
- **O que fazemos agora:** merge só com o CI visto verde. A proteção de branch fica para quando o repositório for público (RECON-74); segundo a documentação do GitHub lida em 03/12, ela existe no Free para repositório público (não testado).

### S04-03 Saída da CLI esperada sem testar

- **Contexto:** 03/12, `bundle deploy` e `bundle run` da RECON-35.
- **O que aconteceu:** o assistente esperou a mensagem "Deployment complete!" (a CLI 1.26.0 não a imprime, como na S03-08) e previu que o segundo deploy enviaria "uns 9 arquivos"; foram 7 (3 alterados e 4 novos), porque o deploy é incremental. O campo `Output:` das tarefas de notebook também vem vazio na CLI; o `print` aparece na tela do run.
- **Causa:** fato: as previsões foram feitas sem executar.
- **O que fazemos agora:** testar antes de afirmar o que a ferramenta imprime. A prova do deploy é a saída do `bundle run` (`TERMINATED SUCCESS`) e a tela do run.

### S04-04 SQL do Databricks entregue sem poder executá-lo

- **Contexto:** 03/12, comparação de bytes entre o VM e o Databricks (RECON-35).
- **O que aconteceu:** a primeira consulta falhou com `UC_VOLUME_NOT_FOUND` (um `*` no lugar do nome do Volume) e a segunda com `Specified regexp group (1) cannot exceed 0` (`regexp_extract` sem o grupo `0`; o erro já estava na primeira versão, escondido pelo primeiro). A consulta seguinte, validada antes com `sqlglot`, rodou sem erro.
- **Causa:** fato: o assistente não executa SQL no Databricks. A validação com `sqlglot` pega erro de sintaxe, não de semântica.
- **O que fazemos agora:** validar a sintaxe no VM antes de passar o SQL e avisar que a semântica só se confirma no Databricks. Achados no registro da RECON-35.

### S04-05 Mensagem longa fez o Bruno se perder

- **Contexto:** 03/12 (17:51), fechamento da RECON-35.
- **O que aconteceu:** uma mensagem juntou o aviso do registro, observações e outro assunto. O Bruno respondeu que não entendeu nada e pediu poucas linhas. Em 04/12 ele limitou as respostas a 5 linhas.
- **Causa:** fato: a mensagem misturou assuntos e passos.
- **O que fazemos agora:** um passo por mensagem; para "o que falta?", responder em poucas linhas. A resposta curta funcionou na revisão de 04/12 (S04-21).

### S04-06 Git folder do Databricks atrás da `main`

- **Contexto:** 04/12, revisão de dúvidas (RECON-71).
- **O que aconteceu:** a Git folder ficou no commit do último Pull (27/11, `49837f7`). Em 04/12 faltavam 17 commits (36 arquivos, conferido no Git), e o Bruno sentiu falta de ver o código no Databricks. Nenhum job dependia dela: o bundle envia os arquivos para outra pasta do workspace. O Pull de 04/12 funcionou.
- **Causa:** fato: a regra "Pull só se algo rodar lá", proposta pelo assistente, considerou só a execução e não a visualização.
- **O que fazemos agora:** Pull da Git folder depois de cada merge (decisão do Bruno em 04/12). Papel da Git folder: ADR-0006.

### S04-07 Evidência no Databricks sem automação e sem notebook

- **Contexto:** 04/12, revisão de dúvidas (RECON-71).
- **O que aconteceu:** as provas da RECON-35 no Databricks (comparação de bytes e 14 verificações) foram SQL colado no SQL Editor e registrado em Markdown. Não há teste automatizado nem notebook para ver os dados. O Bruno apontou que, em outros projetos, tinha testes e evidências em notebooks. Uma busca no Jira (04/12) não achou história para isso.
- **Causa:** fato: o plano não previa visualização por notebook nem teste de integração no Databricks.
- **O que fazemos agora:** RECON-72 (notebooks de exploração de Bronze, Silver e Gold, 1,5 pontos, backlog). Teste de integração automatizado no Databricks continua sem história.

### S04-08 MCP do Databricks devolve falha como sucesso aparente

- **Contexto:** 03/12, V-11 (RECON-27).
- **O que aconteceu:** no servidor MCP gerenciado, uma instrução que falha devolve HTTP 200 e `isError: false`; o erro vem em `status.state = FAILED`. No teste com o Claude Code, o modelo leu o `FAILED` porque o prompt pedia o `status.state`. Sem esse pedido, não foi testado.
- **Causa:** fato: comportamento do servidor (registro da V-11).
- **O que fazemos agora:** quem usar o MCP lê o `status.state`, não o `isError`. Registro: `docs/validation/v-11-claude-code-e-mcp-do-databricks.md`.

### S04-09 Auditoria demora e horários lembrados não servem de prova

- **Contexto:** 03/12, V-11.
- **O que aconteceu:** o `system.access.audit` publicou os eventos em mais de ~6 min e menos de ~15 min (duas observações). A primeira consulta saiu incompleta e a segunda fechou. Os horários aproximados dados pelo assistente (~14:20 e ~14:26) estavam 3 a 4 min fora dos do log (14:23 e 14:24:50).
- **Causa:** fato: atraso de publicação, não medido de forma sistemática.
- **O que fazemos agora:** concluir por ausência de evento só depois de ~15 min. Usar o log, e o `system.query.history` com `statement_id` para fechar a correlação, em vez de horários lembrados.

### S04-10 V-11 estourou a estimativa

- **Contexto:** 02 e 03/12, RECON-27.
- **O que aconteceu:** a V-11 levou 2h15 contra 1 ponto.
- **Causa:** suposição: o trabalho do lado do cliente (login, aprovações e espera do `audit`) foi subestimado. Não foi medido.
- **O que fazemos agora:** ao estimar um teste que depende de ferramenta cliente e de logs com atraso, contar login, aprovações e espera (proposta; os números são do Bruno).

### S04-11 Conclusão tirada de print em vez do Git

- **Contexto:** 02/12, CI (RECON-34).
- **O que aconteceu:** o assistente afirmou que o `ci.yml` tinha chegado à `main`, a partir da barra lateral do Actions, e que "o PR não existe", a partir de uma lista de PRs desatualizada. As duas afirmações foram corrigidas ao conferir no Git.
- **Causa:** fato: a conclusão veio da interface e não do Git.
- **O que fazemos agora:** confirmar com o Git (`git log`, `git branch -a`) antes de concluir a partir de print.

### S04-12 Conclusão tirada da documentação em vez de um teste

- **Contexto:** 02/12, V-11.
- **O que aconteceu:** a documentação do Databricks condiciona o servidor MCP gerenciado a uma prévia habilitada pelo administrador, opção que não aparece na interface do Free. O assistente concluiu que ele estaria bloqueado; o endpoint respondeu HTTP 200 e funcionou.
- **Causa:** fato: a conclusão veio da documentação. Suposição: o servidor vem habilitado por padrão no Free (não confirmada; o motivo não foi investigado).
- **O que fazemos agora:** testar antes de concluir a partir da documentação (S03-21 vale para ADRs; aqui vale para qualquer conclusão).

### S04-13 Estado salvo fora da nota do Projeto

- **Contexto:** 02/12.
- **O que aconteceu:** o assistente disse que salvaria o estado na nota do Projeto e salvou num checkpoint separado (`claude/checkpoint_02122026_v11.md`), avisando do desvio. O checkpoint ficou obsoleto em 03/12, e a exclusão ainda não foi aprovada.
- **Causa:** fato: o salvamento não seguiu o que foi dito.
- **O que fazemos agora:** o que o assistente disser que vai salvar "na nota do Projeto" vai para `claude/estado_atual_finrisk.md`.

### S04-14 Sprint acima da capacidade e horas disponíveis não registradas

- **Contexto:** Sprint 4 (30/11 a 04/12).
- **O que aconteceu:** a sprint começou com 27 pontos para 25 h (estouro consciente de 1 h, decidido em 30/11) e fechou com 28 (a RECON-71 entrou em 04/12). Entregou 15,5 pontos (55%) em 12h47 registradas nas histórias. As horas disponíveis por dia não foram registradas; o Bruno disse ter 5 h na quinta e na sexta.
- **Causa:** fato: sem as horas disponíveis, não dá para separar falta de tempo de erro de estimativa. Suposição: nem todos os dias tiveram 5 h.
- **O que fazemos agora (proposta):** registrar na rotina de cada sprint as horas disponíveis por dia. A margem do R1 depende da média de horas por dia (equilíbrio em ≈2,9 h por dia em 04/12, conta do assistente).

### S04-15 Incidente do GitHub em 02/12

- **Contexto:** 02/12, CI (RECON-34).
- **O que aconteceu:** o GitHub registrou "Incident with Webhooks and Actions", com o Actions em Major Outage (githubstatus.com, lido por WebFetch com resumo). Os runs atrasaram, o PR #27 foi mesclado antes de o CI terminar e nada se perdeu. Um estado "preso" da interface sumiu com F5.
- **Causa:** fato: incidente externo.
- **O que fazemos agora:** consultar githubstatus.com quando a interface do GitHub se comportar de modo estranho. Merge só com o CI verde (S04-02).

## O que deu certo

### S04-16 Secret fora do ambiente antes de abrir o Claude Code

- **Contexto:** 03/12, V-11.
- **O que aconteceu:** um processo herda as variáveis de ambiente da janela que o abre. O secret ficou numa variável do PowerShell (que o processo filho não herda) antes de abrir o Claude Code, e só o token de 1 hora ficou no ambiente. Depois o secret foi apagado e a pasta local de teste removida (conferido com `Test-Path`: `False`).
- **Por que funcionou:** fato: a variável do PowerShell não é herdada pelo processo filho, e o token de 1 hora expira.
- **O que fazemos agora:** a mesma regra antes de abrir qualquer programa que rode comandos. Registro da V-11.

### S04-17 Determinismo entre ambientes provado com `binaryFile` e `sha2`

- **Contexto:** 03/12, RECON-35.
- **O que aconteceu:** lendo o Volume como `binaryFile` no SQL Editor e calculando `sha2`, os 29 arquivos de 02/12 tiveram o mesmo tamanho e os mesmos 16 primeiros caracteres do SHA-256 no VM e no Databricks. A prova foi barata e reduziu o risco de diferença entre ambientes.
- **Por que funcionou:** fato: o gerador usa só a biblioteca padrão, `Decimal` para dinheiro e sorteio por semente e data.
- **O que fazemos agora:** repetir a comparação ao mudar o gerador (procedimento no registro). Só 16 caracteres do hash foram comparados, não o hash inteiro.

### S04-18 Estragar o código de propósito

- **Contexto:** 03/12, RECON-35.
- **O que aconteceu:** sete alterações propositais no gerador (arredondamento da taxa, contagem do rodapé, valor do crédito, filtro de liquidação, atraso da captura, arquivo por hora e semente ignorada) quebraram, cada uma, pelo menos um teste.
- **Por que funcionou:** fato: as provas de coerência leem os arquivos gravados e não só funções isoladas.
- **O que fazemos agora:** ao escrever provas, estragar o código de propósito para ver se elas falham.

### S04-19 RECON-35 em dois PRs, com cada etapa provada no Databricks

- **Contexto:** 03/12, RECON-35.
- **O que aconteceu:** o PR #30 trouxe o bundle mínimo, o empacotamento e a DDL; o PR #31, o gerador. A história fechou em 2h20 contra 3,5 pontos (0,67×).
- **Por que funcionou:** suposição: etapas pequenas, cada uma provada antes da seguinte, reduziram retrabalho. É uma só história de código.
- **O que fazemos agora:** repetir o método na F2 em diante, sem tratar 0,67× como fator de correção.

### S04-20 Uma decisão por mensagem, com a recomendação marcada

- **Contexto:** modelo de dados (RECON-18, 30/11 e 01/12) e ponto de controle de 04/12.
- **O que aconteceu:** as decisões do modelo e as seis do ponto de controle foram tomadas uma por vez, com a recomendação marcada. O ponto de controle levou cerca de 20 minutos de relógio (15:08 a ~15:27).
- **Por que funcionou:** suposição: cada mensagem pedia uma só escolha, com a análise do assistente ao lado.
- **O que fazemos agora:** manter. Quando há muitas opções, agrupar (os 8 cenários de realismo viraram 3 grupos).

### S04-21 Revisão de dúvidas em 0h55 em vez de 3 h

- **Contexto:** 04/12, RECON-71.
- **O que aconteceu:** o Bruno previu 3 h de revisão geral; levou 0h55. Ele listou 10 dúvidas antes, e cada uma foi respondida em até 5 linhas, com o assistente abrindo a fonte (Git, Jira, ADR) na resposta. Resultado: a regra do Pull depois de cada merge (S04-06) e a RECON-72 (S04-07).
- **Por que funcionou:** suposição: a lista prévia e o limite de linhas evitaram uma revisão sem fim.
- **O que fazemos agora:** diante de "vamos revisar tudo", listar as dúvidas primeiro, com teto de tempo e saída definida (cada dúvida respondida ou virada história).

### S04-22 Varredura do histórico antes de abrir o repositório

- **Contexto:** 04/12, D-05.
- **O que aconteceu:** uma varredura só de leitura nos 67 commits (conteúdo dos arquivos) não achou host do workspace, Application ID (pelos prefixos), padrões de token, caminho local nem e-mail dentro de arquivos. Achou o e-mail pessoal do Bruno como autor de todos os commits (não é um endereço `noreply`) e a falta de um arquivo de licença. A varredura não cobriu descrições de PR, comentários e logs do Actions.
- **Por que funcionou:** fato: o runbook manda manter Application ID e host fora do repositório, e a varredura confirmou isso para o conteúdo dos arquivos.
- **O que fazemos agora:** RECON-74 (preparar o repositório para ficar público, Sprint 5, 3 pontos).

### S04-23 `GRANT` é silencioso: provar por leitura e por comportamento

- **Contexto:** RECON-33 (H2, catálogos e privilégios do service principal).
- **O que aconteceu:** "rodou sem erro" não prova que o privilégio foi dado. A conferência usou `databricks grants get` (só permissões diretas), `get-effective` (inclui as herdadas) e testes de comportamento, com um controle negativo antes e um teste positivo depois.
- **Por que funcionou:** fato: o runbook registra que o `GRANT` é silencioso.
- **O que fazemos agora:** provar privilégio por leitura e por comportamento. Registro: `docs/runbook/catalogos-e-privilegios-do-sp.md`.
