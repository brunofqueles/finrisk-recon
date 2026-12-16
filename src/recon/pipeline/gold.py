"""Gold mínima: valor esperado e status CONCILIADO e PENDENTE_LIQUIDACAO (RECON-39).

Lê as views `_current` da Silver e calcula, para a data de referência dada, duas tabelas (modelo
de dados, seção 6): `item_reconciliation` (uma linha por item de liquidação) e
`payment_reconciliation` (uma linha por pagamento). O item herda o resultado do pagamento
(decisão 1.5); a tolerância é de R$ 0,01 no item e no pagamento (RN-04), e o prazo do atraso é de
um dia útil depois da data esperada (RN-06).

Só débito de uma parcela. Todo caso que a F5 não sabe classificar fica sem status, com o motivo
em `unhandled_reason` (`gold_model.REASON_DESCRIPTIONS`), e `check_handled` interrompe a tarefa
antes de gravar qualquer coisa: as outras classificações são das fatias de cenário.

O resultado é função pura da Silver e da data de referência (ADR-0003, regra comum 1). Os
metadados da execução (`status_as_of_date`, `status_assigned_at`, `trigger_ingested_at`) ficam
fora do `result_hash`, que decide se o `MERGE` atualiza a linha.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from recon.pipeline.gold_model import (
    CONCILIADO,
    CONTRACT_NOT_HANDLED,
    CREDIT_DIFFERENT_FROM_PAYMENT,
    CREDIT_WITHOUT_PAYMENT,
    EVENT_NOT_HANDLED,
    HANDLED_STATUSES,
    ITEM_COLUMNS,
    METADATA_COLUMNS,
    NO_CONTRACT,
    OUTSIDE_CALENDAR,
    PAYMENT_COLUMNS,
    PAYMENT_WITHOUT_CREDIT_AFTER_DEADLINE,
    PENDENTE_LIQUIDACAO,
    REASON_DESCRIPTIONS,
    S2_ABSENT_AFTER_DEADLINE,
    S2_ADJUSTMENT,
    S2_DIFFERENT_FROM_EXPECTED,
    S2_WITHOUT_CAPTURE,
)
from recon.pipeline.silver import hash_columns

# RN-04: diferença absoluta de até R$ 0,01 é conciliada.
TOLERANCE = Decimal("0.01")
# RN-06: o atraso só vale depois de D+1 útil da data esperada; parametrizável.
DELAY_TOLERANCE_DAYS = 1

BUSINESS = "BUSINESS"
ITEM_KEY = ["transaction_key", "installment_number"]


class UnhandledCasesError(ValueError):
    """Há casos que a F5 não classifica: nada foi gravado."""


@dataclass(frozen=True)
class Inputs:
    """As cinco leituras da Silver, já limitadas à data de referência."""

    events: DataFrame
    contracts: DataFrame
    calendar: DataFrame
    s2_lines: DataFrame
    s3_entries: DataFrame


@dataclass(frozen=True)
class Evaluation:
    """O resultado da avaliação e os casos fora do escopo, tudo ainda sem gravar."""

    items: DataFrame
    payments: DataFrame
    events_not_handled: DataFrame
    s2_adjustments: DataFrame
    s2_without_capture: DataFrame


def read_inputs(spark: SparkSession, catalog: str, reference_date: date) -> Inputs:
    """Lê as views `_current` da Silver; as fontes diárias só até a data de referência.

    O contrato e o calendário não têm filtro: a vigência e a data esperada decidem o que vale.
    Limite: a versão atual é escolhida antes do filtro, então uma correção que chegasse em arquivo
    posterior à data de referência esconderia o item em vez de mostrar a versão anterior; tratar
    correção é de uma fatia de cenário.
    """

    def silver(name: str) -> DataFrame:
        return spark.table(f"{catalog}.silver.{name}")

    def until_reference(frame: DataFrame) -> DataFrame:
        return frame.filter(F.col("reference_date") <= F.lit(reference_date))

    return Inputs(
        events=until_reference(silver("s1_events_current")),
        contracts=silver("s4_contracts_effective"),
        calendar=silver("s4_calendar_current"),
        s2_lines=until_reference(silver("s2_settlement_lines_current")),
        s3_entries=until_reference(silver("s3_bank_entries_current")),
    )


def capture_date(event_time: Column) -> Column:
    """Dia UTC do instante, sem depender do fuso da sessão (os instantes do S1 são UTC)."""
    return F.date_from_unix_date(F.floor(F.unix_timestamp(event_time) / 86400).cast("int"))


def add_business_days(
    frame: DataFrame, calendar: DataFrame, date_column: str, days, result_column: str
) -> DataFrame:
    """Acrescenta `result_column`: o dia útil que vem `days` dias úteis depois de `date_column`.

    `days` é um inteiro ou uma coluna (a partir de 1). A data de partida pode ser dia útil ou
    não: conta-se a partir do último dia útil até ela. Fora do calendário, o resultado é nulo.
    """
    counted = calendar.select(
        F.col("calendar_date").alias("_bd_date"),
        F.sum(F.col("is_business_day").cast("int"))
        .over(Window.orderBy("calendar_date").rowsBetween(Window.unboundedPreceding, 0))
        .alias("_bd_count"),
    )
    business = calendar.filter(F.col("is_business_day")).select(
        F.col("calendar_date").alias("_bd_target"),
        F.row_number().over(Window.orderBy("calendar_date")).alias("_bd_no"),
    )
    step = F.lit(days) if isinstance(days, int) else days
    return (
        frame.join(F.broadcast(counted), F.col(date_column) == F.col("_bd_date"), "left")
        .withColumn("_bd_wanted", F.col("_bd_count") + step)
        .join(F.broadcast(business), F.col("_bd_wanted") == F.col("_bd_no"), "left")
        .withColumn(result_column, F.col("_bd_target"))
        .drop("_bd_date", "_bd_count", "_bd_wanted", "_bd_no", "_bd_target")
    )


def _supported_event() -> Column:
    """Evento que a F5 trata: autorização ou captura de débito, de uma parcela e sequência 1."""
    return (
        F.col("event_type").isin("AUTHORIZED", "CAPTURED")
        & (F.col("event_seq") == 1)
        & (F.col("product") == "DEBIT")
        & (F.col("installments") == 1)
    )


def unhandled_events(events: DataFrame) -> DataFrame:
    """Eventos fora do escopo da F5: cancelamento, estorno, crédito ou captura parcial."""
    return events.filter(~_supported_event())


def capture_items(events: DataFrame) -> DataFrame:
    """Um item por captura de débito: o grão da Gold é (`transaction_key`, parcela 1)."""
    return events.filter((F.col("event_type") == "CAPTURED") & _supported_event()).select(
        "transaction_key",
        F.lit(1).alias("installment_number"),
        "merchant_id",
        "product",
        "brand",
        F.col("installments").alias("installments_total"),
        capture_date(F.col("event_time")).alias("capture_date"),
        F.col("amount").alias("expected_gross_amount"),
    )


def expected_fee(gross: Column, mdr_rate: Column) -> Column:
    """Taxa esperada (RN-02): MDR vezes o bruto, no centavo, arredondada de meio para cima."""
    return F.round(gross * mdr_rate, 2).cast("decimal(18,2)")


def add_expected(items: DataFrame, contracts: DataFrame, calendar: DataFrame) -> DataFrame:
    """Contrato vigente na captura, valor esperado (RN-02) e data esperada de liquidação (RN-03).

    A taxa é o MDR vezes o bruto, arredondada para o centavo pela regra de meio para cima; o
    líquido é o bruto menos a taxa. O contrato vale de `effective_from` até `effective_to`
    exclusive. Sem contrato, a taxa e a data ficam nulas.
    """
    contract_columns = [
        "merchant_id",
        "product",
        "brand",
        "installments_from",
        "installments_to",
        "mdr_rate",
        "first_settlement_days",
        "day_count",
        "effective_from",
        "effective_to",
    ]
    i = items.alias("i")
    c = contracts.select(*contract_columns).alias("c")
    matches = (
        (F.col("i.merchant_id") == F.col("c.merchant_id"))
        & (F.col("i.product") == F.col("c.product"))
        & (F.col("i.brand") == F.col("c.brand"))
        & F.col("i.installments_total").between(
            F.col("c.installments_from"), F.col("c.installments_to")
        )
        & (F.col("i.capture_date") >= F.col("c.effective_from"))
        & (F.col("c.effective_to").isNull() | (F.col("i.capture_date") < F.col("c.effective_to")))
    )
    joined = i.join(c, matches, "left").select(
        *[f"i.{name}" for name in items.columns],
        F.col("c.mdr_rate").alias("mdr_rate"),
        F.col("c.first_settlement_days").alias("first_settlement_days"),
        F.col("c.day_count").alias("day_count"),
        F.col("c.effective_from").alias("contract_effective_from"),
    )
    fee = expected_fee(F.col("expected_gross_amount"), F.col("mdr_rate"))
    priced = joined.withColumn("expected_fee_amount", fee).withColumn(
        "expected_net_amount",
        (F.col("expected_gross_amount") - F.col("expected_fee_amount")).cast("decimal(18,2)"),
    )
    days = F.when(F.col("day_count") == BUSINESS, F.col("first_settlement_days"))
    return add_business_days(priced, calendar, "capture_date", days, "expected_payment_date")


def s2_items(s2_lines: DataFrame) -> DataFrame:
    """Os registros `I` do S2 (versão atual), com o prefixo `s2_` nas colunas de valor."""
    return s2_lines.filter(F.col("record_type") == "I").select(
        "transaction_key",
        "installment_number",
        "payment_id",
        "merchant_id",
        F.col("gross_amount").alias("s2_gross_amount"),
        F.col("fee_amount").alias("s2_fee_amount"),
        F.col("net_amount").alias("s2_net_amount"),
        F.col("payment_date").alias("s2_payment_date"),
        F.col("payment_status").alias("s2_payment_status"),
    )


def _chain(cases, default) -> Column:
    """`when` encadeado: vale o primeiro caso cuja condição é verdadeira."""
    result = None
    for condition, value in cases:
        result = F.when(condition, value) if result is None else result.when(condition, value)
    return result.otherwise(default)


def _finish(frame: DataFrame, columns, extra=()) -> DataFrame:
    """Converte para os tipos do modelo, calcula o `result_hash` e põe as colunas na ordem."""
    typed = frame.select(
        *[F.col(name).cast(sql_type.lower()).alias(name) for name, sql_type in columns[:-1]],
        *extra,
    )
    result_names = [name for name, _ in columns if name not in METADATA_COLUMNS]
    hashed = typed.withColumn("result_hash", hash_columns(result_names))
    return hashed.select(*[name for name, _ in columns], *extra)


def build_payments(
    s2: DataFrame,
    s3_entries: DataFrame,
    calendar: DataFrame,
    reference_date: date,
    stamp: Column,
    delay_days: int = DELAY_TOLERANCE_DAYS,
) -> DataFrame:
    """Uma linha por pagamento: o líquido do S2 contra a soma dos créditos do S3 (RN-04).

    Pagamento só no S3 é crédito sem pagamento. Sem crédito, vale PENDENTE_LIQUIDACAO até o dia
    útil seguinte à data de pagamento do S2 (RN-06). Com crédito, vale a tolerância fixa de
    R$ 0,01 sobre a soma. Fora disso o status fica nulo, com o motivo.
    """
    paid = s2.groupBy("payment_id").agg(
        F.max("merchant_id").alias("merchant_id"),
        F.max("s2_payment_date").alias("expected_payment_date"),
        F.count("*").alias("item_count"),
        F.sum("s2_net_amount").alias("s2_items_net_amount"),
    )
    credited = s3_entries.groupBy(F.col("payment_reference").alias("payment_id")).agg(
        F.count("*").alias("s3_credit_count"),
        F.sum("amount").alias("s3_credited_amount"),
        F.min("entry_date").alias("s3_first_credit_date"),
        F.max("entry_date").alias("s3_last_credit_date"),
    )
    zero = F.lit(Decimal("0.00"))
    joined = paid.join(credited, "payment_id", "full_outer")
    in_s2 = F.col("item_count").isNotNull()
    totals = (
        joined.withColumn("s2_adjustments_amount", F.when(in_s2, zero))
        .withColumn(
            "s2_payment_net_amount",
            F.when(in_s2, F.col("s2_items_net_amount") + F.col("s2_adjustments_amount")),
        )
        .withColumn("s3_credit_count", F.coalesce(F.col("s3_credit_count"), F.lit(0)))
        .withColumn("s3_credited_amount", F.coalesce(F.col("s3_credited_amount"), zero))
        .withColumn(
            "difference_amount",
            F.col("s3_credited_amount") - F.coalesce(F.col("s2_payment_net_amount"), zero),
        )
    )
    dated = add_business_days(totals, calendar, "expected_payment_date", delay_days, "late_after")
    no_credit = in_s2 & (F.col("s3_credit_count") == 0)
    in_deadline = F.lit(reference_date) <= F.col("late_after")
    matches = F.abs(F.col("difference_amount")) <= F.lit(TOLERANCE)
    none = F.lit(None).cast("string")
    cases = [
        (~in_s2, none, F.lit(CREDIT_WITHOUT_PAYMENT)),
        (no_credit & in_deadline, F.lit(PENDENTE_LIQUIDACAO), none),
        (no_credit, none, F.lit(PAYMENT_WITHOUT_CREDIT_AFTER_DEADLINE)),
        (matches, F.lit(CONCILIADO), none),
    ]
    decided = dated.withColumn(
        "status", _chain([(cond, status) for cond, status, _ in cases], none)
    ).withColumn(
        "unhandled_reason",
        _chain([(cond, reason) for cond, _, reason in cases], F.lit(CREDIT_DIFFERENT_FROM_PAYMENT)),
    )
    stamped = (
        decided.withColumn("status_as_of_date", F.lit(reference_date))
        .withColumn("status_assigned_at", stamp)
        .withColumn("trigger_ingested_at", F.lit(None))
    )
    return _finish(stamped, PAYMENT_COLUMNS, extra=[F.col("unhandled_reason")])


def build_items(
    events: DataFrame,
    contracts: DataFrame,
    calendar: DataFrame,
    s2: DataFrame,
    payments: DataFrame,
    reference_date: date,
    stamp: Column,
    delay_days: int = DELAY_TOLERANCE_DAYS,
) -> DataFrame:
    """Uma linha por captura de débito: esperado, S2 e o resultado do pagamento (RN-01 a RN-04).

    O primeiro ponto de quebra decide (decisão 1.5): contrato e calendário, depois o S2 do item
    (ausente dentro do prazo é PENDENTE_LIQUIDACAO), depois o pagamento, de que o item herda o
    status. Fora desses dois status, o status fica nulo, com o motivo.
    """
    expected = add_expected(capture_items(events), contracts, calendar)
    expected = add_business_days(
        expected, calendar, "expected_payment_date", delay_days, "late_after"
    )
    paid = payments.select(
        "payment_id",
        F.col("status").alias("_pay_status"),
        F.col("unhandled_reason").alias("_pay_reason"),
        F.col("s3_last_credit_date").alias("credit_date"),
    )
    joined = expected.join(s2.drop("merchant_id"), ITEM_KEY, "left").join(
        paid, "payment_id", "left"
    )

    in_s2 = F.col("payment_id").isNotNull()
    in_deadline = F.lit(reference_date) <= F.col("late_after")
    tolerance = F.lit(TOLERANCE)
    s2_matches = (
        (F.abs(F.col("s2_gross_amount") - F.col("expected_gross_amount")) <= tolerance)
        & (F.abs(F.col("s2_fee_amount") - F.col("expected_fee_amount")) <= tolerance)
        & (F.abs(F.col("s2_net_amount") - F.col("expected_net_amount")) <= tolerance)
    )
    none = F.lit(None).cast("string")
    contract_reason = (
        F.when(F.col("mdr_rate").isNull(), F.lit(NO_CONTRACT))
        .when(F.col("day_count") != BUSINESS, F.lit(CONTRACT_NOT_HANDLED))
        .when(
            F.col("expected_payment_date").isNull() | F.col("late_after").isNull(),
            F.lit(OUTSIDE_CALENDAR),
        )
    )
    cases = [
        (contract_reason.isNotNull(), none, contract_reason),
        (~in_s2 & in_deadline, F.lit(PENDENTE_LIQUIDACAO), none),
        (~in_s2, none, F.lit(S2_ABSENT_AFTER_DEADLINE)),
        (~s2_matches, none, F.lit(S2_DIFFERENT_FROM_EXPECTED)),
        (F.col("_pay_status").isin(*HANDLED_STATUSES), F.col("_pay_status"), none),
    ]
    decided = (
        joined.withColumn("s2_adjustments_amount", F.when(in_s2, F.lit(Decimal("0.00"))))
        .withColumn("break_point", F.lit(None))
        .withColumn(
            "difference_amount",
            F.when(in_s2, F.col("s2_net_amount") - F.col("expected_net_amount")),
        )
        .withColumn("delay_business_days", F.lit(None))
        .withColumn("duplicate_count", F.lit(None))
        .withColumn("status", _chain([(cond, status) for cond, status, _ in cases], none))
        .withColumn(
            "unhandled_reason",
            _chain([(cond, reason) for cond, _, reason in cases], F.col("_pay_reason")),
        )
        .withColumn("status_as_of_date", F.lit(reference_date))
        .withColumn("status_assigned_at", stamp)
        .withColumn("trigger_ingested_at", F.lit(None))
    )
    return _finish(decided, ITEM_COLUMNS, extra=[F.col("unhandled_reason")])


def evaluate(
    inputs: Inputs,
    reference_date: date,
    assigned_at: datetime | None = None,
    delay_days: int = DELAY_TOLERANCE_DAYS,
) -> Evaluation:
    """Calcula as duas tabelas e os casos fora do escopo para a data de referência.

    `assigned_at` fixa o `status_assigned_at` (testes); sem ele vale a hora da avaliação.
    """
    stamp = F.lit(assigned_at) if assigned_at else F.current_timestamp()
    s2 = s2_items(inputs.s2_lines)
    payments = build_payments(
        s2, inputs.s3_entries, inputs.calendar, reference_date, stamp, delay_days
    )
    items = build_items(
        inputs.events,
        inputs.contracts,
        inputs.calendar,
        s2,
        payments,
        reference_date,
        stamp,
        delay_days,
    )
    captured = capture_items(inputs.events).select(*ITEM_KEY)
    return Evaluation(
        items=items,
        payments=payments,
        events_not_handled=unhandled_events(inputs.events),
        s2_adjustments=inputs.s2_lines.filter(F.col("record_type") == "A"),
        s2_without_capture=s2.join(captured, ITEM_KEY, "left_anti"),
    )


def unhandled_counts(evaluation: Evaluation) -> dict[str, int]:
    """Quantos casos há por motivo, somando itens, pagamentos e os registros fora do escopo."""
    counts: dict[str, int] = {}

    def add(reason: str, amount: int) -> None:
        if amount:
            counts[reason] = counts.get(reason, 0) + amount

    for frame in (evaluation.items, evaluation.payments):
        rows = frame.filter(F.col("status").isNull()).groupBy("unhandled_reason").count().collect()
        for row in rows:
            add(row["unhandled_reason"], row["count"])
    add(EVENT_NOT_HANDLED, evaluation.events_not_handled.count())
    add(S2_ADJUSTMENT, evaluation.s2_adjustments.count())
    add(S2_WITHOUT_CAPTURE, evaluation.s2_without_capture.count())
    return counts


def check_handled(evaluation: Evaluation) -> None:
    """Interrompe antes de gravar se houver qualquer caso que a F5 não classifica."""
    counts = unhandled_counts(evaluation)
    if not counts:
        return
    lines = [
        f"- {reason}: {amount} ({REASON_DESCRIPTIONS.get(reason, 'motivo sem descrição')})"
        for reason, amount in counts.items()
    ]
    raise UnhandledCasesError(
        "A Gold da F5 só grava CONCILIADO e PENDENTE_LIQUIDACAO; nada foi gravado. "
        "Casos ainda sem tratamento:\n" + "\n".join(lines)
    )


def status_counts(frame: DataFrame) -> dict[str, int]:
    """Quantas linhas há em cada status."""
    return {row["status"]: row["count"] for row in frame.groupBy("status").count().collect()}


def assert_unique_keys(frame: DataFrame, keys, name: str) -> None:
    """O `MERGE` exige uma linha por chave na origem (ADR-0003)."""
    repeated = frame.groupBy(*keys).count().filter(F.col("count") > 1).count()
    if repeated:
        raise ValueError(f"{name}: {repeated} chave(s) com mais de uma linha; o MERGE exige uma")


def latest_merge_metrics(history_rows) -> dict[str, int]:
    """Linhas inseridas e atualizadas pelo `MERGE` mais recente do histórico do Delta.

    O Databricks grava commits próprios (visto: `OPTIMIZE`) entre as nossas execuções, então o
    último commit nem sempre é o `MERGE`: vale o de maior versão cuja operação é `MERGE`.
    """
    merges = [row for row in history_rows if row["operation"] == "MERGE"]
    if not merges:
        raise RuntimeError("nenhum commit MERGE entre os últimos commits do histórico da tabela")
    metrics = max(merges, key=lambda row: row["version"])["operationMetrics"]
    return {
        "inserted": int(metrics.get("numTargetRowsInserted", 0)),
        "updated": int(metrics.get("numTargetRowsUpdated", 0)),
    }


def merge_into(spark: SparkSession, table: str, source: DataFrame, keys) -> dict[str, int]:
    """`MERGE` pela chave: insere o novo e só atualiza a linha cujo `result_hash` mudou.

    Devolve quantas linhas foram inseridas e atualizadas, lidas do histórico do Delta. O `MERGE`
    sem mudança não altera linhas, mas grava um commit vazio (visto no Databricks, 16/12).
    O import do Delta é aqui dentro porque o CI roda sem ele (Spark local com Parquet).
    """
    from delta.tables import DeltaTable

    assert_unique_keys(source, keys, table)
    condition = " AND ".join(f"t.{key} = s.{key}" for key in keys)
    (
        DeltaTable.forName(spark, table)
        .alias("t")
        .merge(source.alias("s"), condition)
        .whenMatchedUpdate(
            condition="t.result_hash <> s.result_hash",
            set={name: f"s.{name}" for name in source.columns if name not in keys},
        )
        .whenNotMatchedInsert(values={name: f"s.{name}" for name in source.columns})
        .execute()
    )
    return latest_merge_metrics(DeltaTable.forName(spark, table).history(20).collect())
