# ADR-0004: Implementação em PySpark com DataFrame API

- **Status:** Aceita
- **Data:** 2026-11-27
- **História no Jira:** RECON-23
- **Decisão relacionada no Charter:** nenhuma (D-NN); escopo do R1 (seção 10)

## Contexto

A decisão foi tomada durante as validações e listada no comentário da RECON-19 de 11/11/2026: implementação em PySpark (DataFrame API), com `spark.sql` apenas para DDL. O comentário não registra o motivo. Os motivos abaixo foram assumidos pelo Bruno em 27/11/2026, ao registrar este ADR.

Verificado nos documentos do projeto:

- O Charter (seção 10) inclui no escopo do R1 um motor de conciliação 3 vias parametrizado, em Python orientado a objetos com PySpark.
- O `CONTRIBUTING.md` prevê `src/recon/` (código PySpark) e `tests/unit/` (testes unitários), os dois ainda planejados. O critério de aceite 6 do Charter (seção 12) pede que o CI passe e bloqueie a promoção quando os testes falham.
- O ADR-0001 exige DDL idempotente: schemas, tabelas e Volumes nascem por código.

Segundo a documentação do Spark (não testado no projeto): o mesmo motor de execução produz o resultado, qualquer que seja a API ou a linguagem usada. Escolher entre SQL e DataFrame API, portanto, não é escolher desempenho.

Premissas (análise, não testadas): funções e classes em Python são mais fáceis de testar isoladamente do que SQL em texto, e o motor é parametrizado (tolerância da RN-04, atraso da RN-06, e o catálogo que muda por ambiente, ADR-0001), o que é mais direto com parâmetros Python do que com SQL montado como texto.

## Decisão

O código do RECON é PySpark. As transformações usam a DataFrame API, inclusive o `MERGE` da Gold (ADR-0003), pela API Python do Delta (`DeltaTable`). O `spark.sql` é usado apenas para DDL, a forma natural do DDL idempotente do ADR-0001.

A restrição "`spark.sql` só para DDL" é uma convenção do projeto, e não uma necessidade técnica.

Os motivos assumidos são: o escopo do Charter, a testabilidade do código (planejada) e a parametrização do motor.

## Alternativas consideradas

- SQL (`spark.sql`) para todas as transformações: não foi escolhida porque o Charter prevê um motor em Python orientado a objetos, e SQL em texto dificulta testar por função e parametrizar (análise, não testada). Não é uma questão de desempenho, pois o motor é o mesmo.
- SQL também para o `MERGE` e para o que ficar mais legível, com a DataFrame API no resto: não foi escolhida, para manter uma convenção só. O custo é que o `MERGE` pela API Python é mais verboso do que em SQL.

## Consequências

- Positivas: uma convenção só (DDL em SQL, o resto em DataFrame API). O código pode ser dividido em funções e classes testáveis, e os parâmetros entram como argumentos Python.
- Negativas ou custos: o `MERGE` pela API Python consta na documentação do Databricks (`DeltaTable.forName`, `merge`, `whenMatchedUpdate`, `whenNotMatchedInsert` e `execute`), mas não foi testado no projeto, e o suporte no serverless do Free Edition não foi verificado. Joins complexos podem ficar menos legíveis do que em SQL. A testabilidade é plano: hoje o único workflow do repositório é o da V-10 (spike), e `tests/unit/` não existe.
- Em aberto: o motivo original da decisão de 11/11/2026 não está registrado. A forma de empacotar o código, que o Charter (seção 14) pede para decidir por ADR antes do épico E2, não está neste ADR. O `MERGE` pela API `DeltaTable` precisa ser testado no serverless.

## Evidência

- Charter (`docs/business/charter.md`): seção 10 (escopo do R1), seção 12 (critério 6) e seção 14 (empacotamento do código).
- `CONTRIBUTING.md`: `src/recon/` e `tests/unit/`, planejados.
- Jira RECON-19, comentário de 11/11/2026: lista das decisões tomadas durante as validações.
- Documentação (páginas lidas em 27/11/2026; nenhuma afirmação foi testada no projeto):
  - Spark, mesmo motor para SQL e DataFrame API: https://spark.apache.org/docs/latest/sql-programming-guide.html
  - `MERGE` pela API Python do Delta: https://docs.databricks.com/aws/en/delta/merge
