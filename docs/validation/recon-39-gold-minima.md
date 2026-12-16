# RECON-39: Gold mínima (valor esperado, CONCILIADO e PENDENTE_LIQUIDACAO)

Registro do teste feito em 16/12/2026 (RECON-39). A tarefa `build_gold` do job `recon-pipeline-dev` lê as views `_current` da Silver do S1, do S2, do S3 e do S4, calcula o valor esperado de cada captura de débito (taxa, líquido e data de liquidação), compara com o S2 e com o crédito do S3 e grava `gold.item_reconciliation` e `gold.payment_reconciliation` por `MERGE` (ADR-0003). Nesta história a Gold só grava dois status: `CONCILIADO` e `PENDENTE_LIQUIDACAO`. Qualquer outro caso interrompe a tarefa antes de gravar. A lógica nasceu e foi validada passo a passo no notebook `notebooks/gold/gold_minima.ipynb` (26 cells numerados) e foi portada para `src/recon/pipeline/gold.py`, onde a tarefa a usa e o CI a testa.

## Resultado

- **Funciona no `dev` (serverless), no notebook e pelo job.** O job rodou 4 vezes sem falha. A coluna "Itens" mostra o que a tarefa imprimiu: avaliados (e o status deles), inseridos e atualizados.

| Execução | `reference_date` | Itens | Pagamentos | Job inteiro (7 tarefas) |
|---|---|---|---|---|
| 1 | 2026-12-06 (domingo) | 60.000 (30.000 `CONCILIADO`, 30.000 `PENDENTE_LIQUIDACAO`); 10.000 inseridos, 0 atualizados | 600 `CONCILIADO`; 0 inseridos, 0 atualizados | `TERMINATED SUCCESS`, 2 min 49 s |
| 2 | 2026-12-07 (segunda) | 70.000 (60.000 / 10.000); 10.000 inseridos, **30.000 atualizados** | 800 `CONCILIADO`; 200 inseridos, 0 atualizados | `TERMINATED SUCCESS`, 2 min 16 s |
| 3 | 2026-12-08 (terça) | 80.000 (70.000 / 10.000); 10.000 inseridos, 10.000 atualizados | 1.000 `CONCILIADO`; 200 inseridos, 0 atualizados | `TERMINATED SUCCESS`, 7 min 3 s |
| 4 | 2026-12-08 (de novo) | 80.000 (70.000 / 10.000); **0 inseridos, 0 atualizados** | 1.000 `CONCILIADO`; **0 inseridos, 0 atualizados** | `TERMINATED SUCCESS`, 1 min 54 s |

Os tempos são a diferença entre os horários que a CLI imprimiu (`RUNNING` e `TERMINATED`); incluem a partida a frio do serverless e as 7 tarefas.

- **A regra de fim de semana funciona no job.** O gerador só cria S2 e S3 em dia útil. As capturas de sexta (04/12), sábado (05/12) e domingo (06/12), 30.000 itens, ficaram `PENDENTE_LIQUIDACAO` até a execução de segunda (07/12), em que o S2 e o S3 chegaram e os 30.000 itens foram atualizados para `CONCILIADO` (execução 2).
- **O job é idempotente.** A execução 4 repetiu a data da 3 e não inseriu nem atualizou nada, nas duas tabelas.
- **O valor esperado bate com o S2 centavo a centavo.** Dos 30.000 itens que tinham S2 (notebook, referência 05/12), nenhum diferiu na taxa, no líquido ou na data de pagamento do que o S2 informou.
- **A Gold confere com a Silver** (notebook, referência 05/12): 50.000 capturas no S1 e 50.000 itens; 600 pagamentos no S2 e 600 na Gold; líquido de 3.291.384,28 no S2, igual à soma do líquido dos pagamentos e à soma dos créditos do S3.
- **A porta de falha para a execução.** Avaliando a referência 10/12 (os itens de 04 e 05/12 passaram do prazo sem S2), `check_handled` parou com `S2_AUSENTE_APOS_PRAZO: 20000` e nada foi gravado.
- **355 testes passam** (65 novos: 48 em `test_gold.py`, 7 em `test_ddl_gold.py` e 10 em `test_build_gold.py`). Rodaram numa execução minha fora do CI (Spark 4.2.0, Java 21, Python 3.13, `ruff` 0.17.6 sem avisos); o resultado do CI está no Pull Request.

## O que foi testado

1. No Databricks (`dev`, serverless), pelo job: `bundle validate`, `bundle deploy` (`Updated jobs.recon_pipeline`, 1 recurso alterado, 27 arquivos enviados) e `bundle run` nas 4 execuções da tabela acima.
2. No Databricks, por notebook, passo a passo, com a Silver real de 01 a 05/12:
   - DDL: 3 comandos repetíveis; `item_reconciliation` com 29 colunas e `payment_reconciliation` com 17, as duas vazias.
   - Leitura: S1 com 100.000 linhas (01 a 05/12), S2 com 30.000 (02 a 04/12), S3 com 600, 600 contratos vigentes e 730 dias de calendário.
   - Dia útil e dia da captura: 7 casos conferidos, com o fuso da sessão em `Etc/UTC`.
   - Capturas: 10.000 por dia, de 01 a 05/12 (inclusive o sábado); `AUTHORIZED` 50.000 e `CAPTURED` 50.000, todos com sequência 1, `DEBIT` e 1 parcela.
   - Valor esperado: 5 dias com 10.000 itens, nenhum sem contrato e nenhum sem data esperada; 04 e 05/12 liquidam em 07/12; conta refeita à mão em 5 itens.
   - Pagamentos (3 datas, 200 pagamentos e 10.000 itens por data, diferença máxima 0,00), itens, avaliação completa (0 casos não tratados) e a porta de falha.
   - Gravação das datas 01 a 05/12, em ordem, e repetição da última: tabela abaixo.
   - Conferência das tabelas: 50.000 itens e 600 pagamentos, uma linha por chave, nenhuma chave nula; histórico do Delta; conferência contra a Silver.
3. No CI e na execução fora dele, com Spark local (tabelas Parquet):
   - Dia útil por contagem no calendário, inclusive número de dias diferente por linha e data fora do calendário; dia UTC da captura em qualquer fuso da sessão.
   - Taxa arredondada de meio para cima como no gerador; contrato vigente no dia da captura (e captura antes do contrato sem contrato); data esperada pelo calendário.
   - Os dois status e os casos de limite: item e S2 conferindo, S2 ainda não chegou, prazo que pula fim de semana, diferença de 1 centavo, créditos somados, pagamento sem crédito ainda no prazo.
   - Cada motivo de caso não tratado e a lista completa com contagens na falha: S2 ausente após o prazo, S2 diferente, pagamento sem crédito após o prazo, crédito diferente, crédito sem pagamento, S2 sem captura, ajuste no S2, evento fora do escopo, sem contrato, contagem em dias corridos, data fora do calendário.
   - Colunas e tipos declarados; `result_hash` que ignora os metadados da execução e muda com o resultado; colunas não preenchidas ficam nulas; chaves únicas.
   - Dados depois da data de referência não são lidos; o que o gerador liquida é `CONCILIADO` e o resto é `PENDENTE_LIQUIDACAO`.
   - A fiação do `MERGE` com um `DeltaTable` de mentira: condição, atualização só quando o hash muda, inserção, leitura das métricas, chaves repetidas recusadas antes de tocar na tabela.
   - A tarefa: cria o DDL, grava itens e depois pagamentos, imprime os números, para antes de qualquer `MERGE` num caso não tratado e recusa `reference_date` inválido sem tocar no Spark.
4. Mutações: 7 mudanças feitas de propósito no código, cada uma derrubada por pelo menos um teste (tolerância de atraso 0; tolerância de valor 0; `bround` no lugar de `round`; `to_date` no lugar do dia UTC; porta de falha sem efeito; ler qualquer commit do histórico em vez do `MERGE`; não pegar a maior versão).
5. A sintaxe do DDL passa no `sqlglot` (dialeto Databricks); a semântica foi confirmada no Databricks.

| Data de referência (notebook) | Itens avaliados | Itens inseridos / atualizados | Pagamentos avaliados | Pagamentos inseridos / atualizados |
|---|---|---|---|---|
| 2026-12-01 | 10.000 (todos pendentes) | 10.000 / 0 | 0 | 0 / 0 |
| 2026-12-02 | 20.000 (10.000 / 10.000) | 10.000 / 10.000 | 200 | 200 / 0 |
| 2026-12-03 | 30.000 (20.000 / 10.000) | 10.000 / 10.000 | 400 | 200 / 0 |
| 2026-12-04 | 40.000 (30.000 / 10.000) | 10.000 / 10.000 | 600 | 200 / 0 |
| 2026-12-05 | 50.000 (30.000 / 20.000) | 10.000 / 0 | 600 | 0 / 0 |
| 2026-12-05 (de novo, duas vezes) | 50.000 (30.000 / 20.000) | 0 / 0 | 600 | 0 / 0 |

## Decisões e premissas

| Ponto | Escolha | Situação |
|---|---|---|
| Leitura | Views `_current` da Silver; as fontes diárias só até a data de referência; contratos e calendário sem filtro | Conforme o ADR-0003 |
| Item | Captura de débito: `CAPTURED`, sequência 1, produto `DEBIT`, 1 parcela. Autorização sem captura não é item | Escopo da F5; o resto é de fatias de cenário |
| Taxa esperada (RN-02) | MDR vezes o bruto, arredondado de meio para cima no centavo; líquido é bruto menos taxa | Igual ao arredondamento do gerador |
| Data esperada (RN-03) | D+N dia útil pelo contrato (`first_settlement_days`), só `day_count` `BUSINESS`; `CALENDAR` é caso não tratado | Premissa |
| Dia da captura | Dia **UTC** do `event_time`, sem horário de corte nem horário de Brasília | **Premissa de 16/12/2026**; está no README e no modelo de dados |
| Fim de semana | A captura é 24x7; o S2 e o S3 só existem em dia útil; sexta, sábado e domingo liquidam na segunda | Premissa; provada no job |
| Tolerância | R$ 0,01 por item e também no pagamento (soma dos créditos contra o líquido do S2) | Decisão de 16/12/2026 (RN-04) |
| Prazo (RN-06) | Pendente até a data esperada mais 1 dia útil; depois disso, caso não tratado | Premissa (D+1 útil da RN-06) |
| Pagamento | Um por `payment_id`; o item herda o status do pagamento; o `payment_status` do S2 é copiado para `s2_payment_status` e não entra na regra | |
| Caso não tratado | Interrompe a tarefa antes de gravar, com os motivos e as contagens | Decisão de 16/12/2026: falhar antes de gravar |
| Gravação | `MERGE` pela chave, atualizando só se o `result_hash` muda; itens e depois pagamentos | Conforme o ADR-0003 |
| Reavaliação | Cada execução reavalia todos os itens com captura até a data de referência | Custo não medido (achado 6) |
| `status_as_of_date` e `status_assigned_at` | São os da avaliação em que o resultado atual apareceu, não os da última execução | Efeito de o `MERGE` só atualizar quando o hash muda |
| Colunas não preenchidas | `duplicate_count`, `delay_business_days`, `trigger_ingested_at` e `break_point` ficam nulas | São de fatias seguintes |
| Tarefa no job | `build_gold` depende de `ingest_s4`, `ingest_s1` e `ingest_s2_s3` | Sem notebook novo (ADR-0008) |

## Achados

1. **Um `MERGE` sem mudança grava um commit vazio.** Visto na prova do `MERGE` (inserção, repetição e atualização numa tabela pequena) e de novo nas tabelas reais: a repetição da referência 05/12 e a origem vazia de 01/12 nos pagamentos geraram versões do Delta com 0 inserido e 0 atualizado. As linhas não mudam, mas o histórico cresce a cada execução.
2. **O histórico traz commits que não são nossos.** No `DESCRIBE HISTORY` dos itens apareceram duas versões `OPTIMIZE` (4 e 6), entre os `MERGE`. O código não chama `OPTIMIZE` em lugar nenhum, então foi o Databricks (não confirmei qual mecanismo). A primeira versão do `merge_into` lia os números do último commit (`history(1)`): um `OPTIMIZE` entre o `MERGE` e a leitura faria a tarefa imprimir 0 inserido e 0 atualizado com o `MERGE` tendo funcionado. Corrigido com `latest_merge_metrics`, que pega o `MERGE` de maior versão entre os últimos 20 commits, e a repetição de 05/12 voltou 0 e 0 também depois da correção. **O caso do `OPTIMIZE` no meio não foi forçado no Databricks**: ele está provado só pelos testes, com linhas de histórico simuladas.
3. **Rodar uma data antiga depois de uma nova reescreve os itens com o status daquela data.** Conta minha, pelo código, **não testada**: a Gold lê só o que tem data de referência até a data pedida, então a referência 01/12 depois da 08/12 avaliaria os itens de 01/12 sem o S2 e voltaria o status deles para `PENDENTE_LIQUIDACAO`. Por isso as datas devem rodar em ordem; a docstring da tarefa avisa.
4. **A execução 3 levou 7 min 3 s, contra 1 min 54 s da repetição com os mesmos dados.** O volume sozinho não explica (a execução 2 atualizou 30.000 itens e levou 2 min 16 s). Não sei a causa: não tenho a duração por tarefa; pode ser fila ou partida a frio do serverless.
5. **O aviso `WindowExpression: No Partition Defined` aparece em toda avaliação e é inofensivo aqui.** A janela sem partição existe só em `add_business_days`, sobre o calendário (730 linhas), que depois vai por `broadcast`; os itens e os pagamentos não entram nela. Lido no código, não medido.
6. **O custo da reavaliação total não foi medido.** O job inteiro com até 80.000 itens levou de 1 min 54 s a 7 min 3 s, mas não sei quanto foi da `build_gold`. A Gold reavalia tudo a cada execução e roda o plano várias vezes (sem `cache`, que o serverless não aceita); no alvo de 100 mil transações por dia isso precisa ser medido (risco já registrado no modelo de dados).
7. **Os dados gerados são perfeitos.** Todo item tem S2 e crédito iguais ao esperado; nenhum dado real exercitou divergência, atraso, órfão, cancelamento ou ajuste. A porta de falha só foi exercitada com a data 10/12, em que o "problema" é o tempo, e com testes em memória.
8. **O CI não prova o `MERGE`.** Ele usa Spark local com tabelas Parquet, sem `DeltaTable`; os testes cobrem a fiação com um objeto de mentira. A prova do `MERGE` é a do Databricks, acima.
9. **O `bundle deploy` não imprime `Deployment complete!`.** Eu tinha previsto essa linha; a CLI imprimiu `Updated jobs.recon_pipeline` e `Resources: 0 created, 1 changed`. A prova do deploy é a saída do `bundle run`.
10. **O login de usuário da CLI expirou** (`invalid_grant`, "Refresh token is invalid") antes do `bundle validate`. É o caso do runbook; resolveu com `databricks auth login --profile finrisk-free`.
11. O notebook `gold_minima.ipynb` foi commitado pelo diálogo de Git do Databricks e chegou à branch sem nenhuma saída gravada, como os da Silver.

## O que não foi testado

- Cancelamento, estorno, produto de crédito, parcelas, captura parcial e ajuste do S2 (registro `A`) com dados reais: o gerador não os emite; só há testes em memória.
- Contrato em dias corridos (`CALENDAR`) e lojista sem contrato vigente com dados reais; só em testes.
- Correção ou reentrega chegando em arquivo posterior à data de referência (limite de `read_inputs`: a versão atual é escolhida antes do filtro de data; tratar correção é de uma fatia de cenário).
- Rodar datas fora de ordem, ou pular um dia útil, no Databricks (achado 3 é conta minha).
- O caso do `OPTIMIZE` entre o `MERGE` e a leitura do histórico (achado 2).
- A conferência da Gold contra a Silver depois das execuções do job (06 a 08/12): foi feita no notebook, com a referência 05/12, mas não repetida depois.
- Duas execuções ao mesmo tempo no mesmo dia.
- Mudar as colunas de uma tabela já criada: o `IF NOT EXISTS` não aplica a mudança.
- Volume maior que 80.000 itens e o tempo da `build_gold` sozinha.
- Horário de corte e conversão para o horário de Brasília (premissa: dia UTC).
- A execução como service principal da CI, os targets `qa` e `prod` e a execução diária agendada (R2).
- A aparência do notebook no GitHub.

## Evidências

Saída da tarefa `build_gold` na execução 2 (07/12), depois do DDL (3 comandos repetíveis) e do aviso de janela sem partição:

```
Data de referência: 2026-12-07
item_reconciliation: 70000 avaliado(s) {'CONCILIADO': 60000, 'PENDENTE_LIQUIDACAO': 10000}
item_reconciliation: 10000 inserido(s), 30000 atualizado(s)
payment_reconciliation: 800 avaliado(s) {'CONCILIADO': 800}
payment_reconciliation: 200 inserido(s), 0 atualizado(s)
```

Na execução 4 (repetição de 08/12) as linhas de inseridos e atualizados dizem 0 e 0 nas duas tabelas.

Histórico do Delta depois das cinco datas e de uma repetição (notebook), com `operationMetrics`:

| Versão | Itens | Inseridas / atualizadas | Pagamentos | Inseridas / atualizadas |
|---|---|---|---|---|
| 0 | `CREATE TABLE` | | `CREATE TABLE` | |
| 1 | `MERGE` | 10.000 / 0 | `MERGE` (origem vazia) | 0 / 0 |
| 2 | `MERGE` | 10.000 / 10.000 | `MERGE` | 200 / 0 |
| 3 | `MERGE` | 10.000 / 10.000 | `MERGE` | 200 / 0 |
| 4 | `OPTIMIZE` | | `MERGE` | 200 / 0 |
| 5 | `MERGE` | 10.000 / 10.000 | `MERGE` | 0 / 0 |
| 6 | `OPTIMIZE` | | `MERGE` (repetição) | 0 / 0 |
| 7 | `MERGE` | 10.000 / 0 | | |
| 8 | `MERGE` (repetição) | 0 / 0 | | |

Conferência da Gold contra a Silver (notebook, referência 05/12):

| Conferência | Silver | Gold | Igual |
|---|---|---|---|
| capturas no S1 e itens na Gold | 50000 | 50000 | sim |
| pagamentos no S2 e pagamentos na Gold | 600 | 600 | sim |
| líquido do S2 e líquido nos pagamentos | 3291384.28 | 3291384.28 | sim |
| líquido do S2 e créditos do S3 | 3291384.28 | 3291384.28 | sim |

## Como repetir e manter

Na raiz do repositório, com o perfil do CLI do usuário dono dos catálogos (nada de `--debug`):

```powershell
databricks bundle validate --target dev --profile finrisk-free
databricks bundle deploy --target dev --profile finrisk-free
databricks bundle run --target dev --profile finrisk-free --params reference_date=2026-12-06 recon_pipeline
```

As datas de referência rodam **em ordem, sem pular dia útil** (achado 3). O S2 e o S3 só existem em dia útil, então a data de um sábado ou domingo só traz o S1.

Para refazer a Gold do zero, **só no `dev`**, apague as duas tabelas (o job as recria vazias) e rode as datas de novo, em ordem a partir de 2026-12-01:

```sql
DROP TABLE IF EXISTS recon_dev.gold.item_reconciliation;
DROP TABLE IF EXISTS recon_dev.gold.payment_reconciliation;
```

O notebook `notebooks/gold/gold_minima.ipynb` repete a prova passo a passo, célula a célula, com a Silver de 01 a 05/12; o cell 23 grava as duas tabelas e o cell 24 repete a última data.
