# RECON-35 (parte 2): gerador de débito (S1, S2, S3 e S4)

Registro do teste feito em 03/12/2026 (RECON-35, PR 2). O gerador grava as quatro fontes de débito nos Volumes do `landing` do `dev`, como tarefa `generate_debit` do job criado na [parte 1](recon-35-empacotamento-e-primeiro-bundle.md). Tudo é função pura de (semente, data de referência), sem falha injetada: os cenários de falha são das fatias C.

## Resultado

- **Funciona.** O job `recon-pipeline-dev` rodou 4 vezes com a tarefa `generate_debit`, todas com sucesso. A execução só com o S4 levou 50 s, e as duas com as quatro fontes levaram 50 s e 41 s; a parte 1, sem gerador, levou 25 s e 37 s. Gravar os 26 arquivos a mais não aumentou o tempo total de forma visível. Não medi o tempo por tarefa.
- **Os arquivos têm os mesmos bytes no VM e no Databricks.** Para `reference_date=2026-12-02` (semente 42, 10.000 transações por dia), os 29 arquivos gravados (24 do S1, 1 do S2, 1 do S3 e 3 do S4) têm o mesmo tamanho e o mesmo início de SHA-256 que os gerados no VM (Python 3.12.16 no VM e 3.12.3 no serverless).
- **As fontes são coerentes entre si no Spark, em escala real.** Com os dias 01/12 e 02/12 gravados (40.000 eventos, 10.000 itens, 200 pagamentos e créditos), as 14 verificações da seção "Evidências" deram o valor esperado.
- **78 testes unitários** e o lint (ruff) passam no VM, com Python 3.12, o mesmo do CI.

## O que foi testado

1. Os testes unitários, em especial as 7 provas de coerência (seção abaixo), que geram vários dias, como o job faria, e conferem os arquivos gravados, e não as funções internas. Dois cenários: dezembro de 2026, com um fim de semana, e o Carnaval de 2027, com fim de semana e dois feriados seguidos.
2. Sete alterações propositais no gerador (arredondamento da taxa, contagem do rodapé, valor do crédito, filtro de liquidação, atraso da captura, arquivo por hora e semente ignorada). Cada uma quebrou pelo menos um teste. Isso mostra que as provas pegam essas falhas, não que o gerador está livre de outras.
3. Execução no Databricks para 02/12 (terça-feira, dia útil) e depois para 01/12 (primeiro dia do histórico), nessa ordem. O job é função pura da data, então a ordem não importa, e essa inversão foi um teste disso.
4. Comparação byte a byte (tamanho e 16 primeiros caracteres do SHA-256) dos 29 arquivos de 02/12 com os do VM, lendo o Volume como `binaryFile` no SQL Editor.
5. Cruzamento S1 × S2 × S3 × S4 no SQL Editor, em Spark, com as taxas conferidas pelo `round` do Spark.
6. Leitura do calendário S4 pelo Spark, com acentos intactos: 30 linhas de feriado.

## O que o job grava

Numa execução com data de referência R:

| Fonte | Volume | Arquivos | Conteúdo |
|---|---|---|---|
| S4 | `s4_cadastros` | `s4_merchants_<início>_000001.csv`, `s4_contracts_…` e `s4_calendar_…` | carga inicial: 200 lojistas, 600 contratos (3 bandeiras por lojista) e o calendário de 2026 a 2027. O nome usa a data de início do histórico, então toda execução regrava os mesmos 3 arquivos |
| S1 | `s1_gateway` | `s1_<R>_000001.json` a `_000024.json` | JSON Lines, um arquivo por hora UTC do evento; cada transação gera `AUTHORIZED` e `CAPTURED` (1 a 10 s depois) |
| S2 | `s2_liquidacao` | `s2_<R>_000001.csv` | só se R for dia útil: `H`, um `I` por item, `T` com a contagem e o total líquido |
| S3 | `s3_extrato` | `s3_<R>_000001.csv` | só se R for dia útil: `H`, um `E` por pagamento, `T` |

Os itens do S2 de R são as capturas de dias anteriores que liquidam em R (D+1 útil, pelo contrato). Na segunda-feira entram sexta, sábado e domingo.

Layout comum [PREMISSA]: UTF-8 sem BOM, fim de linha LF, separador `;`, ponto decimal, datas `AAAA-MM-DD`, instantes ISO 8601 em UTC com `Z`, booleanos `true` e `false`, valor do S1 como texto (sem ponto flutuante). O contrato de dados (G1) formaliza isso.

Parâmetros do job: `reference_date` (por execução), `seed`, `transactions_per_day` e `history_start` (variáveis do bundle; no `dev`, 42, 10000 e 2026-12-01).

## Decisões e premissas

| Ponto | Escolha | Situação |
|---|---|---|
| Biblioteca | Só a biblioteca padrão (`random`, `decimal`, `json`), sem Faker | **Desvio do texto do Charter** (premissa de dados, injeção de falhas e escopo), do README e do diagrama do `arquitetura.md`, que citam Faker. Esses textos não foram alterados nesta parte |
| Determinismo | Cada dia sorteia com `random.Random("<semente>:transactions:<data>")` | os mesmos bytes nos dois ambientes (acima) |
| Dinheiro | `Decimal`; taxa = bruto × MDR com `ROUND_HALF_UP` | o `round()` do Python arredonda para o par (half-even) e o `round` do Spark, para cima; o Spark deu zero divergências (verificação 9) |
| Volume | 10.000 transações por dia, constante, sem sazonalidade; 200 lojistas | [PREMISSA] |
| Valores | lognormal com mediana de R$ 60, limitada a R$ 5,00 e R$ 5.000,00 | [PREMISSA], sem fonte externa |
| Bandeiras e MDR | VISA 50%, MASTERCARD 35%, ELO 15%; MDR de débito de 0,79% a 1,99% por lojista e bandeira | [PREMISSA] |
| Pagamento | um por lojista e data (`PAY-AAAAMMDD-<lojista>`); o banco credita uma vez, no valor líquido, no mesmo dia | [PREMISSA]: nenhuma fonte confirma como as adquirentes agrupam |
| Primeiro dia do histórico | não há captura anterior a `history_start`, então o S2 e o S3 desse dia saem só com `H` e `T` (`T;0;0.00`) | [PREMISSA]: arquivo vazio evita um falso "dia útil sem arquivo" |
| NSU | 12 dígitos: `AAMMDD` e um contador de 6 dígitos por lojista e dia | ano com 2 dígitos: vale até 2099 |

## Calendário de dias úteis

Dia não útil é sábado, domingo ou um dos 15 feriados por ano da lista abaixo (30 linhas em 2026 e 2027).

- **13 feriados bancários nacionais.** Confraternização Universal (1/1), segunda e terça de Carnaval, Sexta-feira Santa, Tiradentes (21/4), Dia do Trabalho (1/5), Corpus Christi, Independência (7/9), Nossa Senhora Aparecida (12/10), Finados (2/11), Proclamação da República (15/11), Consciência Negra (20/11) e Natal (25/12). As datas móveis saem da Páscoa. A Febraban divulgou os 13 de 2026 (um cai num domingo, o 15/11), e eles bateram com a lista gerada. O calendário bancário segue a Resolução CMN 4.880/2020, que não considera dias úteis, para operações bancárias, sábados, domingos e feriados de âmbito nacional.
- **2 feriados de São Paulo capital** [PREMISSA]: 25/01 (aniversário da cidade, municipal) e 09/07 (Revolução Constitucionalista, estadual). As fontes dizem que feriado local fecha agência; nenhuma diz que uma adquirente deixa de pagar um lojista de São Paulo nesses dias. É escolha do laboratório, para ter um caso de feriado regional deslocando a liquidação.
- **2027** [PREMISSA]: derivado pela mesma regra de 2026, porque o calendário bancário de 2027 não estava publicado na pesquisa de 03/12/2026.
- **Dias úteis com expediente reduzido.** Quarta-feira de Cinzas e 31/12 seguem como dias úteis: há expediente reduzido ou sem atendimento presencial, mas há compensação entre bancos.

## Provas de coerência

| # | O que confere | Onde |
|---|---|---|
| 1 | Todo item do S2 tem captura no S1, com o valor bruto igual ao valor capturado | `test_coherence.py` e verificações 5 e 6 |
| 2 | Taxa = bruto × MDR do contrato (half-up) e líquido = bruto − taxa | `test_coherence.py` e `test_settlement.py`; verificações 8 e 9 |
| 3 | Cada crédito do S3 = soma do líquido do seu pagamento, sem crédito órfão nem pagamento sem crédito | `test_coherence.py`; verificação 11 |
| 4 | Rodapés (contagem e total) batem com as linhas de detalhe e a data do cabeçalho bate com o nome do arquivo | `test_coherence.py`; verificações 12 e 13 |
| 5 | Data de pagamento = data de liquidação pelo calendário, S2 e S3 só em dia útil, e nenhuma captura liquidável fica de fora | `test_coherence.py`; verificações 7 e 14 |
| 6 | Chave da transação (`merchant_id`, `nsu`, `authorization_code`) única, e nenhum campo com `;` ou quebra de linha | `test_coherence.py`; verificações 2 e 3 |
| 7 | Mesma semente e mesma data dão os mesmos bytes; semente diferente dá bytes diferentes | `test_coherence.py`; comparação VM × Databricks |

## Achados

- O Unity Catalog exige o nome exato do Volume no caminho: `read_files('/Volumes/recon_dev/landing/*/…')` falha com `UC_VOLUME_NOT_FOUND`. A conferência usa uma leitura por Volume.
- No Spark, `regexp_extract(texto, padrão)` usa o grupo 1 por padrão e falha com um padrão sem grupo; é preciso passar o grupo `0`.
- `read_files(..., format => 'binaryFile')` com `sha2(content, 256)` permite comparar arquivos do Volume com os de outro ambiente, sem baixá-los.
- O S2 de uma data recalcula as transações dos dias anteriores que liquidam nela (3 dias numa segunda-feira). No VM, com 10.000 transações por dia, gerar um dia leva 0,4 a 0,6 s.
- No VM, o S1 de um dia ocupa cerca de 5,1 MB, o S2, 0,95 MB, e o S3, 17 KB.
- A taxa do S2 é um valor, e o MDR fica só no S4: o `DIVERGENTE_TAXA` compara o `fee_amount` com o MDR contratado × bruto (decisão 1.6 do modelo de dados).

## O que não foi testado

- A escrita do S1 pelo job enquanto um Auto Loader lê o Volume (F4).
- No Databricks, a segunda-feira com três dias de capturas e os feriados: só rodamos 01/12 e 02/12. Esses casos estão nos testes do VM.
- Reexecutar a mesma data no Databricks. A regravação por cima foi observada com o calendário (mesmo nome, conteúdo novo), e os bytes iguais aos do VM, estáveis para a mesma semente, indicam repetibilidade. É inferência, não uma segunda execução.
- A comparação usou o tamanho e 16 caracteres do SHA-256 (64 bits), não o hash inteiro.
- Volumes maiores que 10.000 transações por dia, sazonalidade, contratos de crédito e parcelados (C10) e falhas injetadas.
- O calendário bancário oficial de 2027 e o efeito dos feriados de São Paulo nos pagamentos da adquirente.
- O Faker. Os textos que o citam continuam como estão.

## Evidências

Comparação de bytes: 29 de 29 arquivos de 02/12 com `identico = true` (tamanhos de 188.436 a 233.278 bytes no S1; 945.593 no S2; 17.634 no S3; 13.348, 34.142 e 9.333 nos 3 do S4).

Cruzamento no Spark (dias 01/12 e 02/12 gravados):

| # | Verificação | Esperado | Obtido |
|---|---|---|---|
| 1 | eventos no S1 | 40000 | 40000 |
| 2 | chaves distintas nos `AUTHORIZED` | 20000 | 20000 |
| 3 | `event_id` distintos | 40000 | 40000 |
| 4 | itens no S2 | 10000 | 10000 |
| 5 | itens do S2 sem captura no S1 | 0 | 0 |
| 6 | itens com bruto diferente do valor capturado | 0 | 0 |
| 7 | capturas de 01/12 sem item no S2 | 0 | 0 |
| 8 | itens com líquido diferente de bruto menos taxa | 0 | 0 |
| 9 | itens com taxa diferente de `round(bruto × MDR, 2)` no Spark | 0 | 0 |
| 10 | créditos no S3 | 200 | 200 |
| 11 | créditos sem pagamento, pagamentos sem crédito ou valores diferentes | 0 | 0 |
| 12 | total líquido no S2 | 1082747.33 | 1082747.33 |
| 13 | total creditado no S3 | 1082747.33 | 1082747.33 |
| 14 | datas de pagamento nos itens | 2026-12-02 | 2026-12-02 |

## Como repetir e manter

```powershell
databricks bundle deploy --target dev --profile finrisk-free
databricks bundle run --target dev --profile finrisk-free --params reference_date=2026-12-02 recon_pipeline
databricks bundle run --target dev --profile finrisk-free --params reference_date=2026-12-01 recon_pipeline
```

Para conferir no SQL Editor depois dos dois `run`:

```sql
WITH s1 AS (
  SELECT merchant_id, nsu, authorization_code, event_id, event_type, brand,
         CAST(amount AS DECIMAL(18,2)) AS amount,
         CAST(substr(event_time, 1, 10) AS DATE) AS dia
  FROM read_files('/Volumes/recon_dev/landing/s1_gateway/', format => 'json')
),
captura AS (
  SELECT * FROM s1 WHERE event_type = 'CAPTURED'
),
s2 AS (
  SELECT try_element_at(f, 2) AS payment_id, try_element_at(f, 3) AS merchant_id,
         try_element_at(f, 4) AS nsu, try_element_at(f, 5) AS authorization_code,
         CAST(try_element_at(f, 9) AS DECIMAL(18,2)) AS gross,
         CAST(try_element_at(f, 10) AS DECIMAL(18,2)) AS fee,
         CAST(try_element_at(f, 11) AS DECIMAL(18,2)) AS net,
         CAST(try_element_at(f, 12) AS DATE) AS payment_date
  FROM (SELECT split(value, ';') AS f, value
        FROM read_files('/Volumes/recon_dev/landing/s2_liquidacao/', format => 'text'))
  WHERE value LIKE 'I;%'
),
s3 AS (
  SELECT try_element_at(f, 2) AS bank_entry_id,
         CAST(try_element_at(f, 4) AS DECIMAL(18,2)) AS amount,
         try_element_at(f, 5) AS payment_reference
  FROM (SELECT split(value, ';') AS f, value
        FROM read_files('/Volumes/recon_dev/landing/s3_extrato/', format => 'text'))
  WHERE value LIKE 'E;%'
),
contratos AS (
  SELECT merchant_id, brand, mdr_rate
  FROM read_files(
    '/Volumes/recon_dev/landing/s4_cadastros/s4_contracts_20261201_000001.csv',
    format => 'csv', header => true, sep => ';',
    schema => 'merchant_id STRING, product STRING, brand STRING, installments_from INT, installments_to INT, mdr_rate DECIMAL(18,6), first_settlement_days INT, installment_interval_days INT, day_count STRING, effective_from DATE')
),
pagamento AS (
  SELECT payment_id, sum(net) AS net FROM s2 GROUP BY payment_id
)
SELECT 1 AS n, 'eventos no S1, 01/12 e 02/12 (esperado 40000)' AS verificacao,
       CAST((SELECT count(*) FROM s1) AS STRING) AS valor
UNION ALL SELECT 2, 'chaves distintas nos AUTHORIZED (esperado 20000)',
       CAST((SELECT count(DISTINCT merchant_id, nsu, authorization_code) FROM s1 WHERE event_type = 'AUTHORIZED') AS STRING)
UNION ALL SELECT 3, 'event_id distintos (esperado 40000)',
       CAST((SELECT count(DISTINCT event_id) FROM s1) AS STRING)
UNION ALL SELECT 4, 'itens no S2 (esperado 10000)',
       CAST((SELECT count(*) FROM s2) AS STRING)
UNION ALL SELECT 5, 'itens do S2 sem captura no S1 (esperado 0)',
       CAST((SELECT count(*) FROM s2 x LEFT JOIN captura c
             ON x.merchant_id = c.merchant_id AND x.nsu = c.nsu AND x.authorization_code = c.authorization_code
             WHERE c.event_id IS NULL) AS STRING)
UNION ALL SELECT 6, 'itens com bruto diferente do valor capturado (esperado 0)',
       CAST((SELECT count(*) FROM s2 x JOIN captura c
             ON x.merchant_id = c.merchant_id AND x.nsu = c.nsu AND x.authorization_code = c.authorization_code
             WHERE x.gross <> c.amount) AS STRING)
UNION ALL SELECT 7, 'capturas de 01/12 sem item no S2 (esperado 0)',
       CAST((SELECT count(*) FROM captura c LEFT JOIN s2 x
             ON x.merchant_id = c.merchant_id AND x.nsu = c.nsu AND x.authorization_code = c.authorization_code
             WHERE c.dia = DATE'2026-12-01' AND x.nsu IS NULL) AS STRING)
UNION ALL SELECT 8, 'itens com liquido diferente de bruto menos taxa (esperado 0)',
       CAST((SELECT count(*) FROM s2 WHERE net <> gross - fee) AS STRING)
UNION ALL SELECT 9, 'itens com taxa diferente de round(bruto x MDR, 2) no Spark (esperado 0)',
       CAST((SELECT count(*) FROM s2 x
             JOIN captura c ON x.merchant_id = c.merchant_id AND x.nsu = c.nsu AND x.authorization_code = c.authorization_code
             LEFT JOIN contratos k ON k.merchant_id = c.merchant_id AND k.brand = c.brand
             WHERE k.mdr_rate IS NULL OR x.fee <> round(x.gross * k.mdr_rate, 2)) AS STRING)
UNION ALL SELECT 10, 'creditos no S3 (esperado 200)',
       CAST((SELECT count(*) FROM s3) AS STRING)
UNION ALL SELECT 11, 'creditos sem pagamento, pagamentos sem credito ou valores diferentes (esperado 0)',
       CAST((SELECT count(*) FROM s3 a FULL OUTER JOIN pagamento p ON a.payment_reference = p.payment_id
             WHERE a.bank_entry_id IS NULL OR p.payment_id IS NULL OR a.amount <> p.net) AS STRING)
UNION ALL SELECT 12, 'total liquido no S2 (esperado 1082747.33)',
       CAST((SELECT sum(net) FROM s2) AS STRING)
UNION ALL SELECT 13, 'total creditado no S3 (esperado 1082747.33)',
       CAST((SELECT sum(amount) FROM s3) AS STRING)
UNION ALL SELECT 14, 'datas de pagamento nos itens (esperado 2026-12-02)',
       (SELECT concat_ws(',', collect_set(CAST(payment_date AS STRING))) FROM s2)
ORDER BY n
```

Para comparar bytes com outro ambiente, gere os mesmos arquivos localmente (`generate_debit.generate(...)` com `volumes_root` apontando para uma pasta temporária), calcule o tamanho e o início do SHA-256 de cada um e compare com `length` e `substr(sha2(content, 256), 1, 16)` lidos do Volume como `binaryFile`.

Para acrescentar uma fonte ou um produto, o gerador cresce em `src/recon/generator/` (módulos puros, testados no VM) e a tarefa `generate_debit` só orquestra a escrita.

## Riscos

- O S2 procura capturas até `2 × prazo + 10` dias para trás. Com D+1 útil são 12 dias, bastante para qualquer sequência de fins de semana e feriados de 2026 e 2027 (testado em Carnaval). Um contrato de 30 dias corridos passaria a gerar 70 dias de transações por execução.
- O arquivo de calendário do S4 cobre 2026 e 2027. O código calcula os feriados de qualquer ano pela mesma regra, mas só 2026 foi conferido com fonte, e 2028 em diante nunca foi.
- Os pagamentos agrupados por lojista e data e o crédito no mesmo dia são escolha do laboratório: se a Silver ou a Gold precisarem de pagamento dividido em vários créditos, o gerador muda.

## Referências

- [`modelo-de-dados.md`](../architecture/modelo-de-dados.md), seções 3 (convenções e formato dos arquivos), 5.2 (colunas das fontes) e decisões 1.1 e 1.6.
- [Registro da parte 1](recon-35-empacotamento-e-primeiro-bundle.md) (bundle, job e DDL).
- Calendário bancário de 2026: [Febraban, republicado pelo CRCMS](https://crcms.org.br/2026-tem-13-feriados-bancarios-nacionais-e-agencias-nao-terao-expediente-ao-publico/), que também traz a regra da Resolução CMN 4.880/2020; a página da Febraban não foi aberta. [Texto da Resolução CMN 4.880/2020](https://www.normaslegais.com.br/legislacao/resolucao-cmn-4880-2020.htm).
- Feriados de São Paulo capital: [Prefeitura, calendário de 2026 (Decreto 64.862/2025)](https://prefeitura.sp.gov.br/web/gestao/w/calendario_2026) e [texto do decreto](https://www.normasbrasil.com.br/norma/decreto-64862-2025-sao-paulo_488425.html), cujo anexo traz o 25 de janeiro como feriado municipal.
- Pesquisa feita em 03/12/2026; as páginas foram lidas nessa data.
