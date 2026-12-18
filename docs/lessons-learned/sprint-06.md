# Lições aprendidas: Sprint 6 (14 a 18/12/2026)

Registro feito na rotina de 18/12/2026 (RECON-67), no último dia da sprint. Os fatos vêm dos registros em `docs/validation/`, dos comentários do Jira e do Git; o que não foi conferido sai marcado como suposição. O modelo e as regras de escrita estão em `README.md`. As lições S06-01 e S06-02 datam da semana da Sprint 5 e não estavam no registro daquela sprint (`sprint-05.md`).

## O que deu errado

### S06-01 Afirmei que nenhuma história cobria a injeção de falhas sem ler as histórias de cenário

- **Contexto:** 10/12, semana da Sprint 5.
- **O que aconteceu:** o assistente afirmou que nenhuma história do Jira cobria a injeção de falhas no dado simulado, sem ter lido o texto das histórias de cenário. A injeção já estava prevista dentro de cada história de cenário (C0 a C10), como diz a S05-07. O que de fato não existia era uma história para rodar o job todos os dias, que virou a RECON-81 (R2).
- **Causa:** fato: a afirmação de que algo não está coberto veio antes da leitura das histórias, o mesmo padrão da S03-03 (abrir a fonte antes de afirmar).
- **O que fazemos agora:** antes de dizer que o backlog não cobre algo, buscar no Jira pelo épico e ler a descrição das histórias. Dizer que algo não existe também é uma afirmação que precisa de fonte.

### S06-02 A conta de margem do R1 não descontou o feriado de 25/01

- **Contexto:** planejamento do R1, fechado em 14/12 (RECON-76).
- **O que aconteceu:** o dia 25/01/2027 (feriado de São Paulo, confirmado pelo Bruno em 14/12) entrou como dia de trabalho numa conta de margem do R1. A conta foi refeita no replanejamento de 14/12: de 14/12 a 29/01 são 130 h nominais, sem 25/01 (a semana de 25 a 29/01 tem 20 h). O calendário do gerador (RECON-35) já tratava 25/01 como dia não útil.
- **Causa:** fato: o dia entrou na conta de planejamento, e o calendário do gerador já o excluía. Suposição: a conta de margem partiu de dias de semana sem consultar nenhum dos calendários; não reconstituí como a conta foi feita.
- **O que fazemos agora:** montar a capacidade de cada sprint dia a dia, com os feriados e as pausas informados pelo Bruno (S04-01: premissa de calendário só com fonte), e conferir a lista de dias de cada sprint no Charter antes de calcular a margem.

### S06-03 Mudar sprint, data ou estimativa deixou menções antigas em documentos

- **Contexto:** 14 a 18/12, depois do replanejamento (RECON-76) e dos merges de documentação.
- **O que aconteceu:** quatro textos ficaram com o estado anterior. (1) Ao mover a RECON-74 da Sprint 5 para a Sprint 7, a D-05 do Charter ainda citava a sprint antiga; o Charter 2.3.1 (PR #36) corrigiu. (2) O README do repositório ainda trazia o R1 em 15/01 enquanto o Charter dizia 29/01; foi achado em 16/12, ao escrever as premissas da F5, e corrigido na PR #39. (3) O título da RECON-76 no Jira ainda dizia "(18/12)" em 16/12, depois que a revalidação foi antecipada para 14/12. (4) Em 16/12 a página da retrospectiva da Sprint 4 no Confluence ainda tinha um bullet "Em aberto" desatualizado; não conferi depois dessa data.
- **Causa:** fato: cada mudança foi aplicada onde foi decidida, e os outros lugares que citam a mesma informação foram achados depois, por acaso. Suposição: não há uma lista de onde cada data e cada sprint aparecem.
- **O que fazemos agora:** depois de mudar a sprint, a data ou a estimativa de uma história, procurar a menção antiga no repositório, no espelho do Charter, nas páginas do Confluence e nos títulos do Jira (`grep` e busca no Confluence). Depois do merge de uma PR de documento, reler a página do Confluence que a cita. O retrato de uma retrospectiva fica como foi escrito, de propósito (a retrospectiva da Sprint 5 mantém o estado de 14/12).

### S06-04 A ferramenta de edição do Confluence falhou cinco vezes seguidas na Home

- **Contexto:** 14/12, atualização da Home do espaço FINRISK.
- **O que aconteceu:** a edição da Home pela ferramenta do Atlassian falhou 5 vezes com o mesmo `internal_error`. O Bruno acabou editando a página à mão.
- **Causa:** fato: o erro foi o mesmo nas cinco tentativas; a causa não foi descoberta. Suposição: a página tem cartões de link inline, que podem não ser aceitos pela edição (não testado).
- **O que fazemos agora:** depois de 2 ou 3 falhas com o mesmo erro, parar e entregar ao Bruno o texto pronto para colar, em vez de insistir. Para a Home, tentar uma vez; se falhar, passar o texto.

### S06-05 Horas informadas sem dizer o que contam

- **Contexto:** fechamento de histórias na Sprint 6 (RECON-76 e RECON-66).
- **O que aconteceu:** uma resposta de horas ("3h") era tempo de relógio, e não tempo de trabalho no projeto, e o dia misturava duas histórias. Havia também tempo de dias anteriores que podia estar fora das contas. A divisão foi pedida e fechou em Real 2h00 na RECON-76 e Real 1h20 na RECON-66 (o tempo de 10/12 da RECON-66 já estava dentro).
- **Causa:** fato: um número de horas sozinho não diz se é tempo de relógio, se divide histórias nem se inclui dias anteriores. A S05-03 trata de outro caso (com um Parcial já postado: soma ou total?).
- **O que fazemos agora:** ao pedir as horas, perguntar o que o número conta: tempo de trabalho no projeto, divisão entre histórias e se o trabalho de dias anteriores já está lançado. Não somar nem dividir por conta própria.

### S06-06 A pergunta de horas trazia um número de referência e o Bruno repetiu um quase igual

- **Contexto:** 15/12, fechamento da F4 (RECON-38).
- **O que aconteceu:** a pergunta de horas trazia uma referência de relógio (2h51). O Bruno respondeu 2h50. O assistente teve de perguntar se o número era o total da história, e não uma confirmação da referência. O comentário final registrou Real 2h50.
- **Causa:** fato: a resposta ficou a um minuto da referência. Suposição: a referência serviu de âncora; não dá para saber se o Bruno chegou ao número por conta própria.
- **O que fazemos agora:** não pôr na pergunta de horas nenhum número ou horário de referência. Pedir o número exato, sem arredondar, e dizer que "ok" sem número não vale.

### S06-07 O ambiente local não mostra o que o Databricks mostra

- **Contexto:** 15/12 (F4, RECON-38) e 16/12 (F5, RECON-39).
- **O que aconteceu:** duas vezes, algo que os testes locais aprovaram falhou ou ficou errado só no Databricks. Na F4, a chamada `refreshTable` passou nos 288 testes (Spark local, tabelas Parquet) e falhou na primeira execução do job com `NOT_SUPPORTED_WITH_SERVERLESS`; o assistente tinha justificado a chamada com "com Delta não muda nada", sem verificar. Na F5, o `history(1)` do Delta leria o commit errado quando o Databricks insere `OPTIMIZE` entre os `MERGE` (versões 4 e 6 da tabela de itens); só o `DESCRIBE HISTORY` no Databricks mostrou isso, e o `latest_merge_metrics` passou a pegar o `MERGE` de maior versão. Esse caso foi provado só por teste, não forçado no Databricks. A F6 registra o mesmo limite: o CI usa Spark local com Parquet e não prova o Delta.
- **Causa:** fato: o CI e a execução local usam Spark local com Parquet; o job roda em serverless com Delta. A lacuna já estava nos riscos da F3.
- **O que fazemos agora:** em cada história, listar o que o ambiente local não consegue provar (serverless, Delta, comandos do Databricks) e provar isso no Databricks cedo, antes de depender do resultado. Não justificar uma chamada por "com Delta funciona" sem rodar no serverless. O que ficou só em teste fica registrado como não provado.

### S06-08 Previ a saída de comandos sem reler a fonte

- **Contexto:** 15/12 (F4), 16/12 (F5) e 18/12 (F6).
- **O que aconteceu:** o assistente previu que o `bundle deploy` imprimiria "Deployment complete!" na F4 e de novo na F5, embora uma nota operacional da F1 já dissesse que a CLI 1.26.0 não imprime essa linha. A saída real é `Updated jobs.recon_pipeline` e `Resources: 0 created, 1 changed`. Em 18/12, antes do commit da F6, o assistente previu 12 arquivos `M` e 4 `A` no `git status`; vieram 11 `M` e 5 `A`, porque o registro de validação novo também era `A`.
- **Causa:** fato: nas previsões, a fonte (a nota operacional da F1, a lista de arquivos da história) estava disponível e não foi relida.
- **O que fazemos agora:** antes de prever a saída de um comando, reler a saída real da última vez ou contar a partir da lista de arquivos, e marcar a previsão como "esperado, não conferido". A S04-03 já pede testar a saída da ferramenta antes de afirmar o que ela imprime.

### S06-09 Previsão errada na célula `# 12.2` do notebook do S1

- **Contexto:** 15/12, F4 (RECON-38), notebook `s1_bronze`.
- **O que aconteceu:** o assistente previu que `file_sequence` seria nulo para o arquivo `s1_20261301_000001.json`. O valor real é 1; só a data é nula.
- **Causa:** fato: a previsão estava errada. Suposição: a previsão foi escrita sem rodar o trecho que extrai a sequência do nome do arquivo.
- **O que fazemos agora:** conferir uma previsão de saída contra o código de extração (ou rodá-lo no Spark local) antes de enviá-la, e marcá-la como esperada. A previsão que o Databricks contradisse vira a saída esperada corrigida na célula.

### S06-10 Erro de tela ao trocar de branch na Git folder

- **Contexto:** 15/12, F4 (RECON-38), troca de branch na Git folder do Databricks.
- **O que aconteceu:** a tela mostrou o erro `cannot find node with id` ao trocar de branch. O diálogo recarregado mostrou a branch, o commit e a ausência de mudanças esperados: o erro era só da tela.
- **Causa:** fato: o estado real da Git folder era o esperado, e a mensagem de erro não dizia isso. Suposição: o erro vem da atualização da tela depois da troca (não investigado).
- **O que fazemos agora:** diante de um erro de tela ao trocar de branch ou dar Pull, recarregar o diálogo e conferir a branch, o commit e as mudanças antes de concluir que deu certo ou errado.

### S06-11 Blocos de código repetidos ou misturados ao texto

- **Contexto:** 15 e 16/12, F4 e F5.
- **O que aconteceu:** em 15/12 o assistente mandou o mesmo bloco de SQL em duas mensagens seguidas, e o Bruno perguntou qual rodar. Em 16/12, comandos do PowerShell misturados ao texto atrapalharam a colagem, e o Bruno pediu que cada comando ficasse sozinho em seu bloco, com a saída esperada fora do bloco.
- **Causa:** fato: duas mensagens do mesmo passo traziam o mesmo bloco, e um bloco de PowerShell trazia mais de um comando junto com o texto.
- **O que fazemos agora:** dar cada bloco de código uma só vez por passo. No PowerShell, um comando por bloco `powershell`, completo e pronto para colar, com a saída esperada fora do bloco.

### S06-12 Um comando do `git` na VM deixou um `.git/index.lock`

- **Contexto:** 16/12, F5 (RECON-39).
- **O que aconteceu:** um `git update-index` rodado na VM do assistente deixou um `.git/index.lock` vazio na cópia de trabalho do Bruno, que bloquearia o `git` dele. O assistente renomeou o arquivo para `.git/index.lock.vm-stale`, que ficou na pasta (apagá-lo é opcional e inofensivo).
- **Causa:** fato: a pasta compartilhada da VM é a própria cópia de trabalho do Bruno, e um comando que escreve no índice deixou o lock.
- **O que fazemos agora:** na VM, só `git --no-optional-locks` para leitura. Comandos que escrevem (`add`, `commit`, `pull`) são do Bruno, no PowerShell.

### S06-13 O `pytest` em segundo plano morre quando a chamada da ferramenta termina

- **Contexto:** 16/12, F5 (RECON-39).
- **O que aconteceu:** o `pytest` rodado em segundo plano morreu quando a chamada da ferramenta terminou.
- **Causa:** fato: processos deixados em segundo plano não sobrevivem ao fim da chamada.
- **O que fazemos agora:** rodar a suíte completa (cerca de 8 minutos) em primeiro plano, com `timeout` de no máximo 590 s. A suíte passou a 399 testes na F6.

### S06-14 Linhas de "não verificado" ficaram desatualizadas depois que a F4 provou o ponto

- **Contexto:** 15 a 18/12, F4 (RECON-38) e RECON-82.
- **O que aconteceu:** a F4 provou, em 15/12, que o `foreachBatch` roda no serverless (`docs/validation/recon-38-ingestao-do-s1.md`). A ADR-0003, a ADR-0005 e a lista "Não verificado" do `modelo-de-dados.md` (escrita em 30/11, antes das histórias de ingestão) ainda diziam que isso não estava verificado. O README foi corrigido na PR #39 (16/12). As demais linhas foram corrigidas em 18/12 na RECON-82 (1 ponto, Real 0h40, PR #41): três arquivos, cinco linhas. O `txnAppId`/`txnVersion` continua sem teste e sem uso no código; isso ficou escrito.
- **Causa:** fato: a F4 registrou a prova no próprio registro de validação e não revisou as linhas de outros documentos que diziam o contrário. Suposição: sem uma lista de "onde isto aparece como não verificado", só uma releitura geral acharia as linhas.
- **O que fazemos agora:** quando uma história prova algo que um documento dá como "não verificado", procurar essa linha (`grep` pelo termo) e corrigi-la na mesma PR. Em aberto: os itens 1 a 3 da lista "Não verificado" da §10 do modelo foram provados em parte nas F2 a F4 e seguem como estavam; reescrevê-los item a item ficou fora da RECON-82.

## O que deu certo

### S06-15 Um Spark Connect local achou o problema do `foreachBatch` antes do job

- **Contexto:** 15/12, F4 (RECON-38).
- **O que aconteceu:** a função do `foreachBatch` roda num processo Python do servidor, que não tem a pasta `src` (o `run_task.py` acrescenta `src` ao `sys.path` só no cliente). Num Spark Connect local, a função falhou com `ModuleNotFoundError: No module named 'recon'`, antes de ir para o serverless. A correção registra os módulos `bronze` e `sources` no `cloudpickle` embutido no PySpark (`register_pickle_by_value`), e um teste desserializa a função num `python -I` sem o pacote `recon`.
- **Por que funcionou:** fato: o Spark Connect local reproduz o ponto que o Spark local clássico não mostra, o código rodando fora do cliente. Suposição: o teste cobre só o ambiente local; uma versão nova do runtime do Databricks pode mudar o comportamento do `cloudpickle` (registrado no registro da F4).
- **O que fazemos agora:** para código que roda em executores (UDFs, `foreachBatch`), testar num Spark Connect local antes do job. A lacuna 5 do ADR-0008 (código por `sys.path` nos executores) fica registrada como não testada fora desse caso.

### S06-16 Alterações propositais no código foram todas pegas pelos testes

- **Contexto:** 16/12 (F5) e 18/12 (F6).
- **O que aconteceu:** na F5, 7 alterações feitas de propósito no código da Gold (tolerância de atraso 0, `bround` no lugar de `round`, ler qualquer commit do histórico em vez do `MERGE`, entre outras) foram cada uma derrubada por pelo menos um dos 355 testes. Na F6, 8 alterações no runner, no modelo e na gravação (pular o `STARTED`, esconder o erro da tarefa, gravar falha como sucesso, entre outras) foram todas pegas pelos 399 testes.
- **Por que funcionou:** fato: os testes são sensíveis a essas mudanças. Isso não prova que o código funciona no Databricks: o `refreshTable` e o `OPTIMIZE` (S06-07) passaram pelos testes locais e só apareceram no Databricks.
- **O que fazemos agora:** em módulos novos, fazer uma rodada curta de alterações propositais antes do commit, e registrar o número e o tipo no registro de validação. Não tratar o resultado como prova de comportamento no Databricks.

### S06-17 A falha provocada no Databricks revelou a retentativa automática do serverless

- **Contexto:** 18/12, F6 (RECON-40).
- **O que aconteceu:** para provar o caminho de falha da `ops.executions`, a `build_gold` foi rodada sozinha com `reference_date` vazia (`--only build_gold --params reference_date=`). O esperado era uma tentativa (4 linhas, duas tabelas da Gold × `STARTED` e `FINISHED`); vieram duas tentativas sob o mesmo `job_run_id` (8 linhas, com 16 s entre os dois inícios). O YAML do job não tem política de retry. A documentação da Databricks diz que a auto-otimização do serverless refaz tarefas que falham e que vem ligada por padrão, mas não diz quantas vezes; aqui vi uma retentativa.
- **Por que funcionou:** fato: só rodar a falha no Databricks mostrou que a tabela não distingue as tentativas. Os testes locais não teriam mostrado.
- **O que fazemos agora:** o Bruno decidiu (decisão A, 18/12) não mudar a tabela na F6: a limitação ficou documentada (`docs/validation/recon-40-esqueleto-fim-a-fim.md`, achado 1, e §7.1 do modelo de dados) e a coluna de tentativa entra na O1 (RECON-58). Para todo caminho novo de falha ou de telemetria, provocar a falha no Databricks, e não só nos testes. A regra de leitura da SLO-04 para "falha e depois sucesso" continua indefinida.
