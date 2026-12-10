# RECON-37: ingestão do S2 e do S3 (batch) até a Silver

Registro do teste feito em 10/12/2026 (RECON-37). A tarefa `ingest_s2_s3` do job `recon-pipeline-dev` lê os arquivos CSV diários do S2 (liquidação da adquirente) e do S3 (extrato bancário) dos Volumes `s2_liquidacao` e `s3_extrato`, grava o texto cru na Bronze (inclusive o cabeçalho `H` e o rodapé `T`) e acrescenta à Silver os registros de detalhe tipados e classificados. É o mesmo caminho da RECON-36 (S4), generalizado em `src/recon/pipeline/`. A lógica nasceu e foi validada passo a passo em dois notebooks (`notebooks/bronze/s2_s3_bronze.ipynb` e `notebooks/silver/s2_s3_silver.ipynb`) e foi portada para os módulos, onde a tarefa a usa e o CI a testa.

## Resultado

- **Funciona.** Depois de apagar as 4 tabelas e as 2 views do S2 e do S3, o job rodou 3 vezes no `dev`. A tarefa `ingest_s2_s3` gravou o esperado em cada uma:

| Execução | `reference_date` | Situação das tabelas S2 e S3 | Bronze (S2, S3) | Silver (S2, S3) | Job inteiro (5 tarefas) |
|---|---|---|---|---|---|
| 1 | 2026-12-02 | vazias | 10.004 e 204 | 10.000 e 200 | status e tempo não registrados (a saída da tarefa foi conferida) |
| 2 | 2026-12-02 | preenchidas pela execução 1 | 0 e 0 | 0 e 0 | `TERMINATED SUCCESS`, 1 min 2 s |
| 3 | 2026-12-03 | preenchidas pelas execuções 1 e 2 | 10.002 e 202 | 10.000 e 200 | `TERMINATED SUCCESS`, 1 min 12 s |

- A execução 1 mostra que o módulo produz, a partir de tabelas vazias criadas pelo próprio DDL, os mesmos números que os notebooks (10.004 e 204 linhas na Bronze, 10.000 e 200 na Silver).
- A execução 2 mostra a idempotência dentro do job: o mesmo dia, o gerador regravando os mesmos arquivos, nada novo nas tabelas.
- A execução 3 mostra um arquivo de outro dia entrando em tabelas **Delta que já tinham dados**: só as linhas do arquivo novo foram gravadas. Esse era o caminho que a RECON-36 deixou como não testado no Databricks.
- Conferência final das tabelas, por consulta, depois das 3 execuções (seção "Evidências"): em cada arquivo, a contagem e o total do rodapé `T` batem com a Silver; todos os registros são `ORIGINAL` na revisão 1; a view `_current` tem o mesmo número de linhas que a Silver (20.000 no S2 e 400 no S3); cada tabela tem só a versão 0 (`CREATE TABLE`) e uma versão `WRITE` por carga que gravou algo.
- **218 testes passam** (65 novos: 61 em 3 arquivos novos, sendo 25 sem Spark e 36 com Spark local, e 4 casos novos em `test_s4_sources`). Os 40 testes do S4 com Spark passam sem mudança, o que mostra que a generalização manteve o comportamento da RECON-36. Os 218 rodaram numa execução minha fora do CI (Spark 4.2.0, Java 21, Python 3.13); o CI (execução manual na branch) ficou verde, mas o registro dele não traz a contagem de testes.

## O que foi testado

1. No Databricks (`dev`, serverless): `bundle validate`, `bundle deploy` (job atualizado com a tarefa nova) e `bundle run` nas 3 situações da tabela acima, mais a consulta de conferência das tabelas.
2. No Databricks, por notebook, passo a passo, com os arquivos reais de 01/12 e 02/12:
   - Bronze: leitura do texto cru, identidade estável de cada linha, gravação só do que ainda não está na tabela, contagem por arquivo e por tipo de registro (S2: `H`, `I` e `T`; S3: `H`, `E` e `T`).
   - Silver: separação de campos e descarte de `H` e `T`, conversão de tipos, 11 linhas ruins de propósito (todas detectadas, cada uma com o motivo esperado), leitura do nome do arquivo, chaves e hashes (9 verificações, inclusive a `transaction_key` contra um `sha2` calculado à parte), classificação com dados reais e 7 casos em memória, planejamento em 3 rodadas em memória (9 de 9), gravação, views e conferência do rodapé.
3. No CI e na execução fora dele, com Spark local (catálogo `spark_catalog`, tabelas Parquet):
   - Bronze: mantém `H`, os registros e `T` como texto cru; ignora arquivos de outro prefixo; as linhas `H` e `T` de arquivos diferentes não colidem.
   - Silver, interpretação: tipos do item do S2 e do lançamento do S3; `description` opcional no S3; 14 linhas inválidas parametrizadas (campo obrigatório em `I` ou em `A`, líquido diferente de bruto menos taxa, status fora do domínio, data fora do formato, valor com 3 casas, campo a menos, tipo de registro desconhecido, `resend_flag = S`, linha vazia, `payment_reference` ausente, tipo `I` no S3) e nome de arquivo fora do padrão; RN-10 só nos itens, não nos ajustes.
   - Silver, chaves: grão e conteúdo do S2 (o `resend_flag` não entra em nenhum dos dois; outra parcela muda o grão; ajuste com origem herda a `transaction_key`; ajuste sem origem não tem `transaction_key` e usa `PAYMENT:`) e do S3.
   - Tarefa completa: primeira carga, segunda carga sem gravar nada, arquivo novo, repetição, conflito, arquivo atrasado que passa na frente na ordem de entrega, item e ajustes do mesmo pagamento como registros diferentes, `resend_flag` sem efeito na classificação, linha inválida (a Silver para e a Bronze guarda o texto cru das duas fontes), cada valor na coluna do seu nome (o `insertInto` casa colunas por posição) e os arquivos que o gerador de fato escreve (com a contagem do rodapé batendo com a Silver).
4. Sem Spark: o layout de cada fonte confere com o que o gerador escreve (número de campos, significado de cada campo, nomes de arquivo, `H` e `T`); nomes de tabelas e Volumes; ordem das colunas da Silver; grãos; obrigatoriedade condicional; validações do `Source`; o DDL só tem comandos repetíveis, na ordem schemas, tabelas e views, e não toca nos objetos do S4.
5. A sintaxe do DDL passa no `sqlglot` (dialeto Databricks); a semântica foi confirmada no Databricks.

## Decisões e premissas

| Ponto | Escolha | Situação |
|---|---|---|
| Leitura do S2 e do S3 | Em lote, como no S4 (`spark.read.format("text")` com `pathGlobFilter`), identificador estável e anti-join contra o que já está na tabela. Sem Auto Loader | O título da história diz "batch". O Auto Loader não foi testado nesta história |
| `H` e `T` | Ficam só na Bronze. A Silver guarda `I` e `A` (S2) e `E` (S3) | Conforme o modelo, seção 5.2 |
| `silver.file_registry` | **Fora da RECON-37** | **Desvio do modelo**: a seção 10 lista a `file_registry` para a RECON-37. Decisão do autor em 10/12/2026. Consequência na seção "Achados" |
| `transaction_key` | Derivada na Silver, logo depois dos três componentes. Nula quando falta algum componente | Conforme o modelo (RN-01) |
| Ajuste sem transação de origem | Grão com `PAYMENT:` mais o `payment_id`; `transaction_key` nula | Conforme o modelo, seção 5.2 |
| Campos opcionais | O S2 tem campos obrigatórios só em `I` ou só em `A` (por exemplo `merchant_id` em `I`, `adjustment_type` em `A`) | A mensagem de erro diz em que tipo o campo é obrigatório |
| RN-10 | No item, o líquido tem de ser o bruto menos a taxa; senão a tarefa para com `ValueError` | A quarentena é da C2 (RECON-44) |
| `resend_flag` | Lido como `true` ou `false`, que é o que o gerador escreve; fora do grão e do conteúdo; **não muda a classificação** | O modelo cita `S` na fonte e `true` na coluna. O gerador escreve `true` e `false`. A RECON-73 trata o reenvio como `CORRECTION` e alinha as duas pontas |
| Subtipos | Só `ORIGINAL` e `DUPLICATE` (`REPETICAO` e `CONFLITO`) | `ARQUIVO_REPETIDO` e `REENTREGA` dependem da `file_registry` (C1) |
| Ordem de execução | A Bronze das duas fontes é gravada antes da Silver | Uma linha inválida para a Silver, mas o texto cru fica guardado |
| Desempate na ordem de entrega | `source_record_id` | **Lacuna do modelo, decisão 1.4**, a mesma da RECON-36: a Bronze não guarda a posição da linha no arquivo |
| Tarefa no job | `ingest_s2_s3` depende de `generate_debit` e roda em paralelo com `ingest_s4` | Sem notebook novo (ADR-0008) |

A `transaction_key` é o `sha2` de 256 bits de `merchant_id`, `nsu` e `authorization_code` unidos por `|`, com nulo como texto vazio.

## Achados

- **Totais de controle não são conferidos pelo pipeline.** Sem a `file_registry`, a contagem e o total do rodapé (`T`) só foram conferidos por consulta, ao final (seção "Evidências"). Um arquivo truncado entraria na Silver sem aviso. Esta história não entrega o `control_totals_match`; quem o entrega é a C1 (RECON-43) ou a G2 (RECON-54), a definir pelo autor.
- O total do S2 é igual ao do S3 em cada dia (1.082.747,33 em 02/12 e 1.104.620,06 em 03/12). Isso vem de o gerador montar o S3 a partir dos itens do S2; **não é prova de conciliação**.
- O arquivo de 01/12 do S2 e do S3 só tem `H` e `T` (o histórico começa nesse dia): 2 linhas na Bronze e nenhuma na Silver, e o rodapé `T;0;0.00` bate com isso.
- O S2 de 02/12 e o de 03/12 têm 10.000 itens cada; o S3 tem 200 lançamentos por dia (um por lojista).
- O gerador só emite itens `I`, todos `PAID`, com `resend_flag` sempre `false`. **Nenhum dado real exercitou ajuste (`A`) nem reenvio**; esses caminhos só foram testados com linhas de teste.
- O job inteiro leva cerca de 1 minuto no `dev` com as 5 tarefas. Não medi o tempo por tarefa.
- As duas tarefas de ingestão rodam em paralelo e as duas executam o mesmo `CREATE SCHEMA IF NOT EXISTS`. Os schemas já existiam; não testei o que acontece num ambiente sem eles.

## O que não foi testado

- Acrescentar a uma tabela **Delta** com dados com **mudança de classificação** (arquivo atrasado ou repetido chegando depois), no Databricks. A execução 3 provou só um arquivo novo sem mudança de classificação; o caminho com mudança só foi testado em Parquet no Spark local e em memória nos notebooks.
- Ajuste (`A`) e reenvio (`resend_flag = true`) com arquivos reais.
- Linha inválida derrubando a tarefa dentro do job no Databricks (testada por notebook e no CI).
- Um Volume sem nenhum arquivo da fonte (a primeira carga de um ambiente novo antes de o gerador rodar).
- Dia sem arquivo de S2 e S3 (fim de semana ou feriado) e segunda-feira com vários dias para trás.
- Dois arquivos do mesmo dia (sequência 2) no Databricks; só nos testes com Spark local.
- Auto Loader, `COPY INTO`, arquivo substituído com o mesmo nome e conteúdo alterado, e duas execuções ao mesmo tempo.
- Mudar as colunas de uma tabela já criada: o `IF NOT EXISTS` não aplica a mudança.
- Volume maior que o do dev: o maior arquivo tem 10.002 linhas.
- Campos de texto com `;` ou aspas: a separação é um `split` simples por `;`, sem tratamento de aspas de CSV. O gerador recusa valor com `;`; uma fonte real precisaria de leitura de CSV de verdade.
- Preenchimento parcial dos campos de transação num ajuste (por exemplo, só `merchant_id`): a `transaction_key` fica nula e o grão cai em `PAYMENT:`, sem aviso.
- A execução como service principal da CI e os targets `qa` e `prod` (P1, RECON-60).

## Evidências

Saída da tarefa `ingest_s2_s3` na execução 1 (tabelas vazias; as 4 últimas linhas):

```
s2_settlement_lines: 10004 linha(s) nova(s) na Bronze
s3_bank_entries: 204 linha(s) nova(s) na Bronze
s2_settlement_lines: 10000 linha(s) gravada(s) na Silver
s3_bank_entries: 200 linha(s) gravada(s) na Silver
```

Na execução 2 (mesma data), as mesmas 4 linhas dizem `0`. Na execução 3 (arquivos de 03/12), dizem 10002, 202, 10000 e 200. Antes dessas linhas, a tarefa imprime os 8 comandos do DDL (2 schemas, 4 tabelas e 2 views), todos repetíveis.

Silver contra o rodapé `T` de cada arquivo, depois das 3 execuções (`bate` é verdadeiro em todas as linhas; a revisão máxima é 1, o papel é `ORIGINAL` e há uma só execução da Silver por arquivo):

| Arquivo | Rodapé (quantidade, total) | Silver (quantidade, total) |
|---|---|---|
| `s2_20261201_000001.csv` | 0 e 0,00 | 0 e 0,00 |
| `s2_20261202_000001.csv` | 10.000 e 1.082.747,33 | 10.000 e 1.082.747,33 |
| `s2_20261203_000001.csv` | 10.000 e 1.104.620,06 | 10.000 e 1.104.620,06 |
| `s3_20261201_000001.csv` | 0 e 0,00 | 0 e 0,00 |
| `s3_20261202_000001.csv` | 200 e 1.082.747,33 | 200 e 1.082.747,33 |
| `s3_20261203_000001.csv` | 200 e 1.104.620,06 | 200 e 1.104.620,06 |

Estado das tabelas depois das 3 execuções:

| Tabela | Linhas | Histórico do Delta |
|---|---|---|
| `bronze.s2_settlement_lines` | 20.006 | v0 `CREATE TABLE`; v1 `WRITE` 10.004; v2 `WRITE` 10.002 |
| `bronze.s3_bank_entries` | 406 | v0 `CREATE TABLE`; v1 `WRITE` 204; v2 `WRITE` 202 |
| `silver.s2_settlement_lines` | 20.000 (20.000 na view `_current`) | v0 `CREATE TABLE`; v1 `WRITE` 10.000; v2 `WRITE` 10.000 |
| `silver.s3_bank_entries` | 400 (400 na view `_current`) | v0 `CREATE TABLE`; v1 `WRITE` 200; v2 `WRITE` 200 |

As linhas da Bronze são a soma das duas gravações do histórico (cada uma tem `H`, detalhes e `T`); não contei a tabela da Bronze por consulta. A execução 2 não criou versão em nenhuma tabela.

## Como repetir e manter

Na raiz do repositório, com o perfil do CLI do usuário dono dos catálogos (nada de `--debug`):

```powershell
databricks bundle validate --target dev --profile finrisk-free
databricks bundle deploy --target dev --profile finrisk-free
databricks bundle run --target dev --profile finrisk-free --params reference_date=2026-12-02 recon_pipeline
```

Para repetir a carga do zero, **só no `dev`**, apague antes as views e as tabelas do S2 e do S3 (os arquivos do Volume ficam; o job recria tudo):

```sql
DROP VIEW IF EXISTS recon_dev.silver.s2_settlement_lines_current;
DROP VIEW IF EXISTS recon_dev.silver.s3_bank_entries_current;
DROP TABLE IF EXISTS recon_dev.silver.s2_settlement_lines;
DROP TABLE IF EXISTS recon_dev.silver.s3_bank_entries;
DROP TABLE IF EXISTS recon_dev.bronze.s2_settlement_lines;
DROP TABLE IF EXISTS recon_dev.bronze.s3_bank_entries;
```

A tarefa imprime, por fonte, quantas linhas entraram na Bronze e na Silver. O `Output:` da CLI sai vazio nas tarefas de notebook; as linhas aparecem na tela da execução, na tarefa `ingest_s2_s3`.

Para conferir o rodapé, rode no Databricks uma consulta que junta o rodapé `T` da Bronze (as linhas que começam com `T;`) à soma e à contagem da Silver por arquivo.

Para testar sem o Databricks: `pip install -r requirements-dev.txt` e `pytest`. Os testes com Spark precisam de Java 17 ou mais e, sem ele, são pulados fora do CI. O CI não roda em push de branch; para rodar numa branch, use Actions, CI e Run workflow.

## Riscos

- O notebook e o módulo têm a mesma lógica escrita duas vezes. Se um mudar, o outro não muda sozinho; o módulo é a versão que roda no job e que o CI testa.
- O CI testa com tabelas Parquet, não Delta, e com `spark_catalog`, não Unity Catalog. O que depende de Delta ou do Unity Catalog só se prova no Databricks.
- Enquanto a `file_registry` não existir, um arquivo truncado, repetido por inteiro ou com rodapé errado passa sem aviso, e a ausência do arquivo de um dia útil também. As regras de completude dependem dela (modelo, seção 5.3).
- O gerador só produz dados sem falha. Conciliar o que ele gera não prova que a Silver trata ajuste, reenvio ou arquivo atrasado com dados reais.
- Com mais dias, o custo da reavaliação dos grupos tocados (que relê a revisão mais nova dos registros já existentes nesses grupos) cresce e não foi medido (modelo, seção 10).

## Referências

- [`modelo-de-dados.md`](../architecture/modelo-de-dados.md): decisões 1.2, 1.3 e 1.4; seção 3 (hash); seções 5.1, 5.2 e 5.3; seção 10.
- [ADR-0002](../architecture/adr/0002-medallion-bronze-silver-gold.md), [ADR-0003](../architecture/adr/0003-idempotencia-silver-gold.md), [ADR-0004](../architecture/adr/0004-pyspark-dataframe-api.md) e [ADR-0008](../architecture/adr/0008-empacotamento-do-codigo.md).
- [Registro da RECON-36](recon-36-ingestao-do-s4.md): o caminho que esta história generaliza.
- [Parte 2 da RECON-35](recon-35-gerador-de-debito.md): o gerador e o layout dos arquivos do S2 e do S3 que a `ingest_s2_s3` lê.
