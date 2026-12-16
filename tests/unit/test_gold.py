"""Testes da Gold mínima (RECON-39) com Spark local.

As funções da Gold recebem DataFrames, então os testes montam a Silver em memória (as views
`_current`, já com a versão atual de cada grão) e conferem o resultado contra o gerador, que é
quem sabe quando cada item liquida e quanto de taxa cobra. O `MERGE` do Delta não roda aqui (o
CI usa Spark local com Parquet): a prova dele é no Databricks, e `merge_into` só tem o teste de
fiação, com um `DeltaTable` de mentira.
"""

import hashlib
import random
import sys
import types
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

pytest.importorskip("pyspark")

from gold_support import (  # noqa: E402
    CALENDAR_SCHEMA,
    CAPTURED_ON_TUESDAY,
    CONTRACT_SCHEMA,
    EVENT_SCHEMA,
    PAID_ON_WEDNESDAY,
    S2_SCHEMA,
    S3_SCHEMA,
    calendar_rows,
    contract,
    event,
    key_of,
    payment_of,
    s2_line,
    s3_entry,
    silver_tables,
)
from pyspark.sql import functions as F  # noqa: E402

from recon.generator.business_calendar import (  # noqa: E402
    BUSINESS,
    settlement_date,
)
from recon.generator.merchants import make_contracts, make_merchants  # noqa: E402
from recon.generator.settlement import build_credits, build_items, fee_amount  # noqa: E402
from recon.generator.transactions import make_transactions  # noqa: E402
from recon.pipeline import gold  # noqa: E402
from recon.pipeline import gold_model as model  # noqa: E402

CATALOG = "spark_catalog"
STAMP = datetime(2026, 12, 10, 12, 0)


def inputs(spark, events=(), contracts=None, s2=(), s3=()):
    return gold.Inputs(
        events=spark.createDataFrame(list(events), EVENT_SCHEMA),
        contracts=spark.createDataFrame(contracts or [contract()], CONTRACT_SCHEMA),
        calendar=spark.createDataFrame(calendar_rows(), CALENDAR_SCHEMA),
        s2_lines=spark.createDataFrame(list(s2), S2_SCHEMA),
        s3_entries=spark.createDataFrame(list(s3), S3_SCHEMA),
    )


def evaluate(spark, reference_date, **sources):
    return gold.evaluate(inputs(spark, **sources), reference_date, assigned_at=STAMP)


def rows(frame, *columns):
    return [tuple(row) for row in frame.select(*columns).collect()]


def one(frame, *columns):
    found = rows(frame, *columns)
    assert len(found) == 1, found
    return found[0]


def happy(spark, reference_date=PAID_ON_WEDNESDAY, **overrides):
    """Uma captura na terça, liquidada no S2 e no S3 na quarta."""
    sources = {
        "events": [event("1", CAPTURED_ON_TUESDAY)],
        "s2": [s2_line("1", PAID_ON_WEDNESDAY)],
        "s3": [s3_entry(payment_of(PAID_ON_WEDNESDAY), "99.00", PAID_ON_WEDNESDAY)],
    } | overrides
    return evaluate(spark, reference_date, **sources)


# --- calendário: dia útil depois de N dias úteis -------------------------------------------


def test_adds_business_days_like_the_generator_over_two_years(spark):
    days = [date(2026, 1, 1) + timedelta(days=offset) for offset in range(0, 700)]
    calendar = spark.createDataFrame(calendar_rows(), CALENDAR_SCHEMA)
    frame = spark.createDataFrame([(d,) for d in days], "capture_date date")
    for step in (1, 2, 5):
        result = gold.add_business_days(frame, calendar, "capture_date", step, "target")
        got = dict(rows(result, "capture_date", "target"))
        expected = {d: settlement_date(d, step, BUSINESS) for d in days if d <= date(2027, 12, 20)}
        assert {d: got[d] for d in expected} == expected


def test_adds_a_per_row_number_of_business_days(spark):
    calendar = spark.createDataFrame(calendar_rows(), CALENDAR_SCHEMA)
    frame = spark.createDataFrame(
        [(date(2026, 12, 1), 1), (date(2026, 12, 1), 3), (date(2026, 12, 1), None)],
        "capture_date date, days int",
    )

    result = gold.add_business_days(frame, calendar, "capture_date", F.col("days"), "target")

    assert sorted(rows(result, "days", "target"), key=str) == [
        (1, date(2026, 12, 2)),
        (3, date(2026, 12, 4)),
        (None, None),
    ]


def test_a_date_outside_the_calendar_has_no_target(spark):
    calendar = spark.createDataFrame(calendar_rows(), CALENDAR_SCHEMA)
    frame = spark.createDataFrame([(date(2028, 1, 3),), (date(2027, 12, 31),)], "d date")

    result = gold.add_business_days(frame, calendar, "d", 1, "target")

    assert dict(rows(result, "d", "target")) == {date(2028, 1, 3): None, date(2027, 12, 31): None}


# --- data da captura -----------------------------------------------------------------------


@pytest.mark.parametrize("zone", ["UTC", "America/Sao_Paulo", "Pacific/Auckland"])
def test_capture_date_is_the_utc_day_whatever_the_session_time_zone(spark, zone):
    previous = spark.conf.get("spark.sql.session.timeZone")
    spark.conf.set("spark.sql.session.timeZone", zone)
    try:
        frame = spark.createDataFrame(
            [
                (datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC),),
                (datetime(2026, 12, 2, 23, 59, 59, tzinfo=UTC),),
            ],
            "event_time timestamp",
        )

        found = {row[0] for row in frame.select(gold.capture_date(F.col("event_time"))).collect()}
    finally:
        spark.conf.set("spark.sql.session.timeZone", previous)

    assert found == {date(2026, 12, 2)}


# --- valor esperado (RN-02) ----------------------------------------------------------------


def test_expected_fee_rounds_half_up_like_the_generator(spark):
    rng = random.Random(7)
    cases = [
        (Decimal(rng.randint(500, 500_000)).scaleb(-2), Decimal(rng.randint(79, 199)) / 10_000)
        for _ in range(500)
    ] + [(Decimal("12.50"), Decimal("0.010000")), (Decimal("0.50"), Decimal("0.010000"))]
    cases = [(gross, rate.quantize(Decimal("0.000001"))) for gross, rate in cases]
    frame = spark.createDataFrame(cases, "gross decimal(18,2), mdr decimal(9,6)")

    found = frame.select(
        "gross", "mdr", gold.expected_fee(F.col("gross"), F.col("mdr")).alias("fee")
    ).collect()

    assert len(found) == len(cases)
    for row in found:
        assert row["fee"] == fee_amount(row["gross"], row["mdr"])


def test_expected_values_and_date_come_from_the_contract_and_the_calendar(spark):
    result = happy(spark, contracts=[contract(mdr="0.012300")])

    assert one(
        result.items,
        "expected_gross_amount",
        "expected_fee_amount",
        "expected_net_amount",
        "expected_payment_date",
        "contract_effective_from",
    ) == (
        Decimal("100.00"),
        Decimal("1.23"),
        Decimal("98.77"),
        date(2026, 12, 2),
        date(2026, 1, 1),
    )


def test_the_contract_in_force_on_the_capture_day_is_the_one_used(spark):
    old = contract(mdr="0.010000", start=date(2026, 1, 1), end=date(2026, 12, 2))
    new = contract(mdr="0.020000", start=date(2026, 12, 2))
    events = [event("1", date(2026, 12, 1)), event("2", date(2026, 12, 2))]

    result = evaluate(spark, date(2026, 12, 2), events=events, contracts=[old, new])

    fees = dict(rows(result.items, "transaction_key", "expected_fee_amount"))
    assert fees == {key_of("1"): Decimal("1.00"), key_of("2"): Decimal("2.00")}


# --- o caso feliz e o prazo ----------------------------------------------------------------


def test_an_item_with_s2_and_a_matching_credit_is_conciliado(spark):
    result = happy(spark)

    assert one(
        result.items,
        "status",
        "break_point",
        "payment_id",
        "credit_date",
        "difference_amount",
        "s2_adjustments_amount",
    ) == (
        "CONCILIADO",
        None,
        payment_of(PAID_ON_WEDNESDAY),
        PAID_ON_WEDNESDAY,
        Decimal("0.00"),
        Decimal("0.00"),
    )
    assert one(
        result.payments,
        "payment_id",
        "merchant_id",
        "item_count",
        "s2_payment_net_amount",
        "s3_credit_count",
        "s3_credited_amount",
        "difference_amount",
        "status",
    ) == (
        payment_of(PAID_ON_WEDNESDAY),
        "M1",
        1,
        Decimal("99.00"),
        1,
        Decimal("99.00"),
        Decimal("0.00"),
        "CONCILIADO",
    )
    gold.check_handled(result)


def test_before_the_s2_arrives_the_item_is_pending(spark):
    result = evaluate(spark, CAPTURED_ON_TUESDAY, events=[event("1", CAPTURED_ON_TUESDAY)])

    assert one(result.items, "status", "payment_id", "expected_payment_date") == (
        "PENDENTE_LIQUIDACAO",
        None,
        PAID_ON_WEDNESDAY,
    )
    assert result.payments.count() == 0
    gold.check_handled(result)


def test_a_missing_s2_is_still_pending_until_the_next_business_day_after_the_date(spark):
    events = [event("1", CAPTURED_ON_TUESDAY)]

    on_time = evaluate(spark, date(2026, 12, 3), events=events)
    late = evaluate(spark, date(2026, 12, 4), events=events)

    assert one(on_time.items, "status") == ("PENDENTE_LIQUIDACAO",)
    assert one(late.items, "status", "unhandled_reason") == (None, model.S2_ABSENT_AFTER_DEADLINE)


def test_the_deadline_skips_weekends(spark):
    events = [event("1", date(2026, 12, 4))]

    # liquida na segunda (7/12); o prazo vai até a terça (8/12)
    monday = evaluate(spark, date(2026, 12, 7), events=events)
    tuesday = evaluate(spark, date(2026, 12, 8), events=events)
    wednesday = evaluate(spark, date(2026, 12, 9), events=events)

    assert one(monday.items, "status", "expected_payment_date") == (
        "PENDENTE_LIQUIDACAO",
        date(2026, 12, 7),
    )
    assert one(tuesday.items, "status") == ("PENDENTE_LIQUIDACAO",)
    assert one(wednesday.items, "status") == (None,)


def test_s2_without_a_credit_yet_is_pending_for_the_item_and_the_payment(spark):
    result = happy(spark, s3=[])

    assert one(result.items, "status", "credit_date") == ("PENDENTE_LIQUIDACAO", None)
    assert one(result.payments, "status", "s3_credit_count", "s3_credited_amount") == (
        "PENDENTE_LIQUIDACAO",
        0,
        Decimal("0.00"),
    )
    gold.check_handled(result)


def test_a_difference_of_one_cent_is_within_the_tolerance(spark):
    result = happy(
        spark,
        s2=[s2_line("1", PAID_ON_WEDNESDAY, fee="0.99", net="99.01")],
        s3=[s3_entry(payment_of(PAID_ON_WEDNESDAY), "99.01", PAID_ON_WEDNESDAY)],
    )

    assert one(result.items, "status", "difference_amount") == ("CONCILIADO", Decimal("0.01"))
    gold.check_handled(result)


def test_the_credit_may_be_one_cent_off_the_payment(spark):
    result = happy(spark, s3=[s3_entry(payment_of(PAID_ON_WEDNESDAY), "99.01", PAID_ON_WEDNESDAY)])

    assert one(result.payments, "status", "difference_amount") == ("CONCILIADO", Decimal("0.01"))


def test_two_items_of_one_payment_are_summed_against_the_credit(spark):
    result = happy(
        spark,
        events=[event("1", CAPTURED_ON_TUESDAY), event("2", CAPTURED_ON_TUESDAY, amount="200.00")],
        s2=[
            s2_line("1", PAID_ON_WEDNESDAY),
            s2_line("2", PAID_ON_WEDNESDAY, gross="200.00", fee="2.00", net="198.00"),
        ],
        s3=[s3_entry(payment_of(PAID_ON_WEDNESDAY), "297.00", PAID_ON_WEDNESDAY)],
    )

    assert one(result.payments, "item_count", "s2_payment_net_amount", "status") == (
        2,
        Decimal("297.00"),
        "CONCILIADO",
    )
    assert set(rows(result.items, "status")) == {("CONCILIADO",)}
    gold.check_handled(result)


def test_an_authorization_without_capture_is_not_an_item(spark):
    result = evaluate(
        spark,
        CAPTURED_ON_TUESDAY,
        events=[event("1", CAPTURED_ON_TUESDAY, event_type="AUTHORIZED")],
    )

    assert result.items.count() == 0
    gold.check_handled(result)


# --- casos que a F5 não classifica ---------------------------------------------------------


def reasons(evaluation):
    return gold.unhandled_counts(evaluation)


def test_s2_different_from_the_expected_value(spark):
    result = happy(spark, s2=[s2_line("1", PAID_ON_WEDNESDAY, fee="1.50", net="98.50")])

    assert one(result.items, "status", "unhandled_reason") == (
        None,
        model.S2_DIFFERENT_FROM_EXPECTED,
    )
    assert reasons(result) == {
        model.S2_DIFFERENT_FROM_EXPECTED: 1,
        model.CREDIT_DIFFERENT_FROM_PAYMENT: 1,
    }


def test_a_payment_without_credit_after_the_deadline(spark):
    result = happy(spark, reference_date=date(2026, 12, 4), s3=[])

    assert one(result.payments, "status", "unhandled_reason") == (
        None,
        model.PAYMENT_WITHOUT_CREDIT_AFTER_DEADLINE,
    )
    assert one(result.items, "status", "unhandled_reason") == (
        None,
        model.PAYMENT_WITHOUT_CREDIT_AFTER_DEADLINE,
    )
    assert reasons(result) == {model.PAYMENT_WITHOUT_CREDIT_AFTER_DEADLINE: 2}


def test_a_credit_different_from_the_payment(spark):
    result = happy(spark, s3=[s3_entry(payment_of(PAID_ON_WEDNESDAY), "99.50", PAID_ON_WEDNESDAY)])

    assert one(result.payments, "status", "unhandled_reason", "difference_amount") == (
        None,
        model.CREDIT_DIFFERENT_FROM_PAYMENT,
        Decimal("0.50"),
    )
    assert reasons(result) == {model.CREDIT_DIFFERENT_FROM_PAYMENT: 2}


def test_two_credits_for_one_payment_are_summed_and_may_conciliate(spark):
    result = happy(
        spark,
        s3=[
            s3_entry(payment_of(PAID_ON_WEDNESDAY), "50.00", PAID_ON_WEDNESDAY),
            s3_entry(payment_of(PAID_ON_WEDNESDAY), "49.00", PAID_ON_WEDNESDAY),
        ],
    )

    assert one(result.payments, "s3_credit_count", "s3_credited_amount", "status") == (
        2,
        Decimal("99.00"),
        "CONCILIADO",
    )


def test_a_credit_without_a_payment(spark):
    result = happy(
        spark,
        events=[],
        s2=[],
        s3=[s3_entry("PAY-20261202-M9", "10.00", PAID_ON_WEDNESDAY)],
    )

    assert one(result.payments, "payment_id", "status", "unhandled_reason") == (
        "PAY-20261202-M9",
        None,
        model.CREDIT_WITHOUT_PAYMENT,
    )
    assert reasons(result) == {model.CREDIT_WITHOUT_PAYMENT: 1}


def test_an_s2_item_without_a_capture(spark):
    result = happy(spark, events=[])

    assert result.items.count() == 0
    assert result.s2_without_capture.count() == 1
    assert reasons(result) == {model.S2_WITHOUT_CAPTURE: 1}


def test_an_s2_adjustment(spark):
    adjustment = s2_line("1", PAID_ON_WEDNESDAY, gross="0.00", fee="0.00", net="-5.00")
    result = happy(spark, s2=[s2_line("1", PAID_ON_WEDNESDAY), ("A", None, None, *adjustment[3:])])

    assert result.s2_adjustments.count() == 1
    assert reasons(result)[model.S2_ADJUSTMENT] == 1


@pytest.mark.parametrize(
    "unsupported",
    [
        {"event_type": "CANCELLED"},
        {"event_type": "REFUNDED"},
        {"seq": 2},
        {"product": "CREDIT"},
        {"n": 3},
    ],
)
def test_events_outside_the_scope_are_counted(spark, unsupported):
    result = evaluate(
        spark, CAPTURED_ON_TUESDAY, events=[event("1", CAPTURED_ON_TUESDAY, **unsupported)]
    )

    assert reasons(result) == {model.EVENT_NOT_HANDLED: 1}


def test_a_capture_without_a_contract(spark):
    other_brand = ("M1", "DEBIT", "ELO", 1, 1, Decimal("0.01"), 1, BUSINESS, date(2026, 1, 1), None)
    result = evaluate(
        spark,
        CAPTURED_ON_TUESDAY,
        events=[event("1", CAPTURED_ON_TUESDAY)],
        contracts=[other_brand],
    )

    assert one(result.items, "status", "unhandled_reason", "expected_fee_amount") == (
        None,
        model.NO_CONTRACT,
        None,
    )


def test_a_capture_before_the_contract_starts_has_no_contract(spark):
    result = evaluate(
        spark,
        CAPTURED_ON_TUESDAY,
        events=[event("1", CAPTURED_ON_TUESDAY)],
        contracts=[contract(start=date(2026, 12, 2))],
    )

    assert reasons(result) == {model.NO_CONTRACT: 1}


def test_a_calendar_day_count_is_not_handled(spark):
    result = evaluate(
        spark,
        CAPTURED_ON_TUESDAY,
        events=[event("1", CAPTURED_ON_TUESDAY)],
        contracts=[contract(day_count="CALENDAR")],
    )

    assert reasons(result) == {model.CONTRACT_NOT_HANDLED: 1}


def test_a_capture_whose_payment_date_is_outside_the_calendar(spark):
    last_day = date(2027, 12, 31)
    result = evaluate(spark, last_day, events=[event("1", last_day)])

    assert one(result.items, "status", "unhandled_reason", "expected_payment_date") == (
        None,
        model.OUTSIDE_CALENDAR,
        None,
    )


def test_check_handled_names_every_reason_with_its_count(spark):
    result = happy(spark, reference_date=date(2026, 12, 4), s3=[])

    with pytest.raises(gold.UnhandledCasesError) as raised:
        gold.check_handled(result)

    message = str(raised.value)
    assert "nada foi gravado" in message
    assert f"{model.PAYMENT_WITHOUT_CREDIT_AFTER_DEADLINE}: 2" in message
    assert isinstance(raised.value, ValueError)


# --- esquema, hash e chaves ---------------------------------------------------------------


def test_the_result_has_the_declared_columns_and_types(spark):
    result = happy(spark)

    for frame, columns in (
        (result.items, model.ITEM_COLUMNS),
        (result.payments, model.PAYMENT_COLUMNS),
    ):
        declared = [(name, sql_type.lower().replace(" ", "")) for name, sql_type in columns]
        assert frame.dtypes[: len(columns)] == declared
        assert frame.columns[-1] == "unhandled_reason"


def test_the_hash_ignores_the_run_metadata_and_follows_the_result(spark):
    first = happy(spark, reference_date=PAID_ON_WEDNESDAY)
    later = gold.evaluate(
        inputs(
            spark,
            events=[event("1", CAPTURED_ON_TUESDAY)],
            s2=[s2_line("1", PAID_ON_WEDNESDAY)],
            s3=[s3_entry(payment_of(PAID_ON_WEDNESDAY), "99.00", PAID_ON_WEDNESDAY)],
        ),
        date(2026, 12, 3),
        assigned_at=datetime(2026, 12, 11, 8, 30),
    )
    pending = happy(spark, s3=[])

    for name in ("items", "payments"):
        a, b, c = (one(getattr(e, name), "result_hash") for e in (first, later, pending))
        assert a == b
        assert a != c
        assert len(a[0]) == 64
    assert one(later.items, "status_as_of_date", "status_assigned_at") == (
        date(2026, 12, 3),
        datetime(2026, 12, 11, 8, 30),
    )


def test_the_unfilled_columns_stay_null(spark):
    result = happy(spark)

    assert one(
        result.items, "duplicate_count", "delay_business_days", "trigger_ingested_at", "break_point"
    ) == (None, None, None, None)
    assert one(result.payments, "trigger_ingested_at") == (None,)


def test_unique_keys_pass_and_repeated_keys_fail(spark):
    unique = spark.createDataFrame([("a", 1), ("a", 2)], "k string, n int")
    repeated = spark.createDataFrame([("a", 1), ("a", 1)], "k string, n int")

    gold.assert_unique_keys(unique, ["k", "n"], "tabela")
    with pytest.raises(ValueError, match="tabela: 1 chave"):
        gold.assert_unique_keys(repeated, ["k", "n"], "tabela")


# --- leitura da Silver ---------------------------------------------------------------------


def test_data_after_the_reference_date_is_not_read(spark):
    spark.sql("DROP SCHEMA IF EXISTS silver CASCADE")
    spark.sql("CREATE SCHEMA silver")
    sources = silver_tables(
        events=[event("1", CAPTURED_ON_TUESDAY), event("2", date(2026, 12, 3))],
        s2=[s2_line("1", PAID_ON_WEDNESDAY), s2_line("2", date(2026, 12, 4))],
        s3=[s3_entry("P1", "1.00", PAID_ON_WEDNESDAY), s3_entry("P2", "1.00", date(2026, 12, 4))],
    )
    try:
        for name, (schema, data) in sources.items():
            spark.createDataFrame(data, schema).write.saveAsTable(f"silver.{name}")

        read = gold.read_inputs(spark, CATALOG, PAID_ON_WEDNESDAY)

        assert read.events.count() == 1
        assert read.s2_lines.count() == 1
        assert read.s3_entries.count() == 1
        assert read.contracts.count() == 1
        assert read.calendar.count() == len(calendar_rows())
    finally:
        spark.sql("DROP SCHEMA IF EXISTS silver CASCADE")


# --- contra o gerador ----------------------------------------------------------------------


def generator_inputs(spark, capture_days, payment_days, seed=11, merchants=6, per_day=150):
    """Silver montada com o gerador: S1 das capturas, S2 e S3 das datas de pagamento."""
    first_day = capture_days[0]
    merchant_list = make_merchants(seed, merchants, first_day - timedelta(days=60))
    contracts = make_contracts(seed, merchant_list)
    events = []
    for day in capture_days:
        for tx in make_transactions(seed, day, merchant_list, per_day):
            key = hashlib.sha256(
                f"{tx.merchant_id}|{tx.nsu}|{tx.authorization_code}".encode()
            ).hexdigest()
            events.append(
                (key, tx.merchant_id, "CAPTURED", 1, tx.captured_at, tx.amount, "DEBIT", tx.brand, 1, day)
            )  # fmt: skip
    s2, s3 = [], []
    for day in payment_days:
        items = build_items(seed, day, first_day, per_day, merchant_list, contracts)
        for item in items:
            key = hashlib.sha256(
                f"{item.merchant_id}|{item.nsu}|{item.authorization_code}".encode()
            ).hexdigest()
            s2.append(
                ("I", key, 1, item.payment_id, item.merchant_id, item.gross_amount, item.fee_amount,
                 item.net_amount, day, "PAID", day)
            )  # fmt: skip
        s3.extend(
            (c.payment_reference, c.amount, c.entry_date, c.entry_date)
            for c in build_credits(day, items)
        )
    contract_rows = [
        (c.merchant_id, c.product, c.brand, c.installments_from, c.installments_to, c.mdr_rate,
         c.first_settlement_days, c.day_count, c.effective_from, None)
        for c in contracts
    ]  # fmt: skip
    return gold.Inputs(
        events=spark.createDataFrame(events, EVENT_SCHEMA),
        contracts=spark.createDataFrame(contract_rows, CONTRACT_SCHEMA),
        calendar=spark.createDataFrame(calendar_rows(), CALENDAR_SCHEMA),
        s2_lines=spark.createDataFrame(s2, S2_SCHEMA),
        s3_entries=spark.createDataFrame(s3, S3_SCHEMA),
    )


def test_what_the_generator_settles_is_conciliado_and_the_rest_is_pending(spark):
    # sex 4, sáb 5 e dom 6 liquidam na segunda 7; seg 7 liquida na terça 8 (D+1 útil)
    capture_days = [date(2026, 12, 4) + timedelta(days=n) for n in range(4)]
    payment_days = [date(2026, 12, 7), date(2026, 12, 8)]
    source = generator_inputs(spark, capture_days, payment_days)

    result = gold.evaluate(source, date(2026, 12, 8), assigned_at=STAMP)

    gold.check_handled(result)
    items = result.items.collect()
    assert len(items) == 4 * 150
    by_status = gold.status_counts(result.items)
    assert by_status == {"CONCILIADO": 4 * 150}
    assert gold.status_counts(result.payments) == {"CONCILIADO": result.payments.count()}
    for row in items:
        assert row["expected_payment_date"] in payment_days


def test_captures_not_yet_settled_on_the_reference_date_are_pending(spark):
    capture_days = [date(2026, 12, 3), date(2026, 12, 4)]
    source = generator_inputs(spark, capture_days, [date(2026, 12, 4)])

    result = gold.evaluate(source, date(2026, 12, 4), assigned_at=STAMP)

    gold.check_handled(result)
    counted = gold.status_counts(result.items)
    assert counted["CONCILIADO"] > 0
    assert counted["PENDENTE_LIQUIDACAO"] > 0
    assert sum(counted.values()) == 2 * 150


# --- MERGE: só a fiação (a prova real é no Databricks) ---------------------------------------


class FakeMerge:
    def __init__(self, log, metrics):
        self.log, self.metrics = log, metrics

    def alias(self, name):
        self.log.append(("alias", name))
        return self

    def merge(self, source, condition):
        self.log.append(("merge", condition))
        return self

    def whenMatchedUpdate(self, condition, set):  # noqa: N802 (nome da API do Delta)
        self.log.append(("update", condition, set))
        return self

    def whenNotMatchedInsert(self, values):  # noqa: N802
        self.log.append(("insert", values))
        return self

    def execute(self):
        self.log.append(("execute",))

    def history(self, limit):
        self.log.append(("history", limit))
        return types.SimpleNamespace(collect=lambda: [{"operationMetrics": self.metrics}])


def install_fake_delta(monkeypatch, metrics):
    log = []
    fake = FakeMerge(log, metrics)

    class DeltaTable:
        @staticmethod
        def forName(_spark, table):  # noqa: N802
            log.append(("forName", table))
            return fake

    delta = types.ModuleType("delta")
    tables = types.ModuleType("delta.tables")
    tables.DeltaTable = DeltaTable
    delta.tables = tables
    monkeypatch.setitem(sys.modules, "delta", delta)
    monkeypatch.setitem(sys.modules, "delta.tables", tables)
    return log


def test_merge_into_updates_only_when_the_hash_changed_and_reads_the_metrics(spark, monkeypatch):
    log = install_fake_delta(
        monkeypatch, {"numTargetRowsInserted": "3", "numTargetRowsUpdated": "1", "other": "9"}
    )
    source = spark.createDataFrame(
        [("a", 1, "x", "h")], "k string, n int, v string, result_hash string"
    )

    result = gold.merge_into(spark, "c.gold.t", source, ["k", "n"])

    assert result == {"inserted": 3, "updated": 1}
    steps = {entry[0]: entry for entry in log}
    assert steps["forName"][1] == "c.gold.t"
    assert steps["merge"][1] == "t.k = s.k AND t.n = s.n"
    assert steps["update"][1] == "t.result_hash <> s.result_hash"
    assert steps["update"][2] == {"v": "s.v", "result_hash": "s.result_hash"}
    assert steps["insert"][1] == {
        "k": "s.k",
        "n": "s.n",
        "v": "s.v",
        "result_hash": "s.result_hash",
    }
    assert [entry[0] for entry in log].index("execute") < [entry[0] for entry in log].index(
        "history"
    )


def test_merge_into_without_metrics_reports_zero(spark, monkeypatch):
    install_fake_delta(monkeypatch, {})
    source = spark.createDataFrame([("a", "h")], "k string, result_hash string")

    assert gold.merge_into(spark, "c.gold.t", source, ["k"]) == {"inserted": 0, "updated": 0}


def test_merge_into_refuses_repeated_keys_before_touching_the_table(spark, monkeypatch):
    log = install_fake_delta(monkeypatch, {})
    source = spark.createDataFrame([("a", "h"), ("a", "i")], "k string, result_hash string")

    with pytest.raises(ValueError, match="c.gold.t"):
        gold.merge_into(spark, "c.gold.t", source, ["k"])

    assert log == []
