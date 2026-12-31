# RECON-56: linhagem do Volume à Gold em job (V-08 em job)

Registro da conferência feita em 31/12/2026 (RECON-56). A V-08 (RECON-22) confirmou a linhagem automática do Catalog só com notebook. Esta história confere a linhagem que o job da F6 (`recon-pipeline-dev`) deixa, do Volume até a Gold, no Catalog e na `system.access.table_lineage`. Não rodou nada novo: usa a execução do job de 30/12/2026 (a execução 1 da RECON-58) e as cargas do S4 de 07 e 08/12/2026, que ainda estão na tabela de sistema.

## Resultado

- **O job gera linhagem automática, como o notebook.** Em 30/12/2026, todos os eventos das tabelas do `recon_dev` na `table_lineage` vieram com `entity_type` `JOB`, exceto quatro leituras da `ops.executions` por consulta SQL (`DBSQL_QUERY`). Nenhum `NOTEBOOK` nesse dia. No Catalog, a `gold.item_reconciliation`, com o filtro **Jobs**, mostra um job a montante, e a `bronze.s4_calendar` mostra o job e o notebook `run_task` (o notebook de entrada do job, ADR-0008).
- **O S1, o S2 e o S3 têm a cadeia inteira nos eventos de 30/12:** Volume → Bronze → Silver (tabela) → Silver (view `_current`) → Gold.
- **O S1 (stream com `foreachBatch`) e a Gold (`MERGE`) geram linhagem.** Eram os dois casos em que eu esperava lacuna: o S1 tem os pares Volume → Bronze e Bronze → Silver, e as duas tabelas da Gold aparecem lendo as views da Silver.
- **O S4 está provado em job em duas datas, não numa execução só.** Volume → Bronze → Silver veio da carga de 08/12/2026 (job), e Silver → view → Gold veio da execução de 30/12/2026 (job). Em 30/12 o S4 não tem os dois primeiros pares porque não gravou nada (achado 1).
- **O Catalog e a tabela de sistema mostram o mesmo.** A `gold.item_reconciliation` lista como Upstream as 5 views da Silver que a tabela de sistema aponta como origem, e uma ligação a jusante da `bronze.s4_calendar` mostra como atividade mais recente 08/12/2026, a data dos pares Bronze → Silver.

Cadeia de 30/12/2026, por fonte (todos os eventos `JOB`):

| Trecho | S1 | S2 | S3 | S4 |
|---|---|---|---|---|
| Volume → Bronze | sim | sim | sim | não (sem linha nova) |
| Bronze → Silver | sim | sim | sim | não (sem linha nova) |
| Silver (tabela) → view `_current` | sim | sim | sim | sim (`calendar`, `contracts` e `merchants`; mais `s4_contracts_current` → `s4_contracts_effective`) |
| View → Gold | `item_reconciliation` | as duas | as duas | `s4_calendar_current` nas duas; `s4_contracts_effective` na `item_reconciliation`; `merchants` não é lida pela Gold |

Cargas do S4 (pares com origem e destino preenchidos, só as seis tabelas do S4):

| Data | `entity_type` | Volume → Bronze | Bronze → Silver |
|---|---|---|---|
| 07/12/2026 | `NOTEBOOK` | sim, nas 3 entidades | não aparece |
| 08/12/2026 | `JOB` | sim, nas 3 entidades | sim, nas 3 entidades |
| 08/12/2026 | `NOTEBOOK` | não aparece | sim, nas 3 entidades |

## O que foi testado

1. Na `system.access.table_lineage`, três consultas pelo editor SQL: os pares do `recon_dev` desde 30/12/2026; o histórico, sem filtro de data, dos pares das seis tabelas do S4; e, na `recon_dev.ops.executions`, o `rows_written` das tarefas de ingestão de 30/12. A sintaxe foi validada no `sqlglot` (dialeto Databricks); a semântica foi confirmada no Databricks. As consultas não trazem `entity_id`, `entity_run_id`, `created_by` nem `entity_metadata`.
2. No Catalog, feito pelo Bruno na tela: o grafo de linhagem da `gold.item_reconciliation` (5 views a montante e o painel da tabela), a aba **Lineage** dessa tabela com o filtro **Jobs**, e a aba **Lineage** da `bronze.s4_calendar` com **All assets** e **Jobs**.
3. No código (`bronze.py`, `silver.py`, `ingest_s4.py`, `ddl.py`, `gold.py` e `resources/recon_pipeline.job.yml`): quando cada tarefa grava, quais views a Gold lê e como o job se chama.

## Decisões e premissas

- **Não rodar o job de novo.** Premissa minha, dita ao Bruno antes da conferência no Catalog: a execução de 30/12 e as cargas de 07 e 08/12 já cobrem a prova, e uma nova rodada repetiria o que está na tabela.
- **O que conta como prova na `table_lineage`:** linha com origem e destino preenchidos e `entity_type` `JOB`. Linha com só um dos lados é leitura ou escrita isolada e não prova a ligação.
- **Nenhum print entra no repositório.** As telas do Catalog trazem e-mail do dono e o nome do usuário no prefixo do job em modo dev.

## Achados

1. **O par só aparece quando a tarefa grava.** O código só chama `insertInto` se houver linha nova (`if written:`, em `bronze.py` e em `silver.py`). Em 30/12, a `ops.executions` mostra `rows_written` 0 nas seis tabelas do S4 e valores maiores que zero no S1 e no S2/S3 (por exemplo, 10.002 na Bronze do S2 e 20.000 na do S1); os pares Volume → Bronze e Bronze → Silver da tabela de sistema aparecem só onde houve gravação. A coincidência foi medida; que uma coisa cause a outra é inferência minha, coerente com o código. Consequência para quem for provar linhagem: a execução tem que trazer dado novo, e uma repetição idempotente (RN-11) não deixa o par. A `ops.executions` de 07 e 08/12 não tinha contagens (foram acrescentadas na RECON-58), então não conferi se houve gravação nessas datas.
2. **Tabela como origem e destino dela mesma é a checagem de idempotência.** O código lê a tabela de destino para só gravar o que é novo (`append_new_rows` na Bronze, `load_entity` na Silver). Conferi no código do S4, S2 e S3; não li o código da Silver do S1 para esse fim, embora a auto-ligação também apareça nela.
3. **As ligações tabela → view vêm do DDL, leitura minha.** O `ddl.py` faz `CREATE OR REPLACE VIEW` a cada execução, e as ligações da Silver para as views aparecem em 30/12 mesmo no S4, que não gravou. Não isolei o evento que as gera.
4. **Cada tabela de dados (Bronze, Silver, Gold e `ground_truth`) tem um evento só de escrita, de origem nula, em 30/12, sem explicação testada; a `ops.executions` tem 15.** Coincide com o `CREATE TABLE IF NOT EXISTS` do DDL, mas não testei isso.
5. **O Catalog mostra a última atividade de cada entidade, não quem gravou cada ligação.** A atribuição ao job em 08/12 vem da `system.access`. A tabela de sistema chama os eventos do job de `JOB`, e o Catalog lista, junto com o job, o notebook `run_task` que ele executa.
6. **Em 08/12 há eventos `NOTEBOOK` ao lado dos `JOB`.** Leitura minha, não verificada: são as execuções manuais dos notebooks `s4_bronze` e `s4_silver` das histórias antigas, que o Catalog lista com "3 weeks ago".
7. **A linhagem de 30/12 já estava na tabela na manhã de 31/12.** Não medi o atraso de publicação.

## O que não foi testado

- **Linhagem por coluna gerada por job** (`system.access.column_lineage`). A tabela existe no workspace, mas não foi consultada. A V-08 confirmou a linhagem por coluna só com notebook.
- **Pipelines declarativos.** O projeto não os usa; a V-01 já os registra como não testados.
- **Que as ligações de 30/12 saíram de uma única execução do job.** Não olhei o identificador da execução, que não deve ir para o repositório.
- **Os targets `qa` e `prod`**, a execução agendada (R2) e a linhagem por execução disparada por outro meio que não o `bundle run`.
- **Quem lê a Gold** ("Assets that read data" no Catalog): não abri esse nó.
- **O que o Catalog guarda além de um ano.** A tela estava com o filtro **Last year**. A documentação do Databricks diz que a tabela guarda 395 dias por padrão (não verifiquei no workspace); pela minha conta, as linhas de 07 e 08/12/2026 saem no início de 2028, e este registro guarda o resultado.

## Implicações para o projeto

- O critério 10 do Charter ("documentada e conferida no Catalog") está atendido para jobs, com a ressalva do S4 (duas datas). O texto do Charter e o da V-08 ainda dizem que falta conferir em jobs e pipelines; o ajuste desses textos não é desta história.
- Para provar linhagem de uma tarefa nova, rode o job com dado novo e consulte a `table_lineage` depois; o atraso de publicação não foi medido.

## Como repetir e manter

No Catalog: **Catalog** → `recon_dev` → `gold` → `item_reconciliation` → aba **Lineage**; o filtro **All assets** troca para **Jobs**. No grafo de linhagem, o `+` à esquerda de cada caixa expande o nível anterior.

Na `system.access`, no editor SQL do workspace (fora da Git folder), troque a data pela do dia da execução:

```sql
SELECT
  event_date,
  entity_type,
  source_type,
  COALESCE(source_table_full_name, source_path) AS origem,
  target_type,
  COALESCE(target_table_full_name, target_path) AS destino,
  COUNT(*) AS eventos
FROM system.access.table_lineage
WHERE event_date >= DATE '2026-12-30'
  AND (
    source_table_full_name LIKE 'recon_dev.%'
    OR target_table_full_name LIKE 'recon_dev.%'
    OR source_path LIKE '%recon_dev%'
    OR target_path LIKE '%recon_dev%'
  )
GROUP BY
  event_date,
  entity_type,
  source_type,
  COALESCE(source_table_full_name, source_path),
  target_type,
  COALESCE(target_table_full_name, target_path)
ORDER BY destino, origem
```

Linha com origem e destino preenchidos é uma ligação; só destino é escrita isolada; só origem é leitura isolada. Para saber se a tarefa gravou naquela execução, confira o `rows_written` na `ops.executions`.

Não leve para o repositório as colunas `entity_id`, `entity_run_id`, `created_by` e `entity_metadata`, nem prints do Catalog: trazem IDs de job e de execução e o e-mail do dono.
