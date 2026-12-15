# Lições aprendidas: Sprint 5 (07 a 11/12/2026)

Registro feito na rotina de 10/12/2026 (RECON-66), com a sprint ainda aberta, e completado em 15/12/2026 com as lições S05-07 a S05-12, depois do fechamento da sprint em 14/12. Os fatos vêm dos registros em `docs/validation/`, dos comentários do Jira e do Git; o que não foi conferido sai marcado como suposição. O modelo e as regras de escrita estão em `README.md`.

## O que deu errado

### S05-01 Estimativa feita para outro modelo de trabalho

- **Contexto:** 07 e 08/12, RECON-36 (F2, ingestão do S4 até a Silver).
- **O que aconteceu:** a F2 foi estimada em 3 pontos (1 ponto = 1 hora estimada) no plano de 30/11, com o Claude Code escrevendo o código e o Bruno só fazendo o commit. Em 07/12 o modelo de trabalho mudou: os notebooks passaram a ser feitos passo a passo na Git folder do Databricks, com o Bruno colando e executando o código, e a lógica passa depois para `src/recon/`. A primeira sessão (07/12, das 14:16 às 17:43, com pausas e a conversa sobre o método) cobriu só a Bronze. O aviso do impacto nas horas veio depois dessa sessão, e o `Parcial: 4h10` foi registrado no Jira em 08/12. A F2 fechou em 8h10 (8,17 h), cerca de 2,7× a estimativa (conta do assistente).
- **Causa:** fato: o comentário `Parcial` da RECON-36 registra que a estimativa foi feita para outro modelo. Suposição: parte do custo é única da F2 (primeiros testes com Spark no CI, primeira tarefa de ingestão no job, desenho dos módulos); a F3 mostrará se o ritmo se repete. Não medido.
- **O que fazemos agora:** avisar o impacto de uma mudança de método nas estimativas antes da primeira sessão, e não depois. A F3 é reestimada ao iniciar (decisão de 04/12) e a recalibração geral fica na RECON-76 (18/12), com a F2 e a F3 medidas (S05-02).
- **Atualização de 14/12:** a recalibração geral foi feita na RECON-76 em 14/12, quatro dias antes do previsto. Ela usou o ritmo medido por dia, e não um fator por ponto, porque a F2 (cerca de 2,7×) e a F3 (cerca de 0,73×) são histórias diferentes (S05-09).

### S05-02 Gatilho de recalibração disparou e a semana teve 20 horas

- **Contexto:** Sprint 5 (07 a 11/12), rotina RECON-66 em 10/12.
- **O que aconteceu:** a sprint começou com 15,5 pontos para 25 h nominais. Até 10/12 só a F2 está concluída: 3 de 14,5 pontos sem a rotina (21%), como se contou na Sprint 4, ou 3 de 15,5 (19%) com ela. Mesmo com a F3 e a F4 fechadas em 11/12 seriam 6,5 pontos (45% de 14,5), abaixo dos 50% do gatilho do Charter. As horas disponíveis por dia, registradas pela primeira vez (S04-14), foram 5, 5, 0, 5 e 5 (segunda a sexta; quinta e sexta são previsão): 20 h contra 25 nominais. Em 09/12 não houve trabalho no projeto, por demanda de outro projeto.
- **Causa:** fato: o plano de 15,5 pontos foi feito com as estimativas do modelo antigo (S05-01) e a semana teve 20 h, não 25. Suposição: o dia sem horas foi pontual e as 5 h por dia valem para a Sprint 6 (a confirmar).
- **O que fazemos agora:** o gatilho (menos de 50% do planejado, ou capacidade diária que muda) fica registrado e a recalibração é feita na RECON-76 (18/12), com as horas disponíveis por dia de cada sprint. A Sprint 6 é planejada abaixo da capacidade nominal: F3 a F6 (8,5 pontos, cerca de 23 h pelo ritmo da F2, uma amostra só) mais a rotina e a RECON-76; a RECON-74 vai para a Sprint 7 (decisão provisória de 10/12).
- **Atualização de 14/12:** a sprint fechou com 2 de 7 histórias e 7 de 18 pontos (39%), e a semana teve no máximo 15 h, e não 20, porque a sexta (11/12) também não teve trabalho. O gatilho disparou e a recalibração foi feita na RECON-76: R1 de 15/01 para 29/01/2027, com checagem em 08/01/2027. A RECON-74 ficou na Sprint 7 (decisão confirmada).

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

### S05-07 A pergunta sobre a simulação diária só surgiu na F3

- **Contexto:** 10/12, RECON-37 (F3, ingestão do S2 e do S3).
- **O que aconteceu:** durante a F3, o Bruno perguntou se o projeto simula dados todos os dias, como uma empresa de pagamentos que funciona sem parar, e decidiu que a simulação deve ser real, e não estática. Naquele momento o gerador rodava à mão, com uma data de referência; o job não tinha agendamento; e o gerador emitia só linhas `I` com pagamento `PAID` e `resend_flag` falso, sem falhas. Nenhuma história do Jira cobria rodar o job todo dia, de forma agendada. A injeção de falhas já estava prevista dentro de cada história de cenário (C0 a C10).
- **Causa:** fato: o planejamento do épico não tinha uma história para a execução agendada. Suposição: perguntas sobre o realismo do dado simulado deveriam entrar no planejamento do épico, e não na terceira ingestão.
- **O que fazemos agora:** a base do R1 é a alternativa A (o job roda uma vez por dia, com o S1, o S2 e o S3), e a execução diária agendada virou a RECON-81 (R2). Ao planejar um épico, perguntar como o dado simulado se comporta ao longo dos dias antes de estimar as histórias.

### S05-08 Mudança da credencial padrão do GitHub proposta sem ler o ADR-0006 e a V-06

- **Contexto:** 10/12, verificação dos tokens do GitHub usados pelo Databricks.
- **O que aconteceu:** o assistente propôs trocar a credencial Git padrão do workspace do Databricks. O ADR-0006 e a V-06 dizem para não alterá-la, porque ela é usada por jobs e por outras Git folders, e nenhum dos dois documentos tinha sido aberto antes da proposta. O Bruno fez a troca e a reverteu a pedido do assistente; o teste feito nesse intervalo não informou nada.
- **Causa:** fato: a proposta veio antes da leitura das duas fontes. Suposição: a regra de abrir a fonte antes de afirmar (S03-03) foi tratada como válida só para afirmações, e não para propostas de mudança de configuração.
- **O que fazemos agora:** antes de propor uma mudança de configuração, ler os ADRs e os registros de validação que tratam dela e dizer ao Bruno o que eles dizem. A credencial padrão não é alterada sem prova de que é preciso.

### S05-09 Plano de 25 h por semana com o ritmo medido em cerca de 14 h

- **Contexto:** planejamento da Sprint 5 (07/12) e fechamento em 14/12.
- **O que aconteceu:** a Sprint 5 foi planejada para 25 h nominais (5 h por dia). As horas registradas nas Sprints 3 e 4 tinham sido 13,6 h e 13,7 h por semana. A Sprint 5 teve no máximo 15 h disponíveis (conta do assistente: 5, 5, 0, 5 e 0 h, de segunda a sexta; na quarta houve demanda de outro projeto e na sexta não houve trabalho) e fechou com 2 de 7 histórias e 7 de 18 pontos (39%).
- **Causa:** fato: o plano usou a capacidade nominal, e não a medida, com estimativas feitas para o modelo antigo de trabalho (S05-01). Suposição: com as Sprints 3 e 4 como amostra (pequena), o ritmo medido por dia útil é a base de planejamento mais próxima da realidade.
- **O que fazemos agora:** planejar pelo ritmo medido (cerca de 2,8 h por dia útil, desde 14/12), registrar o calendário de cada sprint, marcar uma checagem do ritmo (08/01/2027) e combinar antes uma lista de corte. O replanejamento está na RECON-76 e no Charter 2.3.1.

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

### S05-10 A F3 reaproveitou o padrão da F2

- **Contexto:** 10/12, RECON-37 (F3).
- **O que aconteceu:** a F3 seguiu o desenho da F2: fonte declarada em `sources.py` (`Source` e `Column`), notebooks validados primeiro no Databricks, lógica passada depois para os módulos de `src/recon/pipeline/` e tarefa nova só no job. Os módulos `sources`, `silver` e `ddl` foram ampliados para o S2 e o S3, em vez de criar módulos novos. A F3 fechou em 2h56 (2,93 h) contra 4 pontos estimados; a F2 tinha levado 8h10 (8,17 h) contra 3.
- **Por que funcionou:** fato: o mesmo padrão serviu a duas fontes novas. Suposição: parte do custo da F2 foi única (primeiros testes com Spark na CI, primeira tarefa de ingestão no job); são duas histórias diferentes, e as duas juntas não sustentam um fator de correção.
- **O que fazemos agora:** nas próximas ingestões, partir do mesmo padrão onde ele couber (o S1 é streaming e vai exigir ajustes) e medir de novo antes de concluir algo sobre o ritmo.

### S05-11 A suíte com Spark rodada antes do commit pegou dois testes errados

- **Contexto:** 10/12, RECON-37.
- **O que aconteceu:** antes de pedir o commit, o assistente rodou a suíte completa (218 testes) com Spark 4.2.0 num ambiente com Java 21, já que a VM do projeto só tem Java 11. Dois testes novos falharam na primeira execução: um assumia que `prepare_rows` descarta a coluna `record_type` do S3, e outro assumia que a ordem das colunas da saída é a de `business_columns`. Os dois comportamentos só valem em `plan_rows` e na Silver. O erro estava nos testes, e eles foram corrigidos; o código não mudou.
- **Por que funcionou:** fato: só a execução mostrou que as suposições dos testes estavam erradas.
- **O que fazemos agora:** rodar a suíte completa com Spark, num ambiente com Java 17 ou 21 (os que funcionaram aqui), antes de pedir o commit de módulos e testes novos. A CI continua sendo a prova final (S05-05), e a prova em Delta no Databricks continua separada.

### S05-12 Sprint fechada com o placar real e os abertos levados pelo diálogo do Jira

- **Contexto:** 14/12, fechamento da Sprint 5.
- **O que aconteceu:** a Sprint 5 terminou em 11/12, mas o Bruno só a fechou em 14/12, às 15:24, porque na sexta não conseguiu trabalhar. O placar foi de 2 de 7 histórias (RECON-36 e RECON-37) e 7 de 18 pontos. As 5 histórias abertas foram para a Sprint 6 pelo diálogo de fechamento do Jira, com a caixa de criar retrospectiva desmarcada, porque a página já existia no Confluence. A RECON-74 foi depois movida da Sprint 6 para a Sprint 7, e o histórico dela mantém a Sprint 5.
- **Por que funcionou:** fato: o histórico do Jira registra qual história terminou em qual sprint, com o placar real.
- **O que fazemos agora:** fechar a sprint com o placar real, mesmo abaixo do esperado, e tratar o que sobrou no replanejamento (RECON-76), e não no fechamento.
