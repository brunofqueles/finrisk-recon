# RECON-40: esqueleto fim a fim por job, com `ops.executions` mínima e tags

Registro do teste feito em 18/12/2026 (RECON-40). O job `recon-pipeline-dev` já ligava as 7 tarefas em ordem (RECON-35 a 39). Esta história acrescenta a tabela de execuções (decisão 1.8 do modelo de dados) e as tags: o runner (`src/recon/runner.py`) grava `STARTED` quando uma tarefa de dados começa e `FINISHED` (`SUCCESS` ou `FAILED`) quando termina, com uma linha por tabela de destino da tarefa, em `ops.executions`; a `init_landing` cria a tabela; o job recebe as tags `projeto`, `plataforma` e `ambiente`, e cada tarefa recebe `job_id` e `job_run_id` como parâmetros. Ficam fora: a telemetria completa (duração, linhas e bytes por tabela, O1), a consulta de consumo por tag e a medição do atraso de publicação (E10).

## Resultado

- **Funciona no `dev` (serverless), na primeira execução do job com o código novo.** Foram duas execuções:

| Execução | O que rodou | Resultado |
|---|---|---|
| 1 | job inteiro (7 tarefas), `reference_date` 2026-12-09 | `TERMINATED SUCCESS`, 2 min 58 s; 30 linhas na `ops.executions` |
| 2 | só a `build_gold`, com `reference_date` vazia (falha provocada) | falhou como esperado, 32 s; 8 linhas, de 2 tentativas (achado 1) |

- **Cada tarefa de dados gravou as linhas previstas** (uma por tabela e fase): `generate_debit` 2, `ingest_s4` 12, `ingest_s1` 4, `ingest_s2_s3` 8 e `build_gold` 4. Todas com `STARTED` e `FINISHED SUCCESS` pareados e nenhuma `FAILED`. O total de 30 bate com o que o código declara (conta feita antes da execução).
- **`{{job.id}}` e `{{job.run_id}}` chegam às tarefas como número:** nas 30 linhas da execução 1, os dois campos são numéricos.
- **A `init_landing` criou a tabela**, sem DDL manual. `smoke` e `init_landing` não gravam, como decidido.
- **As três tarefas em paralelo gravaram na mesma tabela Delta sem erro:** `ingest_s4`, `ingest_s1` e `ingest_s2_s3` rodaram sobrepostas (de 13:28:48 a 13:29:39 UTC) e as 24 linhas das três estão lá. É uma execução só: prova que funciona, não que nunca conflita.
- **As tags chegaram ao job:** `projeto=finrisk`, `plataforma=recon` e `ambiente=dev`, lidas com `databricks jobs get` (achado 4 sobre uma quarta tag).
- **O caminho de falha funciona no Databricks:** a execução 2 gravou `FINISHED` com `FAILED` e o texto do erro, depois de um `STARTED`, para as duas tabelas da Gold, sem tocar na Gold (a tarefa recusa a data antes do primeiro comando). Conferido na tabela inteira (38 linhas depois das duas execuções): a `reference_date` ficou nula nas 8 linhas da falha (a coluna é `date`; o editor de SQL mostra `-`), o `status` é nulo só nos 19 `STARTED` e o `error_message` só está preenchido nas 4 linhas `FAILED`.
- **399 testes passam** (44 a mais que antes da F6), numa execução minha fora do CI (Spark 4.2.0, Java 21, Python 3.13, `ruff` 0.17.6 sem avisos). Além disso, 8 alterações propositais no runner, no modelo e na gravação (por exemplo, pular o `STARTED`, esconder o erro da tarefa, gravar falha como sucesso) foram todas pegas pelos testes. O resultado do CI está no Pull Request.

## O que foi testado

1. No Databricks (`dev`, serverless), pelo job: `bundle validate`, `bundle deploy`, `bundle run` das duas execuções acima, a consulta por tarefa na `ops.executions`, a consulta das linhas do `build_gold` e a leitura das tags do job.
2. Na execução fora do CI, com Spark local (catálogo `spark_catalog`, tabelas Parquet):
   - Modelo: as 16 colunas e a ordem do modelo de dados; só as 5 tarefas de dados gravam; as tabelas declaradas por tarefa são as que o DDL da própria tarefa cria; Bronze antes da Silver.
   - Gravação: `STARTED` e `FINISHED` com o mesmo instante para todas as tabelas da tarefa; `FAILED` com o erro truncado em 500 caracteres; linhas acumulando entre chamadas; `reference_date` e ids nulos quando vazios.
   - Runner: ordem `STARTED`, tarefa, `FINISHED`; erro da tarefa gravado e relançado; falha ao gravar `STARTED` impede a tarefa; falha ao gravar `FINISHED` depois de sucesso falha a tarefa; falha ao gravar `FINISHED` depois de erro da tarefa não esconde o erro original; data inválida para antes de gravar.
   - `init_landing` cria a tabela com as colunas do modelo; `build_gold` e `generate_debit` continuam acessíveis pelo runner.
3. A sintaxe das consultas passa no `sqlglot` (dialeto Databricks); a semântica foi confirmada no Databricks.

## Decisões e premissas

- **Quem grava:** o runner, com uma lista de tabelas por tarefa (`src/recon/pipeline/executions_model.py`). As tarefas não sabem que existe telemetria. O tempo por tabela é o tempo da tarefa: o tempo exato por tabela fica para a O1.
- **Quais tarefas gravam:** só as 5 tarefas de dados (`generate_debit`, `ingest_s4`, `ingest_s1`, `ingest_s2_s3`, `build_gold`). Em `generate_debit` e na Gold, `source` é nulo; na geração, `target_table` também.
- **Tags do job:** as mesmas 3 dos catálogos (`projeto`, `plataforma`, `ambiente`, esta vinda do target do bundle).
- **Política quando a própria telemetria falha** (decisão minha, não discutida antes): se o `STARTED` não grava, a tarefa não roda; se o `FINISHED` não grava depois de um sucesso, a tarefa falha; se o `FINISHED` com `FAILED` não grava depois de um erro da tarefa, a falha de gravação só é impressa e o erro original sobe. Só os testes exercitam essa política.
- **Mudança de comportamento:** uma `reference_date` vazia numa tarefa de dados agora grava `STARTED` e depois `FINISHED FAILED` (a tarefa recusa a data vazia). Uma data não vazia e inválida para antes de gravar qualquer coisa.
- **Tabela mínima:** a coluna de tentativa não entra na F6 (achado 1).

## Achados

1. **O serverless refaz sozinho a tarefa que falha, e a tabela não distingue as tentativas.** O YAML não tem política de retry, mas a execução 2 tem duas tentativas do `build_gold` com o mesmo `job_run_id`, 16 s entre os dois inícios (4 + 4 linhas). A documentação da Databricks diz que a auto-otimização do serverless refaz tarefas que falham e que vem ligada por padrão; ela não diz quantas tentativas, e aqui vi uma. Consequência: o mesmo (execução, tarefa, tabela, fase) pode aparecer mais de uma vez, e as linhas só se distinguem pela ordem de `event_ts`. Isso toca no SLO-02 e no SLO-04. Decisão: a coluna de tentativa entra na O1 (RECON-58), que já vai alterar a tabela. A documentação lista `{{task.run_id}}` e `{{task.execution_count}}` como referências disponíveis; **nenhuma foi testada** aqui, e não vi se o `task.run_id` muda a cada tentativa.
2. **A duração pela `ops.executions` fica menor que a do job.** Do primeiro `STARTED` ao último `FINISHED` da execução 1 deu 2 min 16,5 s; o job levou 2 min 58 s (CLI). A diferença é de uns 42 s (conta minha). Suposição minha, não medida: vem de `smoke`, `init_landing` e da partida do serverless, que não gravam. Vale lembrar na definição do SLO-02.
3. **Repetir o dia inteiro já é seguro; falha no meio da tarefa não foi provada.** A repetição do mesmo dia foi exercitada em histórias anteriores (RECON-38, execução 4; RECON-39, execução 4), mas uma retentativa depois de uma falha parcial dentro de uma tarefa não foi.
4. **O job tem uma quarta tag, `dev`, que não está no nosso YAML.** Leitura minha, não verificada: o modo `development` do bundle a acrescenta, com o nome do usuário como valor. O valor não entra neste registro.
5. **O CLI aceita rodar uma tarefa isolada e um parâmetro vazio:** `--only build_gold` com `--params reference_date=`. Foi o jeito de provocar a falha sem tocar nos dados.
6. **A tabela do `dev` guarda a falha provocada.** As 8 linhas da execução 2 ficam na `ops.executions`. Antes de medir SLO-04 no `dev`, apague a tabela (o job a recria).
7. **Os horários da `event_ts` e os do CLI não batem.** A `event_ts` vem do relógio do driver; os horários do CLI, do relógio do PC. Na execução 2, o primeiro `STARTED` (13:36:42 UTC) aparece cerca de 46 s antes do `RUNNING` que o CLI imprimiu (13:37:28 UTC), e o último `FINISHED` (13:37:01 UTC) cerca de 59 s antes do `FAILED` do CLI (13:38:00 UTC). Não sei a causa nem qual relógio está certo. As durações que usei são diferenças dentro de cada fonte; para medir o atraso de publicação (E10), vale checar isso antes.
8. **O CI não prova o Delta.** Ele usa Spark local com tabelas Parquet; a gravação concorrente e o comportamento em Delta só foram provados no Databricks, acima.

## O que não foi testado

- Se as tags chegam em `system.billing` e a consulta de consumo por tag (E10, R2).
- O atraso na publicação do consumo (E10).
- `STARTED` sem `FINISHED` (tarefa morta no meio, por exemplo cancelada): o runner não consegue gravar o `FINISHED` nesse caso, e não provoquei.
- `FAILED` em outra tarefa além da `build_gold`; o caminho é o mesmo do runner.
- A política de falha da própria telemetria no Databricks (só em testes).
- Duas execuções do job ao mesmo tempo.
- Os targets `qa` e `prod` e a execução diária agendada (R2).
- Mudar as colunas da tabela já criada: o `IF NOT EXISTS` não aplica a mudança.

## Evidências

Consulta por tarefa depois da execução 1 (horários em UTC; a janela em segundos é conta minha, do primeiro `STARTED` ao último `FINISHED` da tarefa):

| `task_key` | linhas | `STARTED` | `FINISHED SUCCESS` | `FINISHED FAILED` | tabelas | início | janela |
|---|---|---|---|---|---|---|---|
| `generate_debit` | 2 | 1 | 1 | 0 | 0 | 13:28:22 | 15 s |
| `ingest_s1` | 4 | 2 | 2 | 0 | 2 | 13:28:48 | 51 s |
| `ingest_s4` | 12 | 6 | 6 | 0 | 6 | 13:28:48 | 31 s |
| `ingest_s2_s3` | 8 | 4 | 4 | 0 | 4 | 13:28:53 | 39 s |
| `build_gold` | 4 | 2 | 2 | 0 | 2 | 13:29:47 | 52 s |

Linhas da execução 2 (`build_gold`, `reference_date` vazia). Cada linha da tabela vale para as duas tabelas da Gold, com o mesmo instante:

| Tentativa | Fase | `event_ts` | `status` | `error_message` |
|---|---|---|---|---|
| 1 | `STARTED` | 13:36:42.263 | nulo | nulo |
| 1 | `FINISHED` | 13:36:46.424 | `FAILED` | `ValueError: reference_date inválido (esperado AAAA-MM-DD): ''` |
| 2 | `STARTED` | 13:36:58.619 | nulo | nulo |
| 2 | `FINISHED` | 13:37:01.110 | `FAILED` | `ValueError: reference_date inválido (esperado AAAA-MM-DD): ''` |

Tags do job, lidas com `databricks jobs get` (campo `settings.tags`): `ambiente=dev`, `plataforma=recon`, `projeto=finrisk` e a tag `dev` do achado 4.

## Como repetir e manter

Na raiz do repositório, com o perfil do CLI do usuário dono dos catálogos (nada de `--debug`):

```powershell
databricks bundle validate --target dev --profile finrisk-free
databricks bundle deploy --target dev --profile finrisk-free
databricks bundle run --target dev --profile finrisk-free --params reference_date=AAAA-MM-DD recon_pipeline
```

Troque `AAAA-MM-DD` pela próxima data útil depois da última rodada. As datas de referência rodam **em ordem, sem pular dia útil** (RECON-39, achado 3).

Para conferir o que o job gravou, no SQL editor:

```sql
SELECT task_key, COUNT(*) AS linhas,
  COUNT_IF(phase = 'STARTED') AS started,
  COUNT_IF(phase = 'FINISHED' AND status = 'SUCCESS') AS finished_success,
  COUNT_IF(phase = 'FINISHED' AND status = 'FAILED') AS finished_failed,
  MIN(event_ts) AS inicio, MAX(event_ts) AS fim
FROM recon_dev.ops.executions
GROUP BY task_key
ORDER BY inicio
```

Para provocar uma falha de propósito, só no `dev`, sem tocar nos dados:

```powershell
databricks bundle run --target dev --profile finrisk-free --only build_gold --params reference_date= recon_pipeline
```

Para recomeçar a tabela do zero, só no `dev` (o job a recria vazia):

```sql
DROP TABLE IF EXISTS recon_dev.ops.executions;
```

Se mudar o esquema da tabela (por exemplo, a coluna de tentativa), o `CREATE TABLE IF NOT EXISTS` não aplica a mudança: apague a tabela no `dev`, ou use `ALTER TABLE`.
