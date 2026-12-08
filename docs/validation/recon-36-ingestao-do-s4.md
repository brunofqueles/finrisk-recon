# RECON-36: ingestão do S4 (batch) até a Silver

Registro do teste feito em 08/12/2026 (RECON-36). A tarefa `ingest_s4` do job `recon-pipeline-dev` lê os 3 arquivos CSV do S4 (lojistas, contratos e calendário) do Volume `s4_cadastros`, grava o texto cru na Bronze e acrescenta à Silver os registros tipados e classificados. A lógica nasceu e foi validada passo a passo em dois notebooks (`notebooks/bronze/s4_bronze.ipynb` e `notebooks/silver/s4_silver.ipynb`) e foi portada para `src/recon/pipeline/`, onde a tarefa a usa e o CI a testa.

## Resultado

- **Funciona.** O job rodou 3 vezes no `dev`, todas com `TERMINATED SUCCESS`, e a `ingest_s4` gravou o esperado em cada uma:

| Execução | Situação das tabelas S4 | Bronze (lojistas, contratos, calendário) | Silver (lojistas, contratos, calendário) | Job inteiro (4 tarefas) |
|---|---|---|---|---|
| 1 | já preenchidas pelos notebooks | 0, 0, 0 | 0, 0, 0 | 1 min 45 s |
| 2 | vazias (6 tabelas e 4 views apagadas antes) | 201, 601, 731 | 200, 600, 730 | 2 min 5 s |
| 3 | preenchidas pela execução 2 | 0, 0, 0 | 0, 0, 0 | 1 min 11 s |

- A execução 1 mostra que o módulo calcula os mesmos identificadores e as mesmas classificações que os notebooks: nenhuma das 1.533 linhas da Bronze nem dos 1.530 registros da Silver foi considerada nova.
- A execução 3 mostra a idempotência a partir de tabelas vazias, com o `generate_debit` regravando os arquivos do S4 na mesma execução do job. O histórico do Delta confirma: cada tabela só tem as versões 0 (`CREATE TABLE`) e 1 (`WRITE`).
- **153 testes passam no CI**, 75 deles novos (35 sem Spark e 40 com Spark local, Spark 4.2.0). Os 40 testes com Spark são os primeiros do projeto e rodaram na primeira tentativa.
- Os horários da CLI estão no fuso de Brasília. Os tempos do job incluem as 4 tarefas, não só a `ingest_s4`; não medi o tempo por tarefa.

## O que foi testado

1. No Databricks (`dev`, serverless): `bundle validate`, `bundle deploy` e `bundle run` do job com a tarefa nova, nas 3 situações da tabela acima.
2. No Databricks, por notebook, passo a passo: leitura, separação de campos, conversão de tipos, validação com linhas ruins de propósito, leitura do nome do arquivo, chaves e hashes, classificação, planejamento em rodadas de teste em memória, gravação, views e consultas das views com dados de teste em memória. As células de teste não gravaram dados de teste nas tabelas.
3. No CI, com Spark local (catálogo `spark_catalog`, tabelas Parquet):
   - Bronze: mantém todas as linhas, inclusive o cabeçalho; ignora arquivos de outras entidades; linhas idênticas do mesmo arquivo ganham identificadores diferentes; o identificador não depende da execução; só entra o que ainda não está na tabela.
   - Silver, interpretação: tipos, nome do arquivo (data de referência e sequência), caminho aninhado, decimal e campo opcional vazio, booleano, e erro claro (`ValueError`) para campos a mais ou a menos, data inválida ou incompleta, valor fora do domínio, campo obrigatório vazio, campo opcional com tipo errado e nome de arquivo fora do padrão.
   - Silver, classificação: `ORIGINAL`, `DUPLICATE` de subtipo `REPETICAO` e de subtipo `CONFLITO`, arquivo que chega atrasado mas vem antes na ordem de entrega, e o desempate por `source_record_id`.
   - Tarefa completa: primeira carga, segunda carga sem gravar nada, arquivo novo, repetição, conflito, arquivo atrasado, vigência dos contratos (`effective_to`), linha inválida (a Silver para, a Bronze guarda o texto cru das 3 entidades) e os arquivos que o gerador de fato escreve.
4. Sem Spark (rodam em qualquer máquina): o cabeçalho de cada entidade é igual ao que o gerador escreve; grão e conteúdo dividem as colunas sem sobrepor; todo tipo não textual tem um formato para conferir; o DDL tem só comandos repetíveis, na ordem schemas, tabelas e views.
5. A sintaxe do DDL passa no `sqlglot` (dialeto Databricks); a semântica foi confirmada no Databricks.

## Decisões e premissas

| Ponto | Escolha | Situação |
|---|---|---|
| Leitura do S4 | Em lote (`spark.read.format("text")` com `pathGlobFilter`), identificador estável (`source_record_id`) e anti-join contra o que já está na tabela. Sem Auto Loader | Decisão de 08/12/2026. O Auto Loader fica para o S1 (F4); S2 e S3 serão reavaliados |
| Identidade na Bronze | `sha2` de (caminho relativo, hash da linha, ordem entre linhas idênticas), como na decisão 1.3 do modelo | Conforme o modelo |
| Ordem de execução | A Bronze das 3 entidades é gravada antes da Silver | Uma linha inválida para a Silver, mas o texto cru fica guardado |
| Silver só interpreta o que é novo | Antes de converter e validar, descarta as linhas da Bronze cujo identificador já está na Silver | Diferença em relação ao notebook, que relia a Bronze inteira; o resultado é o mesmo (execução 1) |
| Linha inválida | `ValueError` com a contagem e até 5 exemplos; nada vai para quarentena | A quarentena é da C2 (RECON-44) |
| Formato conferido à parte | Data (`AAAA-MM-DD`), inteiro, decimal(9,6) e booleano passam por expressão regular além do `try_cast` | [PREMISSA] O cast do Spark parece aceitar datas incompletas (por exemplo `2026-12`); o teste não isolou o cast, só a conferência do formato |
| Subtipos no S4 | Só `ORIGINAL` e `DUPLICATE` (`REPETICAO` e `CONFLITO`) | O S4 não tem marcador de correção. `ARQUIVO_REPETIDO` e `REENTREGA` dependem do `file_registry` (C1) |
| Desempate na ordem de entrega | `source_record_id` | **Lacuna do modelo, decisão 1.4**: duas linhas de conteúdos diferentes do mesmo arquivo e do mesmo grão empatam em (`reference_date`, `file_sequence`, `source_file`, `occurrence_no`), porque a Bronze não guarda a posição da linha. O desempate é estável, mas arbitrário. Decidir se a Bronze passa a guardar o número da linha é do autor |
| `effective_to` | O `effective_from` da vigência seguinte do mesmo contrato, ou seja, fim exclusivo | O modelo não diz se o fim é inclusivo ou exclusivo. Nos dados atuais nenhum contrato tem segunda vigência, então `effective_to` é nulo em todas as linhas; a lógica foi provada com dados de teste |
| Views | O corpo é SQL com `QUALIFY` dentro do DDL (ADR-0004: DataFrame API, `spark.sql` só no DDL) | O texto foi validado no Databricks e aceito pelo Spark 4.2.0 aberto no CI |

## Achados

- **Item "não verificado" do modelo de dados, seção 10:** o leitor serverless expõe o caminho do arquivo e a data de modificação. O caminho funciona: a Silver leu a data e a sequência do nome de todos os arquivos. A data de modificação foi gravada em todas as linhas da Bronze (201 de 201, 601 de 601 e 731 de 731); não comparei o valor com a data real do arquivo.
- **Reavaliação dos grupos tocados (seção 10, "quem prova: F3, F4, C1 e C9"):** a lógica funciona em rodadas de teste em memória no serverless e com tabelas no Spark local. Não foi provada acrescentando a uma tabela Delta que já tem dados (seção "O que não foi testado").
- O `DESCRIBE HISTORY` das 6 tabelas mostra só as versões 0 e 1 depois das 3 execuções.
- Em `mode: development`, o job fica com o prefixo `[dev <usuário>]`, como na RECON-35.
- O refresh token do login da CLI (U2M) tinha expirado, e o `bundle validate` falhou com `invalid_grant` até refazer o `databricks auth login`.
- O CI passou de 12 a 22 s por execução para 2 min 32 s (92 s só no `pytest`), por causa da instalação do pyspark e dos testes com Spark.

## O que não foi testado

- Acrescentar a uma tabela **Delta** que já tem dados, com mudança de classificação (arquivo atrasado ou repetido chegando depois da primeira carga), no Databricks. Esse caminho só foi testado em Parquet no Spark local e em memória nos notebooks.
- Linha inválida derrubando a tarefa dentro do job no Databricks (testada por notebook e no CI).
- Auto Loader, `COPY INTO` e o S1 em streaming (F4).
- Arquivo substituído com o mesmo nome e conteúdo alterado (decisão 1.3 do modelo).
- Duas execuções ao mesmo tempo.
- Mudar as colunas de uma tabela já criada: o `IF NOT EXISTS` não aplica a mudança.
- Volume maior que o do dev: o maior arquivo tem 731 linhas.
- A execução como service principal da CI e os targets `qa` e `prod` (P1, RECON-60).

## Evidências

Saída da `ingest_s4`, execução 2 (tabelas vazias) e execução 3 (as 6 últimas linhas):

```
merchants: 201 linha(s) nova(s) na Bronze           merchants: 0 linha(s) nova(s) na Bronze
contracts: 601 linha(s) nova(s) na Bronze           contracts: 0 linha(s) nova(s) na Bronze
calendar: 731 linha(s) nova(s) na Bronze            calendar: 0 linha(s) nova(s) na Bronze
merchants: 200 linha(s) gravada(s) na Silver        merchants: 0 linha(s) gravada(s) na Silver
contracts: 600 linha(s) gravada(s) na Silver        contracts: 0 linha(s) gravada(s) na Silver
calendar: 730 linha(s) gravada(s) na Silver         calendar: 0 linha(s) gravada(s) na Silver
```

Estado das tabelas depois das 3 execuções:

| Tabela | Linhas | Observação |
|---|---|---|
| `bronze.s4_merchants`, `s4_contracts`, `s4_calendar` | 201, 601, 731 | todas com data de modificação; 1 execução de ingestão; 1 arquivo por entidade |
| `silver.s4_merchants`, `s4_contracts`, `s4_calendar` | 200, 600, 730 | todas `ORIGINAL`; maior `record_rev` 1; 1 execução da Silver |

Histórico do Delta de cada uma das 6 tabelas: versão 0 `CREATE TABLE` e versão 1 `WRITE` (201, 601 e 731 linhas na Bronze; 200, 600 e 730 na Silver).

## Como repetir e manter

Na raiz do repositório, com o perfil do CLI do usuário dono dos catálogos (nada de `--debug`):

```powershell
databricks bundle validate --target dev --profile finrisk-free
databricks bundle deploy --target dev --profile finrisk-free
databricks bundle run --target dev --profile finrisk-free --params reference_date=2026-12-01 recon_pipeline
```

Para repetir a carga do zero, **só no `dev`**, apague antes as views e as tabelas (os arquivos do Volume ficam; o job recria tudo):

```sql
DROP VIEW IF EXISTS recon_dev.silver.s4_contracts_effective;
DROP VIEW IF EXISTS recon_dev.silver.s4_merchants_current;
DROP VIEW IF EXISTS recon_dev.silver.s4_contracts_current;
DROP VIEW IF EXISTS recon_dev.silver.s4_calendar_current;
DROP TABLE IF EXISTS recon_dev.silver.s4_merchants;
DROP TABLE IF EXISTS recon_dev.silver.s4_contracts;
DROP TABLE IF EXISTS recon_dev.silver.s4_calendar;
DROP TABLE IF EXISTS recon_dev.bronze.s4_merchants;
DROP TABLE IF EXISTS recon_dev.bronze.s4_contracts;
DROP TABLE IF EXISTS recon_dev.bronze.s4_calendar;
```

A tarefa imprime, por entidade, quantas linhas entraram na Bronze e na Silver. O `Output:` do `bundle run` sai vazio; as linhas aparecem na tela da execução, na tarefa `ingest_s4`.

Para testar sem o Databricks: `pip install -r requirements-dev.txt` e `pytest`. Os testes com Spark precisam de Java 17 ou mais e, sem ele, são pulados fora do CI. O CI usa o Java 17 do runner (`JAVA_HOME_17_X64`).

## Riscos

- O notebook e o módulo têm a mesma lógica escrita duas vezes. Se um mudar, o outro não muda sozinho; o módulo é a versão que roda no job e que o CI testa.
- O CI testa com tabelas Parquet, não Delta, e com `spark_catalog`, não Unity Catalog. O que depende de Delta ou do Unity Catalog só se prova no Databricks.
- O CI depende da variável `JAVA_HOME_17_X64` do runner `ubuntu-latest`. A lista de software da imagem do Ubuntu 24.04 traz o Java 17 como padrão e essa variável; se a imagem mudar, o passo "Java 17 para o Spark local" falha.
- O pyspark entra no `requirements-dev.txt` e pesa cerca de 450 MB (estimativa, a mesma do comentário do arquivo).
- Os dados do S4 no `dev` são sempre os mesmos 3 arquivos, regravados a cada execução do job. Cenários com mais de um arquivo por entidade só existem nos testes.

## Referências

- [`modelo-de-dados.md`](../architecture/modelo-de-dados.md): decisões 1.2, 1.3 e 1.4, seção 3 (hash), seções 5.1 e 5.2 e seção 10.
- [ADR-0002](../architecture/adr/0002-medallion-bronze-silver-gold.md), [ADR-0003](../architecture/adr/0003-idempotencia-silver-gold.md), [ADR-0004](../architecture/adr/0004-pyspark-dataframe-api.md) e [ADR-0008](../architecture/adr/0008-empacotamento-do-codigo.md).
- [Parte 1](recon-35-empacotamento-e-primeiro-bundle.md) e [parte 2](recon-35-gerador-de-debito.md) da RECON-35: o job, o gerador e os arquivos que a `ingest_s4` lê.
- Lista de software da imagem do runner `ubuntu-24.04` (Java 17 padrão e `JAVA_HOME_17_X64`), lida em 08/12/2026: [Ubuntu2404-Readme.md](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md).
