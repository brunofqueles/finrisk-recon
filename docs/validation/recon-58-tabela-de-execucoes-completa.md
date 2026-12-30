# RECON-58: tabela de execuções completa (O1)

Registro do teste feito em 30/12/2026 (RECON-58). A F6 (RECON-40) criou a `ops.executions` só com identificação, tempo e status. Esta história a completa, sem mudar o grão (uma linha por tarefa × tabela de destino × fase): cada tarefa de dados passa a devolver o que mediu de cada tabela, e o runner grava no `FINISHED` as contagens, o tempo e o tamanho da tabela. Duas colunas entram no fim da tabela, `attempt` (a tentativa da tarefa nesta execução do job) e `duration_ms`, e a `init_landing` acrescenta as duas à tabela que já existia. Ficam fora: os painéis (O2, RECON-59), a quarentena (C2, RECON-44) e o SLO-01 (ADR-0005).

## Resultado

- **Funciona no `dev` (serverless), na primeira execução do job com o código novo, sobre a tabela da F6 que já existia.** Foram duas execuções:

| Execução | O que rodou | Resultado |
|---|---|---|
| 1 | job inteiro (7 tarefas), `reference_date` 2026-12-10 | `TERMINATED SUCCESS`, 3 min 11 s (tela de execuções do job); 15 linhas `FINISHED SUCCESS`, todas com `attempt` 1 |
| 2 | só a `build_gold`, com `reference_date` vazia (falha provocada) | `FAILED`, cerca de 40 s; 8 linhas, de 2 tentativas (`attempt` 1 e 2) |

- **A migração da tabela existente funcionou.** A `init_landing` acrescentou `attempt` e `duration_ms` à tabela Delta criada na F6, e as linhas novas vieram com as duas preenchidas. As consultas com `attempt IS NOT NULL` devolveram só as duas execuções de hoje, então as linhas anteriores à RECON-58 ficaram com `attempt` nulo (conclusão pela ausência delas, sem contar as linhas antigas uma a uma). O `ALTER TABLE` em si não foi visto na saída da tarefa: a CLI não mostra o que o notebook imprime.
- **As contagens batem com o Delta, que é uma fonte independente.** O `MERGE` da Gold dessa execução leu 100.000 linhas de origem (`numSourceRows`), inseriu 10.000 e atualizou 10.000 (`numOutputRows` 20.000): a `item_reconciliation` gravou `rows_read` 100.000 e `rows_written` 20.000. A operação de acréscimo da `silver.s1_events` teve `numOutputRows` 20.000, o mesmo `rows_written` gravado. Conferi só essas duas tabelas; as outras 13 linhas não foram cruzadas com o histórico do Delta.
- **O `DESCRIBE DETAIL` funciona dentro do job serverless.** Das 15 linhas `FINISHED`, 14 vieram com `table_size_bytes` (a geração, que não grava em tabela, fica nula). O valor da `item_reconciliation` (8.110.772 bytes) é o `numAddedBytes` do `OPTIMIZE` automático que o Delta rodou logo depois do `MERGE` (achado 3).
- **A tentativa é contada na própria tabela, inclusive nas três ingestões que o job dispara em paralelo.** As três leram a tabela para contar a tentativa e ficaram com `attempt` 1, sem erro. Não conferi se elas se sobrepuseram de fato nesta execução, e é uma execução só: prova que funciona, não que nunca conflita.
- **A falha gravou o que foi definido.** Cada tentativa tem seu `STARTED` e seu `FINISHED FAILED`, com o erro inteiro. O `FAILED` traz só a duração desde o começo da tarefa (2.056 ms e 1.542 ms); contagens e tamanho ficam nulos.
- **O SLO-02 e o SLO-04 saem da tabela** (consulta em "Como repetir e manter"):

| Execução | SLO-02 (do primeiro `STARTED` ao último `FINISHED`) | Tarefas com a última tentativa em `SUCCESS` | Maior tentativa | SLO-04 |
|---|---|---|---|---|
| 1 | 147,2 s (meta: até 30 min) | 5 de 5 | 1 | sucesso |
| 2 | 19,8 s | 0 de 1 | 2 | falha |

- **484 testes passam** (52 a mais que antes da RECON-58), numa execução minha fora do CI (Spark 4.2.0, Java 21, Python 3.13, `ruff` 0.17.6 sem avisos). Além disso, 23 alterações propositais no código novo (contagem da tentativa, tempo, tamanho, contagens por etapa, migração e runner) foram todas pegas pelos testes. O resultado do CI está no Pull Request.

## O que foi testado

1. No Databricks (`dev`, serverless), pelo job: `bundle deploy`, `bundle run` das duas execuções acima, a consulta das 15 linhas `FINISHED`, a consulta das 8 linhas da falha, o `DESCRIBE HISTORY` da `gold.item_reconciliation` e da `silver.s1_events` e a consulta do SLO-02 e do SLO-04.
2. Na execução fora do CI, com Spark local (catálogo `spark_catalog`, tabelas Parquet):
   - Modelo: as 18 colunas e a ordem; as 16 primeiras ficam primeiro, para a tabela antiga poder ser estendida; `missing_columns` recusa tabela fora de ordem ou com coluna a mais.
   - Gravação: `FINISHED` com as medidas de cada tabela e o tamanho; geração sem tamanho; `FAILED` só com a duração; falha ao medir o tamanho grava nulo, avisa e não derruba a tarefa; tabela que a tarefa não mediu cai no tempo total, e medida de tabela não declarada é ignorada, as duas com aviso.
   - Tentativa: 1 na primeira, a maior mais 1 nas seguintes, contada por execução e por tarefa; nula sem `job_run_id`, sem ler a tabela; se a leitura falha, nada é gravado e o erro sobe; linhas antigas com `attempt` nulo não atrapalham.
   - Tarefas: as chaves que cada uma devolve são as tabelas que ela declara; contagens da primeira execução, da segunda (que relê os arquivos e grava zero), de uma repetição em arquivo posterior (duplicata) e de um arquivo atrasado que reclassifica uma linha (1 lida, 2 gravadas, 1 duplicata); `rows_written` da Gold é inserido mais atualizado.
   - `init_landing`: migração numa tabela Parquet de 16 colunas (as linhas antigas ficam, as novas entram por posição), tabela completa intocada, tabela com uma das duas colunas só ganha a outra, tabela fora do modelo para a tarefa antes de qualquer `ALTER`.
3. A sintaxe da consulta do SLO foi validada no `sqlglot` (dialeto Databricks); a semântica foi confirmada no Databricks.

## Decisões e premissas

Decisões do Bruno (30/12/2026):

- **`table_size_bytes`:** o tamanho da tabela depois da tarefa (`sizeInBytes` do `DESCRIBE DETAIL`), só em `FINISHED SUCCESS`; não é o que a tarefa gravou.
- **`attempt`:** contado na própria tabela no `STARTED` (1 mais a maior tentativa da mesma `job_run_id` e `task_key`); sem `job_run_id`, nulo. Descartado: `{{task.execution_count}}`, que não foi testado com a nova tentativa automática do serverless.
- **Contagens:** o que cada etapa conta está no modelo de dados (§7.1). `rows_quarantined` fica nula até a RECON-44.
- **Tempo:** coluna `duration_ms` no `FINISHED`; o `STARTED` continua gravado antes da tarefa, então o SLO-02 e o SLO-04 não mudam de base.
- **SLO-04:** a execução conta como sucesso se a última tentativa de cada tarefa terminou em `SUCCESS`; as tentativas anteriores que falharam ficam visíveis em `attempt` maior que 1.

Premissas minhas, mostradas e aprovadas junto com o desenho:

- A medição do tamanho falha para nulo e avisa; a tarefa não falha por causa dela.
- Na Silver, `rows_read` conta só os registros (sem cabeçalho e rodapé), para bater com o que entra na Silver.
- Na Gold, a avaliação é uma só e serve às duas tabelas: o tempo dela entra na `item_reconciliation`.
- No S1, a Bronze fica com `rows_read` nulo: o stream não devolve quantas linhas leu.
- As colunas `attempt` e `duration_ms` mudam o esquema que o critério de aceite 12 supunha fixo; só se acrescenta no fim.

## Achados

1. **Na Bronze, `rows_read` é o total de linhas de todos os arquivos que estão no Volume, não só as novas.** A tarefa lê os arquivos de novo a cada execução e barra o que já entrou pelo `source_record_id`. No S2 foram 90.016 linhas lidas e 10.002 gravadas; no S4, 731, 601 e 201 lidas e zero gravadas. O número cresce a cada dia. Para o volume novo do dia, use `rows_written`.
2. **A duração pela tabela (147,2 s) é menor que a do job (3 min 11 s).** A diferença é de uns 44 s (conta minha); na F6 foi de uns 42 s. Suposição minha, não medida: vem de `smoke`, `init_landing` e da partida do serverless, que não gravam.
3. **O tamanho lido já refletia o `OPTIMIZE` automático, e não sei se isso é garantido.** O Delta roda o `OPTIMIZE` logo depois do commit do `MERGE` (as duas operações estão a cerca de 2,5 s uma da outra no histórico), e o valor que o `DESCRIBE DETAIL` devolveu é o da tabela otimizada. Se a leitura vier antes do `OPTIMIZE`, o tamanho será o anterior. Vi um caso só.
4. **As duas falhas provocadas (F6 e esta) tiveram 2 tentativas.** A segunda começou cerca de 16 s depois do fim da primeira (conta minha: de 20:26:14,4 a 20:26:30,7 UTC). Não sei se o número de tentativas é sempre dois.
5. **O primeiro registro da `event_ts` ficou 46 s antes do `RUNNING` que a CLI imprimiu, como na F6.** Os relógios da `event_ts` e da CLI diferem nas duas execuções com a mesma folga no primeiro registro. Leitura minha, não verificada: pode ser um deslocamento sistemático. Vale checar antes de medir o atraso de publicação (E10).
6. **O login de usuário da CLI expirou de novo** (`invalid_grant`, "Refresh token is invalid"), a terceira vez (RECON-36, RECON-39 e esta). Resolveu com `databricks auth login --profile finrisk-free`.
7. **O custo das contagens extras não foi isolado.** O job levou 3 min 11 s, contra 2 min 58 s na F6, mas com outra data e dados diferentes (dez dias de Gold, não nove): não é comparável.
8. **O `dev` guarda duas falhas provocadas.** As 8 linhas da F6 ficaram com `attempt` nulo, e as consultas com `attempt IS NOT NULL` as ignoram. As 8 desta história têm `attempt` e contam como uma execução em falha no SLO-04 do `dev` (1 de 2). Para medir o SLO-04 de verdade no `dev`, filtre pela data ou apague a tabela (o job a recria).

## O que não foi testado

- **Nova tentativa que recupera** (tentativa 1 com `FAILED` e tentativa 2 com `SUCCESS`) no Databricks. É o caso que a regra do SLO-04 trata de forma especial; só os testes locais o exercitam. A consulta do SLO-04 também não foi rodada sobre ele.
- `STARTED` sem `FINISHED` (tarefa morta no meio, por exemplo cancelada); o runner não consegue gravar o `FINISHED` nesse caso.
- A falha da medição do tamanho no Databricks (só testes): aqui o `DESCRIBE DETAIL` funcionou nas 14 tabelas.
- Se as tarefas imprimiram algum aviso do gravador (medida faltando ou não declarada): a CLI não mostra a saída do notebook. Indício a favor: todas as medidas esperadas vieram preenchidas.
- Cruzar a `ops.executions` com `system.lakeflow` para confirmar falhas duras (O1 ampliada, fora desta história).
- Duas execuções do job ao mesmo tempo; os targets `qa` e `prod`; a execução diária agendada (R2).
- `{{task.run_id}}` e `{{task.execution_count}}`: continuam sem teste, e não são mais necessários.

## Evidências

Linhas `FINISHED` da execução 1 (`reference_date` 2026-12-10). Duração em milissegundos; traço é nulo. A `rows_quarantined` é nula em todas e a `attempt` é 1 em todas.

| `task_key` | Tabela | Duração | Lidas | Gravadas | Duplicadas | Bytes |
|---|---|---|---|---|---|---|
| `build_gold` | `gold.item_reconciliation` | 35.908 | 100.000 | 20.000 | - | 8.110.772 |
| `build_gold` | `gold.payment_reconciliation` | 10.987 | 1.400 | 200 | - | 108.556 |
| `generate_debit` | - | 7.770 | - | - | - | - |
| `ingest_s1` | `bronze.s1_gateway_events` | 36.311 | - | 20.000 | - | 17.281.317 |
| `ingest_s1` | `silver.s1_events` | 18.891 | 20.000 | 20.000 | 0 | 28.028.305 |
| `ingest_s2_s3` | `bronze.s2_settlement_lines` | 8.401 | 90.016 | 10.002 | - | 7.485.237 |
| `ingest_s2_s3` | `bronze.s3_bank_entries` | 5.752 | 1.416 | 202 | - | 136.509 |
| `ingest_s2_s3` | `silver.s2_settlement_lines` | 18.941 | 10.000 | 10.000 | 0 | 12.851.464 |
| `ingest_s2_s3` | `silver.s3_bank_entries` | 10.036 | 200 | 200 | 0 | 200.432 |
| `ingest_s4` | `bronze.s4_calendar` | 2.519 | 731 | 0 | - | 54.763 |
| `ingest_s4` | `bronze.s4_contracts` | 2.414 | 601 | 0 | - | 47.145 |
| `ingest_s4` | `bronze.s4_merchants` | 2.737 | 201 | 0 | - | 19.229 |
| `ingest_s4` | `silver.s4_calendar` | 5.953 | 0 | 0 | 0 | 55.910 |
| `ingest_s4` | `silver.s4_contracts` | 6.605 | 0 | 0 | 0 | 53.710 |
| `ingest_s4` | `silver.s4_merchants` | 6.972 | 0 | 0 | 0 | 28.218 |

A duração da `gold.item_reconciliation` inclui a avaliação que serve às duas tabelas (decisão de projeto). Os 15 destinos batem com o que o código declara.

Linhas da execução 2 (`build_gold`, `reference_date` vazia). Cada linha vale para as duas tabelas da Gold, com o mesmo instante. Horários em UTC.

| `attempt` | Fase | `event_ts` | `status` | Duração (ms) | `error_message` |
|---|---|---|---|---|---|
| 1 | `STARTED` | 20:26:12.355 | nulo | nulo | nulo |
| 1 | `FINISHED` | 20:26:14.411 | `FAILED` | 2.056 | `ValueError: reference_date inválido (esperado AAAA-MM-DD): ''` |
| 2 | `STARTED` | 20:26:30.661 | nulo | nulo | nulo |
| 2 | `FINISHED` | 20:26:32.203 | `FAILED` | 1.542 | `ValueError: reference_date inválido (esperado AAAA-MM-DD): ''` |

## Como repetir e manter

Na raiz do repositório, com o perfil do CLI do usuário dono dos catálogos (nada de `--debug`):

```powershell
databricks bundle deploy --target dev --profile finrisk-free
databricks bundle run --target dev --profile finrisk-free --params reference_date=AAAA-MM-DD recon_pipeline
```

Troque `AAAA-MM-DD` pela próxima data útil depois da última rodada (hoje, 2026-12-10). As datas de referência rodam **em ordem, sem pular dia útil** (RECON-39, achado 3). Para provocar a falha de propósito, só no `dev`:

```powershell
databricks bundle run --target dev --profile finrisk-free --only build_gold --params reference_date= recon_pipeline
```

Para conferir o que o job gravou, no SQL editor:

```sql
SELECT task_key, target_table, status, attempt, duration_ms, rows_read, rows_written, rows_duplicate, rows_quarantined, table_size_bytes
FROM recon_dev.ops.executions
WHERE reference_date = DATE'2026-12-10' AND phase = 'FINISHED'
ORDER BY task_key, target_table
```

SLO-02 (duração da execução) e SLO-04 (a execução conta como sucesso se a última tentativa de cada tarefa terminou em `SUCCESS` em todas as tabelas, sem `STARTED` sem par). `attempt IS NOT NULL` deixa de fora as linhas anteriores à RECON-58. Troque o filtro por uma data para medir um período:

```sql
WITH ultima AS (
  SELECT job_run_id, task_key, MAX(attempt) AS tentativa
  FROM recon_dev.ops.executions
  WHERE attempt IS NOT NULL
  GROUP BY job_run_id, task_key
),
por_tarefa AS (
  SELECT e.job_run_id, e.task_key, u.tentativa,
         COUNT_IF(e.phase = 'STARTED') AS started,
         COUNT_IF(e.phase = 'FINISHED' AND e.status = 'SUCCESS') AS finished_success
  FROM recon_dev.ops.executions e
  JOIN ultima u ON e.job_run_id = u.job_run_id AND e.task_key = u.task_key AND e.attempt = u.tentativa
  GROUP BY e.job_run_id, e.task_key, u.tentativa
),
sucesso AS (
  SELECT job_run_id, COUNT(*) AS tarefas, COUNT_IF(finished_success = started) AS tarefas_ok, MAX(tentativa) AS maior_tentativa
  FROM por_tarefa
  GROUP BY job_run_id
),
tempo AS (
  SELECT job_run_id, MIN(event_ts) AS inicio, MAX(CASE WHEN phase = 'FINISHED' THEN event_ts END) AS fim
  FROM recon_dev.ops.executions
  WHERE attempt IS NOT NULL
  GROUP BY job_run_id
)
SELECT t.inicio,
       ROUND(TIMESTAMPDIFF(MILLISECOND, t.inicio, t.fim) / 1000, 1) AS slo02_segundos,
       s.tarefas, s.tarefas_ok, s.maior_tentativa,
       IF(s.tarefas = s.tarefas_ok, 'SUCESSO', 'FALHA') AS slo04_execucao
FROM tempo t JOIN sucesso s ON t.job_run_id = s.job_run_id
ORDER BY t.inicio
```

Para conferir uma contagem contra o Delta, leia o histórico da tabela (`DESCRIBE HISTORY recon_dev.gold.item_reconciliation LIMIT 3`) e compare com `operationMetrics`. A saída traz o e-mail do usuário e os números do job: não copie essas colunas para documentos do repositório.

Para recomeçar a tabela do zero, só no `dev` (o job a recria com as 18 colunas):

```sql
DROP TABLE IF EXISTS recon_dev.ops.executions;
```

Se mudar o esquema de novo, acrescente a coluna no fim de `EXECUTION_COLUMNS` (`src/recon/pipeline/executions_model.py`): a `init_landing` aplica o `ALTER TABLE ... ADD COLUMNS`. Mudar a ordem ou o nome de uma coluna não é migrável e para a tarefa com erro.
