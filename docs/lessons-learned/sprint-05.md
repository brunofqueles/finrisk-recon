# Lições aprendidas: Sprint 5 (07 a 11/12/2026)

Registro feito na rotina de 10/12/2026 (RECON-66), com a sprint ainda aberta; se houver mais lições em 11/12, entram neste arquivo antes de a sprint fechar. Os fatos vêm dos registros em `docs/validation/`, dos comentários do Jira e do Git; o que não foi conferido sai marcado como suposição. O modelo e as regras de escrita estão em `README.md`.

## O que deu errado

### S05-01 Estimativa feita para outro modelo de trabalho

- **Contexto:** 07 e 08/12, RECON-36 (F2, ingestão do S4 até a Silver).
- **O que aconteceu:** a F2 foi estimada em 3 pontos (1 ponto = 1 hora estimada) no plano de 30/11, com o Claude Code escrevendo o código e o Bruno só fazendo o commit. Em 07/12 o modelo de trabalho mudou: os notebooks passaram a ser feitos passo a passo na Git folder do Databricks, com o Bruno colando e executando o código, e a lógica passa depois para `src/recon/`. A primeira sessão (07/12, das 14:16 às 17:43, com pausas e a conversa sobre o método) cobriu só a Bronze. O aviso do impacto nas horas veio depois dessa sessão, e o `Parcial: 4h10` foi registrado no Jira em 08/12. A F2 fechou em 8h10 (8,17 h), cerca de 2,7× a estimativa (conta do assistente).
- **Causa:** fato: o comentário `Parcial` da RECON-36 registra que a estimativa foi feita para outro modelo. Suposição: parte do custo é única da F2 (primeiros testes com Spark no CI, primeira tarefa de ingestão no job, desenho dos módulos); a F3 mostrará se o ritmo se repete. Não medido.
- **O que fazemos agora:** avisar o impacto de uma mudança de método nas estimativas antes da primeira sessão, e não depois. A F3 é reestimada ao iniciar (decisão de 04/12) e a recalibração geral fica na RECON-76 (18/12), com a F2 e a F3 medidas (S05-02).

### S05-02 Gatilho de recalibração disparou e a semana teve 20 horas

- **Contexto:** Sprint 5 (07 a 11/12), rotina RECON-66 em 10/12.
- **O que aconteceu:** a sprint começou com 15,5 pontos para 25 h nominais. Até 10/12 só a F2 está concluída: 3 de 14,5 pontos sem a rotina (21%), como se contou na Sprint 4, ou 3 de 15,5 (19%) com ela. Mesmo com a F3 e a F4 fechadas em 11/12 seriam 6,5 pontos (45% de 14,5), abaixo dos 50% do gatilho do Charter. As horas disponíveis por dia, registradas pela primeira vez (S04-14), foram 5, 5, 0, 5 e 5 (segunda a sexta; quinta e sexta são previsão): 20 h contra 25 nominais. Em 09/12 não houve trabalho no projeto, por demanda de outro projeto.
- **Causa:** fato: o plano de 15,5 pontos foi feito com as estimativas do modelo antigo (S05-01) e a semana teve 20 h, não 25. Suposição: o dia sem horas foi pontual e as 5 h por dia valem para a Sprint 6 (a confirmar).
- **O que fazemos agora:** o gatilho (menos de 50% do planejado, ou capacidade diária que muda) fica registrado e a recalibração é feita na RECON-76 (18/12), com as horas disponíveis por dia de cada sprint. A Sprint 6 é planejada abaixo da capacidade nominal: F3 a F6 (8,5 pontos, cerca de 23 h pelo ritmo da F2, uma amostra só) mais a rotina e a RECON-76; a RECON-74 vai para a Sprint 7 (decisão provisória de 10/12).

### S05-03 Horas informadas de forma ambígua

- **Contexto:** 08/12, fechamento da RECON-36.
- **O que aconteceu:** o Jira já tinha o comentário `Parcial: 4h10`. O Bruno escreveu "gastamos 4h00 hoje". O número podia ser o total da F2 ou as horas depois do Parcial. O assistente perguntou, e a resposta foi que as 4h00 se somavam: 8h10 no total.
- **Causa:** fato: a mesma frase servia aos dois sentidos.
- **O que fazemos agora:** com um Parcial já postado, perguntar se as horas informadas somam ou são o total antes de escrever o comentário final. A regra de pedir o número exato continua valendo.

### S05-04 Espaço no fim de linha num notebook commitado pelo Databricks

- **Contexto:** 07/12, primeiro commit do notebook da Bronze (RECON-36), feito pela janela de Git do Databricks.
- **O que aconteceu:** a linha `# Imports ` do notebook commitado tinha um espaço no fim, que o `ruff format --check` da CI reprova (o ruff também formata `.ipynb`). O problema foi achado na conferência do arquivo commitado, feita na VM, antes de existir PR, e corrigido no segundo commit.
- **Causa:** fato: o commit pela janela do Databricks passou com o espaço. Suposição: outros espaços e imports sem uso passam da mesma forma, porque a janela não roda o `ruff`.
- **O que fazemos agora:** depois de cada commit de notebook pelo Databricks, `git pull` local e `ruff check` e `ruff format --check` no arquivo, antes de abrir a PR. Import sem uso também reprova o `ruff check`: não commitar um notebook cujos imports ainda não têm código que os use.

## O que deu certo

### S05-05 Os primeiros testes com Spark passaram na CI, sem Spark local

- **Contexto:** 08/12, RECON-36.
- **O que aconteceu:** a VM do assistente só tem Java 11 e o Spark 4 não sobe nela; o download de um JDK foi negado e o Bruno escolheu não autorizar. Os 40 testes com Spark (pyspark 4.2.0, Java 17 do runner) rodaram só na CI e passaram na primeira tentativa: 153 testes ao todo. Antes de abrir a PR, o Bruno rodou a CI à mão na branch (Actions, Run workflow) e viu o resultado verde; o CI da PR e o do push na `main` também passaram.
- **Por que funcionou:** fato: o workflow tem o gatilho `workflow_dispatch` e rodou na branch da história sem PR (S03-14 testou o botão). Suposição: os testes rodam em Parquet com `spark_catalog`, não em Delta no Unity Catalog; por isso não cobrem o append numa tabela Delta já preenchida (registro em `docs/validation/recon-36-ingestao-do-s4.md`).
- **O que fazemos agora:** para código com Spark, rodar a CI à mão na branch antes de abrir a PR. A prova em Delta continua sendo feita no Databricks.

### S05-06 A partida a frio e a repetição provaram a ingestão

- **Contexto:** 08/12, RECON-36.
- **O que aconteceu:** a primeira execução da `ingest_s4` no job encontrou as tabelas já preenchidas pelos notebooks e gravou 0 linhas. Isso mostra que os identificadores do módulo são os do notebook, mas não prova a carga. O Bruno apagou as 6 tabelas e as 4 views no dev e a segunda execução gravou 201, 601 e 731 linhas na Bronze e 200, 600 e 730 na Silver. A terceira gravou 0, com a `generate_debit` regravando os arquivos do S4 no mesmo job. O histórico do Delta ficou só com as versões 0 e 1.
- **Por que funcionou:** fato: as três execuções cobrem três situações (tabelas já preenchidas, partida a frio e repetição). Sem a partida a frio, os 0 da primeira execução poderiam esconder uma carga que não funciona.
- **O que fazemos agora:** provar a idempotência de uma ingestão com partida a frio e repetição, antes e depois. O passo a passo, com os comandos de apagar as tabelas, está em `docs/validation/recon-36-ingestao-do-s4.md`.
