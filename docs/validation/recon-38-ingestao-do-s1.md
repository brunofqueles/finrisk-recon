# RECON-38: ingestão do S1 (streaming) até a Silver

Registro do teste feito em 15/12/2026 (RECON-38). A tarefa `ingest_s1` do job `recon-pipeline-dev` lê os arquivos JSON Lines do S1 (eventos do gateway, 24 por dia) do Volume `s1_gateway` em streaming, com `Trigger.AvailableNow` e checkpoint (ADR-0005), grava o texto cru de cada linha na Bronze e acrescenta à Silver os eventos tipados e classificados. É o mesmo caminho do S2 e do S3 (RECON-37), generalizado para JSON e para streaming em `src/recon/pipeline/`. A lógica nasceu e foi validada passo a passo em dois notebooks (`notebooks/bronze/s1_bronze.ipynb` e `notebooks/silver/s1_silver.ipynb`) e foi portada para os módulos, onde a tarefa a usa e o CI a testa.

## Resultado

- **Funciona no `dev` (serverless), depois de uma correção.** A primeira execução do job falhou na `ingest_s1` (achado 1). Com a correção, o job rodou mais 4 vezes. A coluna "Bronze" e a "Silver" mostram o que a tarefa imprimiu:

| Execução | `reference_date` | Situação das tabelas do S1 | Bronze | Silver | Job inteiro (6 tarefas) |
|---|---|---|---|---|---|
| 1 | 2026-12-04 | 3 dias (01 a 03/12) carregados pelos notebooks | não impresso; 20.000 gravadas (conta da execução 2) | não gravou | falhou na `ingest_s1`; as outras 5 tarefas passaram |
| 2 | 2026-12-04 | Bronze com o dia 04; Silver sem ele | 0 | 20.000 | `TERMINATED SUCCESS`, tempo não registrado |
| 3 | 2026-12-05 | 4 dias carregados | 20.000 | 20.000 | `TERMINATED SUCCESS`, 1 min 11 s |
| 4 | 2026-12-05 | 5 dias carregados | 0 | 0 | `TERMINATED SUCCESS`, 1 min 2 s |
| 5 | 2026-12-05 | **sem as tabelas, sem a view e sem o Volume `ops.checkpoints`** | 100.000 | 100.000 | `TERMINATED SUCCESS`, 1 min 13 s |

- A execução 2 mostra o que a 1 deixou. Conta minha: a Silver ganhou 20.000 linhas e a Bronze 0, então as linhas do dia 04 já estavam na Bronze; o stream da execução 1 terminou e gravou, e a falha veio depois dele, antes da Silver. Repetir o mesmo dia completou a Silver sem duplicar nada.
- A execução 3 mostra a Bronze e a Silver crescendo na mesma execução, só com o dia novo: a Silver enxerga o que o stream acabou de gravar, e o `foreachBatch` roda no serverless.
- A execução 4 mostra a idempotência dentro do job: o gerador reescreveu os 24 arquivos do dia (mesmo conteúdo, data de modificação nova) e o stream não os leu de novo.
- A execução 5 é a partida a frio, só pelo job: o DDL do módulo cria as tabelas e a view no Delta; a `init_landing` recria o schema `ops` e o Volume `checkpoints` (sem ele o stream não teria onde gravar o checkpoint; a `init_landing` é a única tarefa que o cria); o stream parte sem checkpoint e lê os 120 arquivos de uma vez.
- **A Silver reconstruída de uma vez é igual à construída dia a dia.** A consulta de conferência (seção "Evidências") deu o mesmo resultado depois das execuções 4 e 5, inclusive uma soma de hashes do conteúdo estável da Silver (`impressao`): 100.000 linhas, 120 arquivos, 5 dias, todos `ORIGINAL` na revisão 1, 100.000 linhas na view `_current`.
- Cada dia tem 20.000 eventos (10.000 transações, dois eventos cada) em 24 arquivos.
- **290 testes passam** (72 novos: 71 em 3 arquivos novos e 1 em `test_init_landing`; dois arquivos de teste anteriores foram ajustados, `test_init_landing` e `test_s4_sources`). Eles rodaram numa execução minha fora do CI (Spark 4.2.0, Java 21, Python 3.13, `ruff` 0.17.6 sem avisos); o resultado do CI está no Pull Request.

## O que foi testado

1. No Databricks (`dev`, serverless), pelo job: `bundle validate`, `bundle deploy` e `bundle run` nas 5 execuções da tabela acima, mais a consulta de conferência duas vezes.
2. No Databricks, por notebook, passo a passo, com os arquivos reais de 01 a 03/12 (72 arquivos, 60.000 eventos):
   - Bronze: texto cru e identidade estável de cada linha; 60.000 linhas gravadas; segunda execução sem gravar nada; checkpoint apagado e nova execução sem gravar nada (o anti-join por `source_record_id` segura).
   - Silver: 13 linhas ruins de propósito (todas detectadas); tabela por dia e por arquivo sem problemas (3 dias, 24 arquivos, sequências 1 a 24); nomes de arquivo válidos e inválidos; hashes (60.000 grãos distintos, 30.000 transações, 2 eventos por transação, 9 verificações de chave); classificação com dados reais (60.000 `ORIGINAL`) e 8 casos em memória; criação da tabela (26 colunas); planejamento em rodadas em memória (9 linhas, todas como esperado); primeira gravação (60.000) e segunda (0); uma só execução da Silver, tudo `ORIGINAL` na revisão 1; histórico do Delta com `CREATE TABLE` e um `WRITE` de 60.000; 72 arquivos com a mesma contagem na Bronze e na Silver; view `_current` com 60.000.
3. No CI e na execução fora dele, com Spark local (catálogo `spark_catalog`, tabelas Parquet):
   - Bronze em streaming: mantém cada linha JSON como texto cru com o nome do arquivo; lê só `s1_*.json`; segunda execução lê e grava nada; arquivo novo depois do checkpoint grava só as linhas dele (2, 1 e 0); checkpoint perdido não duplica; linhas idênticas no mesmo arquivo ganham ocorrências e identificadores diferentes; a mesma linha em dois arquivos tem duas identidades; a função do `foreachBatch` serializada funciona sem o pacote `recon` do outro lado (achado 2).
   - Silver, interpretação: tipos do evento; número JSON ou texto dão o mesmo valor; 16 linhas inválidas parametrizadas (sem `event_id`, sem `merchant_id`, campo vazio, campo que falta, `null` no JSON, tipo de evento e produto fora do domínio, valor com 3 casas ou não numérico, hora sem `Z` ou impossível, sequência não numérica, parcelas com decimal, texto que não é JSON, JSON cortado, linha vazia) e 4 nomes de arquivo fora do padrão.
   - Silver, chaves e classificação: `transaction_key` e grão conforme o modelo; hashes independentes do fuso da sessão; ordem de entrega e os casos de `ORIGINAL`, `REPETICAO` e `CONFLITO`.
   - Tarefa completa: partida a frio, segunda execução sem gravar nada, segunda execução depois de perder o checkpoint, arquivo novo, repetição, conflito, arquivo atrasado que passa na frente na ordem de entrega, evento de autorização e de captura como dois registros de uma transação, linha inválida (a Silver para e a Bronze guarda o texto cru), cada valor na coluna do seu nome (o `insertInto` casa colunas por posição) e os arquivos que o gerador de fato escreve.
4. Sem Spark: o layout do S1 confere com o que o gerador escreve; nomes de tabela, Volume e checkpoint; ordem das colunas da Silver; grão e conteúdo; validações do `Source`; o DDL só tem comandos repetíveis e não cria Volumes; a `init_landing` cria o schema `ops` e o Volume `checkpoints` depois dos Volumes do landing.
5. A sintaxe do DDL e da consulta de conferência passa no `sqlglot` (dialeto Databricks); a semântica foi confirmada no Databricks.

## Decisões e premissas

| Ponto | Escolha | Situação |
|---|---|---|
| Leitura do S1 | `readStream` no formato `text` com `pathGlobFilter` `s1_*.json`, `Trigger.AvailableNow`, checkpoint em `/Volumes/<catálogo>/ops/checkpoints/s1_bronze` e `foreachBatch` que grava só o que ainda não está na tabela | Conforme o ADR-0005 e o ADR-0003. Sem Auto Loader |
| Bronze | Texto cru da linha JSON mais 7 colunas de identidade e controle (8 colunas no total) | Conforme o ADR-0002 |
| Nome da tabela da Bronze | `bronze.s1_gateway_events` (campo `bronze_name` do `Source`); a Silver é `silver.s1_events` | Convenção diferente da do S2 e S3, em que os dois nomes coincidem |
| Interpretação do JSON | `get_json_object` por campo; `null` e texto vazio viram nulo; campo obrigatório nulo para a tarefa com o motivo | A quarentena é da C2 (RECON-44) |
| Hora do evento | Só `AAAA-MM-DDTHH:MM:SSZ`, em UTC. Entra nos hashes como segundos desde 1970 (`cast("long")`), para não depender do fuso da sessão | A sessão do Databricks está em UTC; o teste cobre outro fuso |
| `transaction_key` | `sha2` de 256 bits de `merchant_id`, `nsu` e `authorization_code` unidos por `|` | Conforme o modelo (RN-01) |
| Grão e conteúdo | Grão (`transaction_key`, `event_type`, `event_seq`); conteúdo (`amount`, `event_time`, `product`, `brand`, `installments`); o `event_id` fica fora dos dois | Conforme o modelo de dados |
| Subtipos | Só `ORIGINAL` e `DUPLICATE` (`REPETICAO` e `CONFLITO`) | Decisão de 15/12/2026: todo duplicado de conteúdo igual é `REPETICAO`; separar `REENTREGA` fica para a RECON-49 (C7). O mesmo `event_id` com o mesmo conteúdo em arquivo posterior hoje é `REPETICAO` (há um teste que fixa isso) |
| Ordem de entrega | `reference_date`, `file_sequence`, `source_file`, `occurrence_no`, `source_record_id` | **Lacuna do modelo, decisão 1.4**, a mesma da RECON-36 e da 37: a Bronze não guarda a posição da linha no arquivo |
| `silver.file_registry` | Fora desta história, como na RECON-37 | O S1 não tem rodapé; a conferência por arquivo foi a contagem de linhas (achado 6) |
| Ordem de execução | A Bronze é gravada antes da Silver | Uma linha inválida para a Silver, mas o texto cru fica guardado |
| Tarefa no job | `ingest_s1` depende de `generate_debit` e roda em paralelo com `ingest_s4` e `ingest_s2_s3` (no máximo 3 tarefas de ingestão juntas) | Sem notebook novo (ADR-0008) |
| Checkpoint | A `init_landing` cria o schema `ops` e o Volume `checkpoints`, os mesmos nomes que o notebook da Bronze criou à mão | Conforme o ADR-0005 |

## Achados

1. **O serverless não aceita `REFRESH TABLE`.** A primeira versão do `ingest_stream` chamava `spark.catalog.refreshTable` depois do stream, por causa dos testes locais (achado 3), e a execução 1 falhou com `NOT_SUPPORTED_WITH_SERVERLESS`. O CI não podia ver isso: ele usa Spark local, não o serverless. A chamada saiu do módulo. Com Delta ela não faz falta: o notebook da Bronze já contava as linhas depois do stream, na mesma sessão do serverless, sem ela, e as execuções 3 e 5 mostram a Silver enxergando a Bronze.
2. **No Spark Connect, a função do `foreachBatch` roda num processo Python do servidor que não tem a pasta `src`.** O `run_task.py` acrescenta `src` ao `sys.path` só no cliente. Num Spark Connect local, a função falhou com `ModuleNotFoundError: No module named 'recon'`. A correção registra os módulos `bronze` e `sources` para o `cloudpickle` embutido no PySpark gravá-los por valor dentro da função (`register_pickle_by_value`), e um teste desserializa a função num `python -I` sem o pacote `recon`. No serverless o `foreachBatch` funcionou com o registro (execuções 3 e 5). **Não testei no serverless sem o registro**: ele fica porque, sem ele, o Spark Connect local falha.
3. **Num Spark local, com tabela Parquet, a sessão principal não enxerga o que o stream gravou na sessão dele** (o Parquet não tem log de transações e a lista de arquivos fica em cache). Os testes locais usam a configuração `spark.sql.filesourceTableRelationCacheSize=0`; sem ela o teste de "arquivo novo depois do checkpoint" volta a falhar, o que mostra que a causa é essa.
4. **Os dados gerados são pobres.** Cada transação tem exatamente dois eventos, `AUTHORIZED` e `CAPTURED`, com `event_seq` 1, produto `DEBIT` e `installments` 1. Nenhum dado real exercitou cancelamento, estorno, outro produto ou sequência maior que 1; isso só foi testado com linhas de teste.
5. **Texto depois do objeto JSON é aceito.** Num Spark local, `get_json_object` lê `{"a":"1"}}` e `{"a":"1"} lixo` como se estivessem corretos; um JSON cortado no meio dá campo nulo e é recusado pelos campos obrigatórios. Não testei o texto sobrando no Databricks. Também no Spark local, um número escrito como `1.50` no JSON volta como `1.5`, o que não muda o valor (a coluna é `DECIMAL(18,2)`); o gerador escreve o valor como texto.
6. **Não há rodapé para conferir.** O S1 não tem `T`, e sem a `file_registry` nada confere se um arquivo veio inteiro ou se um dos 24 do dia faltou. O que foi conferido foi a contagem por arquivo entre a Bronze e a Silver nos notebooks (72 arquivos, 60.000 linhas nas duas, 0 diferenças). A completude é da C1 (RECON-43) ou da G2 (RECON-54).
7. **Valor positivo e lista de bandeiras não são validados.** `amount > 0` e a lista de `brand` são da G1 (RECON-53); a Silver só confere formato e, para `event_type` e `product`, o domínio.
8. O job inteiro leva de 1 min 2 s a 1 min 13 s no `dev` com as 6 tarefas, inclusive na partida a frio com 100.000 linhas. Não medi o tempo por tarefa nem o número de micro-lotes do stream.
9. Os dois notebooks foram commitados pelo diálogo de Git do Databricks e chegaram à branch. Não verifiquei com qual credencial isso foi feito.

## O que não foi testado

- Cancelamento, estorno, produto de crédito, parcelas e `event_seq` maior que 1 com dados reais (o gerador não os emite).
- `REENTREGA` e `ARQUIVO_REPETIDO` (RECON-49 e `file_registry`).
- Linhas idênticas no mesmo arquivo (`occurrence_no` maior que 1) no Databricks; nos dados gerados não há nenhuma. Só nos testes com Spark local.
- Mudança de classificação em tabela **Delta** com dados (arquivo atrasado ou repetido chegando depois), no Databricks; só em Parquet local e em memória nos notebooks.
- Linha inválida derrubando a tarefa dentro do job no Databricks (testada por notebook e no CI).
- Arquivo reescrito com o mesmo nome e conteúdo diferente (o stream conta o caminho: o mesmo conteúdo, como o gerador faz, foi provado na execução 4).
- Dia sem nenhum arquivo do S1, e um dia com arquivos faltando.
- Duas execuções ao mesmo tempo.
- Mudar as colunas de uma tabela já criada: o `IF NOT EXISTS` não aplica a mudança.
- Volume maior: um arquivo do S1 tem em média cerca de 830 linhas (20.000 eventos em 24 arquivos) e a maior carga foi de 100.000 linhas.
- Auto Loader (`cloudFiles`).
- A execução como service principal da CI e os targets `qa` e `prod` (P1, RECON-60).
- A aparência dos notebooks no GitHub.

## Evidências

Saída da tarefa `ingest_s1` na execução 5 (as 2 últimas linhas; antes delas a tarefa imprime os 5 comandos do DDL, 2 schemas, 2 tabelas e 1 view, todos repetíveis):

```
s1_events: 100000 linha(s) nova(s) na Bronze
s1_events: 100000 linha(s) gravada(s) na Silver
```

Na execução 2 as duas linhas dizem 0 e 20000, na 3 dizem 20000 e 20000, e na 4 dizem 0 e 0. A execução 1 imprimiu só os comandos do DDL e falhou em seguida com a mensagem `[NOT_SUPPORTED_WITH_SERVERLESS] REFRESH TABLE is not supported on serverless compute`.

Consulta de conferência, depois das execuções 4 e 5 (mesmo resultado nas duas):

```sql
SELECT
  (SELECT COUNT(*) FROM recon_dev.bronze.s1_gateway_events) AS bronze_linhas,
  (SELECT COUNT(DISTINCT source_file) FROM recon_dev.bronze.s1_gateway_events) AS bronze_arquivos,
  COUNT(*) AS silver_linhas,
  COUNT(DISTINCT source_record_id) AS silver_ids,
  COUNT(DISTINCT reference_date) AS silver_dias,
  SUM(CASE WHEN record_role = 'ORIGINAL' THEN 1 ELSE 0 END) AS originais,
  MAX(record_rev) AS maior_rev,
  (SELECT COUNT(*) FROM recon_dev.silver.s1_events_current) AS atuais,
  SUM(
    pmod(
      xxhash64(
        source_record_id, transaction_key, content_hash, record_role, record_rev,
        reference_date, file_sequence
      ),
      1000003
    )
  ) AS impressao
FROM recon_dev.silver.s1_events
```

| bronze_linhas | bronze_arquivos | silver_linhas | silver_ids | silver_dias | originais | maior_rev | atuais | impressao |
|---|---|---|---|---|---|---|---|---|
| 100000 | 120 | 100000 | 100000 | 5 | 100000 | 1 | 100000 | 50019605315 |

A `impressao` soma, por linha, um hash dos identificadores, da chave, do hash de conteúdo (que cobre valor, hora, produto, bandeira e parcelas), do papel, da revisão, da data e da sequência do arquivo. Ela não cobre as colunas de controle de execução, que mudam a cada carga.

## Como repetir e manter

Na raiz do repositório, com o perfil do CLI do usuário dono dos catálogos (nada de `--debug`):

```powershell
databricks bundle validate --target dev --profile finrisk-free
databricks bundle deploy --target dev --profile finrisk-free
databricks bundle run --target dev --profile finrisk-free --params reference_date=2026-12-05 recon_pipeline
```

Para repetir a carga do zero, **só no `dev`**, apague antes a view, as duas tabelas do S1 e o Volume de checkpoints (os arquivos do landing ficam; o job recria tudo, inclusive o schema `ops`):

```sql
DROP VIEW IF EXISTS recon_dev.silver.s1_events_current;
DROP TABLE IF EXISTS recon_dev.silver.s1_events;
DROP TABLE IF EXISTS recon_dev.bronze.s1_gateway_events;
DROP VOLUME IF EXISTS recon_dev.ops.checkpoints;
DROP SCHEMA IF EXISTS recon_dev.ops;
```

O `DROP SCHEMA` sem `CASCADE` falha se o `ops` tiver outro objeto; quando o schema `ops` ganhar a tabela de execuções, tire esse comando ou apague só o Volume. Apagar só o checkpoint, sem apagar as tabelas, faz o stream reler todos os arquivos e a Bronze não duplica.

A tarefa imprime quantas linhas entraram na Bronze e na Silver. O `Output:` da CLI sai vazio nas tarefas de notebook; as linhas aparecem na tela da execução, na tarefa `ingest_s1`.

Para testar sem o Databricks: `pip install -r requirements-dev.txt` e `pytest`. Os testes com Spark precisam de Java 17 ou mais e, sem ele, são pulados fora do CI.

## Riscos

- O notebook e o módulo têm a mesma lógica escrita duas vezes. Se um mudar, o outro não muda sozinho; o módulo é a versão que roda no job e que o CI testa.
- O CI testa com tabelas Parquet e Spark local, não com Delta no serverless. Isso já custou uma execução com falha (achado 1), e o que depender do serverless só se prova no Databricks.
- O registro por valor do `cloudpickle` usa o `cloudpickle` embutido no PySpark. Uma versão nova do runtime pode mudar esse comportamento; o teste que desserializa a função sem o pacote `recon` cobre só o ambiente local.
- Sem a `file_registry`, um arquivo truncado, repetido por inteiro ou ausente passa sem aviso.
- O gerador só produz dois eventos por transação, sem falhas. Conciliar o que ele gera não prova que a Silver trata cancelamento, estorno, repetição ou arquivo atrasado com dados reais.
- Com mais dias, o custo da reavaliação dos grupos tocados cresce e não foi medido (modelo, seção 10).

## Referências

- [`modelo-de-dados.md`](../architecture/modelo-de-dados.md): decisões 1.2, 1.3 e 1.4; seção 3 (hash); seções 5.1, 5.2 e 5.3; seção 10.
- [ADR-0002](../architecture/adr/0002-medallion-bronze-silver-gold.md), [ADR-0003](../architecture/adr/0003-idempotencia-silver-gold.md), [ADR-0004](../architecture/adr/0004-pyspark-dataframe-api.md), [ADR-0005](../architecture/adr/0005-streaming-trigger-availablenow.md) e [ADR-0008](../architecture/adr/0008-empacotamento-do-codigo.md).
- [Registro da RECON-37](recon-37-ingestao-do-s2-e-s3.md): o caminho que esta história generaliza para JSON e streaming.
- [Registro da RECON-36](recon-36-ingestao-do-s4.md): a primeira ingestão e o desenho da identidade estável das linhas.
- [Parte 2 da RECON-35](recon-35-gerador-de-debito.md): o gerador e o layout dos arquivos do S1 que a `ingest_s1` lê.
