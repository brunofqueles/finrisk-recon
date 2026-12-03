# RECON-35 (parte 1): empacotamento do código e primeiro bundle

Registro do teste feito em 03/12/2026 (RECON-35, PR 1). Prova na prática o que o [ADR-0008](../architecture/adr/0008-empacotamento-do-codigo.md) decidiu lendo a documentação: o código de `src/recon/` chega a um job serverless como arquivo-fonte sincronizado pelo bundle e é importado por `sys.path`. É o primeiro `databricks.yml` e o primeiro job do projeto, em `dev`, com um notebook de entrada e uma tarefa que cria as estruturas vazias do `landing` e do `ground_truth`. **Não há gerador nem dados nesta parte**: o gerador é o PR 2 da mesma história.

## Resultado

- **Funciona.** As lacunas 1 a 4 que o ADR-0008 deixou em aberto foram provadas; a 5 não foi testada (seção "Achados").
- O job `recon-pipeline-dev` rodou duas vezes, as duas com sucesso: 37 s (tela do run) e 25 s (horários da CLI).
- A tarefa `init_landing` criou no `recon_dev`, como o usuário que a executou, os schemas `landing` e `ground_truth`, os 4 Volumes (`s1_gateway`, `s2_liquidacao`, `s3_extrato`, `s4_cadastros`) e a tabela `ground_truth.injected_failures`, vazia, com as 17 colunas e os tipos do modelo de dados (seção 7.2). A segunda execução não recriou nada.
- Ambiente observado no serverless: Python 3.12.3 e Spark 4.2.0. Versão da CLI que fez o deploy: 1.26.0.

## O que foi testado

1. `databricks bundle validate`, `bundle deploy` e `bundle run` no target `dev`, com o perfil U2M do usuário dono dos catálogos.
2. Importar `recon` dentro de uma tarefa `notebook_task`, sem `environments` nem biblioteca de tarefa.
3. Resolver `${workspace.file_path}` e `{{job.parameters.reference_date}}` dentro de `base_parameters`.
4. Passar o parâmetro do job por `--params` e deixar o valor padrão (vazio) valer.
5. O que o deploy envia com a raiz do bundle na raiz do repositório.
6. A idempotência da `init_landing`: segunda execução e conferência das datas de criação.
7. Os testes unitários (19) e o lint (ruff) rodando sem o Databricks, como no CI.

## Configuração que funcionou

| Arquivo | Papel |
|---|---|
| `databricks.yml` | bundle `finrisk-recon`; variável `catalog`; só o target `dev` (`mode: development`, `catalog = recon_dev`); `include: resources/*.yml` |
| `resources/recon_pipeline.job.yml` | job `recon-pipeline-${bundle.target}`, parâmetro `reference_date` (padrão vazio) e duas tarefas, `smoke` e `init_landing` (a segunda depende da primeira) |
| `notebooks/run_task.py` | único notebook; lê os widgets `task_name`, `catalog`, `code_path` e `reference_date`, acrescenta `code_path` ao `sys.path` e chama `recon.runner.run_task` |
| `src/recon/runner.py` | aceita só nomes no formato `[a-z][a-z0-9_]*` para tarefa e catálogo (entram em `importlib` e em SQL), importa `recon.tasks.<tarefa>` e chama `run(spark, contexto)` |
| `src/recon/tasks/smoke.py` | imprime de onde `recon` foi importado e o que o notebook recebeu; não grava nada |
| `src/recon/tasks/init_landing.py` | DDL com `IF NOT EXISTS`: `landing`, 4 Volumes, `ground_truth` e `injected_failures` |
| `pyproject.toml` | `per-file-ignores` do ruff para `notebooks/*`: F821 (`spark` e `dbutils` são globais do Databricks) e E402 (o `import` vem depois do `sys.path`) |

Cada tarefa do job passa por `base_parameters`: `task_name`, `catalog: ${var.catalog}`, `code_path: ${workspace.file_path}/src` e `reference_date: "{{job.parameters.reference_date}}"`. Refinamento do ADR-0008: o notebook chama `recon.runner.run_task`, e este chama `recon.tasks.<tarefa>.run`, em vez de o notebook chamar a tarefa direto. A validação dos nomes fica fora do notebook e testável no CI.

## Achados

As lacunas são as da seção "Em aberto" do ADR-0008.

| Lacuna | Resultado | Evidência |
|---|---|---|
| 1. `import recon` a partir de `/Workspace/...` em job serverless | **Funciona** | o `smoke` imprimiu `recon importado de: /Workspace/Users/<usuário>/.bundle/finrisk-recon/dev/files/src/recon/__init__.py` |
| 2. `${workspace.file_path}` dentro de `base_parameters` | **Resolve** | o `code_path` virou o caminho real; o import só funciona com ele certo |
| 3. Parâmetro de job chegando ao notebook como widget | **Chega**, nos dois caminhos testados | com `--params reference_date=2026-12-01` o `smoke` imprimiu `'2026-12-01'`; sem `--params` imprimiu `''` |
| 4. O que o deploy envia | **O repositório inteiro, menos o que o `.gitignore` exclui** | 50 arquivos no `deployment.json`, a mesma lista de `git ls-files -co --exclude-standard`; nenhum `.git`, `.databricks`, `__pycache__` nem `.pyc`, embora exista um `__pycache__` local. Só 4 itens são notebooks (`is_notebook: true`): os 3 dos spikes e `notebooks/run_task.py`; nenhum módulo de `src/recon/` |
| 5. Como o código importado por `sys.path` chega aos executores | **Não testado** | só importa se algum código rodar em UDF |

Outros achados:

- O `bundle validate` aceitou `default: ""` no parâmetro do job e o caminho `../notebooks/run_task.py`, relativo ao arquivo de recursos.
- A CLI 1.26.0 não imprime "Deployment complete!" no fim do deploy; imprime `Created jobs.recon_pipeline`, `Files: 50 uploaded` e `Resources: 1 created`.
- O `bundle run` espera o fim, imprime a URL da execução e o estado, e o campo `Output:` sai vazio para as tarefas de notebook. O que o `smoke` imprime com `print` aparece na tela da execução, na tarefa.
- Em `mode: development`, o job ganha o prefixo `[dev <usuário>]` e roda como o usuário que fez o deploy. A tela o marca como gerenciado pelo bundle.
- Quem executa a DDL é o dono dos objetos. Aqui foi o usuário dono dos catálogos, e ele é dono de tudo o que a `init_landing` criou. É o ponto 3 da H2, para o caso em que não é o SP.
- O `.databricks/` tem um `.gitignore` com `*`, e o Git o ignora sem mudar o `.gitignore` do repositório.

## O que não foi testado

- A lacuna 5 do ADR-0008 (código via `sys.path` nos executores).
- Se o parâmetro do job chegaria ao notebook sem estar em `base_parameters` (widget automático).
- A execução do job como o SP da CI. Os pontos 1, 2, 4, 5 e 6 da H2 seguem abertos: criar tabelas pelo SP, se o dono dos catálogos enxerga e apaga o que o SP cria, negar um schema específico, herança de privilégios e usar compute como o SP.
- Escrever arquivos nos Volumes a partir do job (PR 2).
- Deploy pelo GitHub Actions com o código do projeto e os targets `qa` e `prod` (P1, RECON-60).
- Duas execuções da `init_landing` ao mesmo tempo.
- Mudar as colunas de `injected_failures`: o `IF NOT EXISTS` não aplica a mudança.
- `bundle destroy` deste bundle, e se ele deixaria os schemas e Volumes (criados por SQL, não pelo bundle).
- O tamanho e o tempo do envio quando `docs/`, `tests/` e `spikes/` crescerem.
- **Comentários de coluna:** a `injected_failures` foi criada sem eles (`comment` nulo). Ficam para a D1 (dicionário de dados, RECON-62), decisão do autor em 03/12/2026.

## Evidências

Saída do `smoke`, primeira execução (com `--params`) e segunda (sem):

```
recon importado de: /Workspace/Users/<usuário>/.bundle/finrisk-recon/dev/files/src/recon/__init__.py
python: 3.12.3
spark: 4.2.0
catalog: 'recon_dev'
reference_date: '2026-12-01'      (segunda execução: reference_date: '')
```

Objetos do `recon_dev` depois das duas execuções (horários em UTC; a primeira execução foi às 19:00 e a segunda às 19:08):

| Tipo | Nome | Dono | `created` |
|---|---|---|---|
| schema | `landing` | usuário que executou | 19:00:05 |
| volume | `landing.s1_gateway` | usuário que executou | 19:00:06 |
| volume | `landing.s2_liquidacao` | usuário que executou | 19:00:07 |
| volume | `landing.s3_extrato` | usuário que executou | 19:00:08 |
| volume | `landing.s4_cadastros` | usuário que executou | 19:00:08 |
| schema | `ground_truth` | usuário que executou | 19:00:09 |
| table | `ground_truth.injected_failures` | usuário que executou | 19:00:14 |

Nenhum `created` nem `last_altered` tem hora das 19:08, então a segunda execução não recriou nem alterou nada (a conferência é de metadados: não há dados na tabela para comparar). O `DESCRIBE TABLE` devolveu as 17 colunas do modelo, na mesma ordem e com os mesmos tipos.

## Como repetir e manter

Na raiz do repositório, com o perfil do CLI do usuário dono dos catálogos (nada de `--debug`):

```powershell
databricks bundle validate --target dev --profile finrisk-free
databricks bundle deploy --target dev --profile finrisk-free
databricks bundle run --target dev --profile finrisk-free --params reference_date=2026-12-01 recon_pipeline
```

Para conferir os objetos, no SQL Editor:

```sql
SELECT 'schema' AS tipo, schema_name AS nome, schema_owner AS dono
FROM recon_dev.information_schema.schemata
UNION ALL
SELECT 'volume', concat(volume_schema, '.', volume_name), volume_owner
FROM recon_dev.information_schema.volumes
UNION ALL
SELECT 'table', concat(table_schema, '.', table_name), table_owner
FROM recon_dev.information_schema.tables
WHERE table_schema <> 'information_schema'
ORDER BY 1, 2
```

Cada história que acrescenta uma tarefa cria um módulo em `src/recon/tasks/` com a função `run(spark, contexto)` e uma tarefa no `resources/recon_pipeline.job.yml`, sem notebook novo.

## Riscos

- A raiz do bundle é a raiz do repositório, então `docs/`, `tests/` e `spikes/` sobem a cada deploy. Com 50 arquivos não houve problema; o tamanho não foi medido.
- O job é gerenciado pelo bundle: o que for editado na tela do Databricks deve ser refeito no YAML.
- A `init_landing` não migra colunas. Mudar `injected_failures` exige um passo de migração ou recriar a tabela, enquanto ela estiver vazia.

## Referências

- [ADR-0008](../architecture/adr/0008-empacotamento-do-codigo.md), seção "Em aberto".
- [`modelo-de-dados.md`](../architecture/modelo-de-dados.md), seção 7.2, e [`arquitetura.md`](../architecture/arquitetura.md) (layout de catálogos, schemas e Volumes).
- [`catalogos-e-privilegios-do-sp.md`](../runbook/catalogos-e-privilegios-do-sp.md): pontos 1 a 6 da H2.
- Documentação lida em 03/12/2026: [comandos do bundle na CLI](https://docs.databricks.com/aws/en/dev-tools/cli/bundle-commands), que traz `--params` mas não diz o que o `bundle run` imprime; [parâmetros de job](https://docs.databricks.com/aws/en/jobs/parameters) e [configurações do bundle](https://docs.databricks.com/aws/en/dev-tools/bundles/settings), que não mostram a sintaxe da referência dinâmica, o efeito de `mode: development` nem o que o `sync` envia por padrão. Esses pontos foram resolvidos por teste.
