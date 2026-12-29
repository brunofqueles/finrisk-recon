"""Testes da validação da detecção contra a `ground_truth` (RECON-42).

O cálculo é Python puro: as falhas e a Gold são dicionários, então quase tudo roda sem Spark. Os
testes de mutação estragam de propósito um mundo que dá 100% e conferem que o veredito cai; só o
último teste usa o Spark local, para provar a leitura das três tabelas.
"""

import random
from decimal import Decimal

import pytest

from recon.pipeline import ddl
from recon.pipeline.gold_model import ITEM_TABLE, PAYMENT_TABLE
from recon.tasks import init_landing
from recon.validation import detection as d

# Tipos de falha do mundo de mentira: (nome, nível, status esperado, ponto de quebra esperado).
# Os formatos são os da seção 6.3 do modelo de dados.
TYPES = (
    ("VALOR_NO_S2", d.ITEM, "DIVERGENTE_VALOR", "S2_ITEM"),
    ("TAXA_NO_S2", d.ITEM, "DIVERGENTE_TAXA", "S2_ITEM"),
    ("ITEM_ATRASADO", d.ITEM, "ATRASADO", "S2_ITEM"),
    ("LIQUIDACAO_ORFA", d.ITEM, "ORFAO_LIQUIDACAO", "S2_ITEM"),
    ("CREDITO_DIFERENTE", d.PAYMENT, "DIVERGENTE_VALOR", d.S3_PAYMENT),
    ("PAGAMENTO_ATRASADO", d.PAYMENT, "ATRASADO", d.S3_PAYMENT),
    ("CREDITO_ORFAO", d.PAYMENT, "ORFAO_CREDITO", d.S3_PAYMENT),
)
PER_TYPE = 100


def failure(failure_type, level, status, break_point, number, **overrides):
    row = {
        "failure_id": f"{failure_type}-{number}",
        "failure_type": failure_type,
        "transaction_key": f"{failure_type}-T{number}" if level == d.ITEM else None,
        "installment_number": 1 if level == d.ITEM else None,
        "payment_id": None if level == d.ITEM else f"{failure_type}-P{number}",
        "expected_status": status,
        "expected_break_point": break_point,
    }
    return {**row, **overrides}


def gold_row(row):
    """A linha da Gold que acerta a falha: o status e o ponto de quebra esperados."""
    if row["transaction_key"] is not None:
        return "item", {
            "transaction_key": row["transaction_key"],
            "installment_number": row["installment_number"],
            "status": row["expected_status"],
            "break_point": row["expected_break_point"],
        }
    return "payment", {"payment_id": row["payment_id"], "status": row["expected_status"]}


class World:
    """O gabarito e a Gold de mentira, com 100 falhas por tipo e a Gold acertando todas."""

    def __init__(self):
        self.failures = []
        self.items = []
        self.payments = []
        for name, level, status, break_point in TYPES:
            for number in range(PER_TYPE):
                row = failure(name, level, status, break_point, number)
                self.failures.append(row)
                kind, gold = gold_row(row)
                (self.items if kind == "item" else self.payments).append(gold)
        # Itens conciliados e pendentes, sem falha: a Gold tem muito mais linhas que o gabarito.
        for number in range(300):
            self.items.append(item(f"OK-{number}", "CONCILIADO"))
        for number in range(50):
            self.items.append(item(f"PEND-{number}", "PENDENTE_LIQUIDACAO"))
            self.payments.append({"payment_id": f"PAY-{number}", "status": "CONCILIADO"})
        # Os itens de um pagamento com divergência herdam o status, com ponto de quebra S3_PAYMENT.
        for number in range(PER_TYPE):
            self.items.append(item(f"INH-{number}", "DIVERGENTE_VALOR", d.S3_PAYMENT))

    def validate(self, **limits):
        return d.validate_detection(self.failures, self.items, self.payments, **limits)


def item(key, status, break_point=None, installment=1):
    return {
        "transaction_key": key,
        "installment_number": installment,
        "status": status,
        "break_point": break_point,
    }


def by_type(report, name):
    return next(result for result in report.types if result.failure_type == name)


def test_a_gold_that_gets_every_failure_is_approved_with_full_recall_and_precision():
    report = World().validate()

    assert report.verdict == d.APPROVED
    assert report.total_injected == PER_TYPE * len(TYPES)
    assert [result.failure_type for result in report.types] == sorted(t[0] for t in TYPES)
    for result in report.types:
        assert result.injected == PER_TYPE
        assert result.detected == PER_TYPE
        assert result.recall == Decimal(1)
        assert result.precision == Decimal(1)
        assert result.verdict == d.APPROVED
    assert report.invalid == ()
    assert report.unattributed_flags == 0


def test_no_injected_failure_is_no_data_never_approved():
    world = World()

    report = d.validate_detection([], world.items, world.payments)

    assert report.verdict == d.NO_DATA
    assert report.types == ()
    assert report.total_injected == 0


def test_flagged_rows_without_any_failure_are_reported_as_unattributed():
    world = World()

    report = d.validate_detection([], world.items, world.payments)

    # 400 itens sinalizados com ponto S2_ITEM e 50 pagamentos sinalizados; os 100 itens que
    # herdam do pagamento (S3_PAYMENT) não entram.
    assert report.unattributed_flags == 4 * PER_TYPE + 3 * PER_TYPE


def test_recall_limit_is_exact_at_99_percent_and_the_limit_is_a_parameter():
    world = World()
    # 1 de 100 não detectado: 99% exato aprova; 2 de 100: 98% reprova.
    world.items[0]["status"], world.items[0]["break_point"] = "CONCILIADO", None
    assert by_type(world.validate(), "VALOR_NO_S2").recall == Decimal("0.99")
    assert by_type(world.validate(), "VALOR_NO_S2").verdict == d.APPROVED

    world.items[1]["status"] = "CONCILIADO"
    world.items[1]["break_point"] = None
    report = world.validate()
    assert by_type(report, "VALOR_NO_S2").recall == Decimal("0.98")
    assert by_type(report, "VALOR_NO_S2").verdict == d.FAILED
    assert report.verdict == d.FAILED

    relaxed = world.validate(recall_limit=Decimal("0.98"))
    assert by_type(relaxed, "VALOR_NO_S2").verdict == d.APPROVED
    assert relaxed.verdict == d.APPROVED
    strict = World().validate(recall_limit=Decimal("1"))
    assert strict.verdict == d.APPROVED


def test_a_type_that_fails_fails_the_report_and_the_others_stay_approved():
    world = World()
    for row in world.payments:
        if row["payment_id"].startswith("CREDITO_ORFAO-"):
            row["status"] = "CONCILIADO"

    report = world.validate()

    assert report.verdict == d.FAILED
    assert by_type(report, "CREDITO_ORFAO").recall == Decimal(0)
    assert by_type(report, "CREDITO_ORFAO").wrong_classification == PER_TYPE
    assert {r.verdict for r in report.types if r.failure_type != "CREDITO_ORFAO"} == {d.APPROVED}


def test_a_row_with_another_status_or_another_break_point_is_a_wrong_classification():
    failures = [
        failure("A", d.ITEM, "ATRASADO", "S2_ITEM", 1),
        failure("A", d.ITEM, "ATRASADO", "S2_ITEM", 2),
        failure("A", d.ITEM, "ATRASADO", "S2_ITEM", 3),
    ]
    items = [
        item("A-T1", "ATRASADO", "S2_ITEM"),
        item("A-T2", "ATRASADO", "S3_PAYMENT"),
        item("A-T3", "DIVERGENTE_VALOR", "S2_ITEM"),
    ]

    result = by_type(d.validate_detection(failures, items, []), "A")

    assert (result.detected, result.wrong_classification, result.missing_in_gold) == (1, 2, 0)


def test_a_target_without_a_row_in_the_gold_is_missing_not_detected():
    failures = [
        failure("A", d.ITEM, "ATRASADO", "S2_ITEM", 1),
        failure("P", d.PAYMENT, "ORFAO_CREDITO", d.S3_PAYMENT, 1),
    ]

    report = d.validate_detection(failures, [], [])

    assert by_type(report, "A").missing_in_gold == 1
    assert by_type(report, "P").missing_in_gold == 1
    assert report.verdict == d.FAILED


def test_a_null_break_point_matches_only_a_null_break_point():
    failures = [failure("P", d.ITEM, "PENDENTE_LIQUIDACAO", None, n) for n in (1, 2)]
    items = [
        item("P-T1", "PENDENTE_LIQUIDACAO", None),
        item("P-T2", "PENDENTE_LIQUIDACAO", "S2_ITEM"),
    ]

    result = by_type(d.validate_detection(failures, items, []), "P")

    assert (result.detected, result.wrong_classification) == (1, 1)


def test_a_payment_failure_matches_by_status_and_ignores_the_items_that_inherit_it():
    world = World()

    report = world.validate()

    # Os 100 itens `INH` herdam DIVERGENTE_VALOR do pagamento e não contam como falso positivo.
    assert by_type(report, "CREDITO_DIFERENTE").flagged_spurious == 0
    assert by_type(report, "VALOR_NO_S2").flagged_spurious == 0
    assert report.unattributed_flags == 0


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"transaction_key": None, "payment_id": None}, d.NO_TARGET),
        ({"installment_number": None}, d.ITEM_WITHOUT_INSTALLMENT),
        ({"expected_break_point": d.S3_PAYMENT}, d.ITEM_WITH_S3_BREAK),
    ],
)
def test_an_item_failure_the_gold_cannot_represent_is_invalid_and_counted_as_missed(
    overrides, reason
):
    row = failure("A", d.ITEM, "ATRASADO", "S2_ITEM", 1, **overrides)

    report = d.validate_detection([row], [item("A-T1", "ATRASADO", "S2_ITEM")], [])

    result = by_type(report, "A")
    assert (result.injected, result.detected, result.invalid) == (1, 0, 1)
    assert report.invalid == (d.InvalidFailure("A-1", "A", reason),)
    assert report.verdict == d.FAILED


def test_a_payment_failure_with_a_break_point_other_than_s3_payment_is_invalid():
    row = failure("P", d.PAYMENT, "ATRASADO", "S2_ITEM", 1)

    report = d.validate_detection([row], [], [{"payment_id": "P-P1", "status": "ATRASADO"}])

    assert report.invalid == (d.InvalidFailure("P-1", "P", d.PAYMENT_WITHOUT_S3_BREAK),)
    assert by_type(report, "P").detected == 0


def test_the_four_outcomes_of_every_failure_add_up_to_the_injected_ones():
    rng = random.Random(42)
    world = World()
    for row in world.items + world.payments:
        if rng.random() < 0.3:
            row["status"] = rng.choice(["CONCILIADO", "ATRASADO", None])
    del world.items[::7]
    del world.payments[::5]
    for row in world.failures[::9]:
        row["transaction_key"] = row["payment_id"] = None

    report = world.validate()

    assert report.total_injected == PER_TYPE * len(TYPES)
    for result in report.types:
        assert result.injected == (
            result.detected + result.wrong_classification + result.missing_in_gold + result.invalid
        )
    assert sum(r.invalid for r in report.types) == len(report.invalid)


def test_a_flagged_row_without_a_failure_is_a_false_positive_of_the_types_with_its_shape():
    world = World()
    world.items.extend(item(f"EXTRA-{n}", "ATRASADO", "S2_ITEM") for n in range(10))

    report = world.validate()

    result = by_type(report, "ITEM_ATRASADO")
    assert (result.flagged_correct, result.flagged_spurious) == (PER_TYPE, 10)
    assert result.precision == Decimal(100) / Decimal(110)
    assert by_type(report, "VALOR_NO_S2").precision == Decimal(1)
    # Sem limite de precisão, o recall cheio aprova; com limite, reprova só esse tipo.
    assert report.verdict == d.APPROVED
    strict = world.validate(precision_limit=Decimal("0.99"))
    assert by_type(strict, "ITEM_ATRASADO").verdict == d.FAILED
    assert {r.verdict for r in strict.types if r.failure_type != "ITEM_ATRASADO"} == {d.APPROVED}
    assert strict.verdict == d.FAILED
    assert world.validate(precision_limit=Decimal("0.90")).verdict == d.APPROVED


def test_a_flagged_row_with_a_shape_no_type_has_is_unattributed_and_does_not_fail_the_report():
    world = World()
    world.items.extend(item(f"EXTRA-{n}", "CANCELADO", "S1") for n in range(3))

    report = world.validate()

    assert report.unattributed_flags == 3
    assert report.verdict == d.APPROVED
    assert "sem tipo no gabarito: 3" in d.format_report(report)


def test_types_that_share_a_shape_are_not_penalised_for_each_others_rows():
    failures = [
        failure("MENOR", d.ITEM, "DIVERGENTE_VALOR", "S2_ITEM", 1),
        failure("MAIOR", d.ITEM, "DIVERGENTE_VALOR", "S2_ITEM", 1),
    ]
    items = [
        item("MENOR-T1", "DIVERGENTE_VALOR", "S2_ITEM"),
        item("MAIOR-T1", "DIVERGENTE_VALOR", "S2_ITEM"),
    ]

    report = d.validate_detection(failures, items, [])

    for name in ("MENOR", "MAIOR"):
        assert (by_type(report, name).flagged_correct, by_type(report, name).flagged_spurious) == (
            1,
            0,
        )


def test_a_failure_without_type_is_grouped_under_its_own_name():
    row = {**failure("X", d.ITEM, "ATRASADO", "S2_ITEM", 1), "failure_type": None}

    report = d.validate_detection([row], [item("X-T1", "ATRASADO", "S2_ITEM")], [])

    assert [r.failure_type for r in report.types] == [d.UNTYPED]
    assert report.verdict == d.APPROVED


def test_a_repeated_key_in_the_gold_stops_the_validation():
    with pytest.raises(ValueError, match="item_reconciliation"):
        d.validate_detection([], [item("X", "ATRASADO"), item("X", "ATRASADO")], [])
    with pytest.raises(ValueError, match="payment_reconciliation"):
        d.validate_detection([], [], [{"payment_id": "P", "status": "A"}] * 2)


@pytest.mark.parametrize("limit", [Decimal(0), Decimal("-0.1"), Decimal("1.01")])
def test_limits_outside_zero_to_one_are_refused(limit):
    with pytest.raises(ValueError, match="recall_limit"):
        d.validate_detection([], [], [], recall_limit=limit)
    with pytest.raises(ValueError, match="precision_limit"):
        d.validate_detection([], [], [], precision_limit=limit)


# Cada mutação estraga o mundo que dava 100%, de um jeito que o motor real poderia errar. O teste
# exige que o relatório deixe de aprovar: se uma passar batida, a validação não vale nada.
def _status_to_conciliado(world):
    for row in world.items[:20]:  # 20 dos 100 `VALOR_NO_S2`
        row["status"], row["break_point"] = "CONCILIADO", None


def _wrong_break_point(world):
    for row in world.items[100:150]:  # metade dos `TAXA_NO_S2`
        row["break_point"] = "S3_PAYMENT"


def _drop_gold_rows(world):
    del world.items[200:215]  # 15 dos `ITEM_ATRASADO`


def _drop_payment_rows(world):
    del world.payments[:10]  # 10 dos `CREDITO_DIFERENTE`


def _payment_status_swapped(world):
    for row in world.payments[100:120]:  # 20 dos `PAGAMENTO_ATRASADO`
        row["status"] = "DIVERGENTE_VALOR"


def _expected_status_changed(world):
    for row in world.failures[:10]:
        row["expected_status"] = "CANCELADO"


def _target_key_changed(world):
    for row in world.failures[300:310]:  # 10 itens do tipo `LIQUIDACAO_ORFA`
        row["transaction_key"] = "NAO-EXISTE-" + row["transaction_key"]


@pytest.mark.parametrize(
    "mutation",
    [
        _status_to_conciliado,
        _wrong_break_point,
        _drop_gold_rows,
        _drop_payment_rows,
        _payment_status_swapped,
        _expected_status_changed,
        _target_key_changed,
    ],
)
def test_every_deliberate_mutation_of_the_gold_or_the_ground_truth_is_caught(mutation):
    world = World()
    assert world.validate().verdict == d.APPROVED

    mutation(world)

    report = world.validate()
    assert report.verdict == d.FAILED, d.format_report(report)


def test_spurious_flags_are_caught_by_the_precision_limit_only():
    world = World()
    world.items.extend(item(f"EXTRA-{n}", "ATRASADO", "S2_ITEM") for n in range(50))

    assert world.validate().verdict == d.APPROVED
    assert world.validate(precision_limit=Decimal("0.99")).verdict == d.FAILED


def test_the_report_text_shows_the_numbers_the_reasons_and_the_verdict():
    world = World()
    world.items[0]["status"], world.items[0]["break_point"] = "CONCILIADO", None
    world.failures.append(failure("X", d.ITEM, "ATRASADO", "S2_ITEM", 1, transaction_key=None))

    text = d.format_report(world.validate())

    assert "limite de recall 99,00%" in text
    assert "- VALOR_NO_S2: injetadas 100, detectadas 99, recall 99,00%" in text
    assert "inválida: X-1 (X): sem `transaction_key` e sem `payment_id`" in text
    assert text.endswith("Veredito: REPROVADO")


def test_the_report_text_without_failures_says_there_is_nothing_to_measure():
    text = d.format_report(d.validate_detection([], [], []))

    assert "SEM_DADOS" in text
    assert text.endswith("Veredito: SEM_DADOS")


def test_load_inputs_reads_the_three_tables_of_the_catalog(spark):
    catalog = "spark_catalog"
    for schema in ("ground_truth", "gold"):
        spark.sql(f"DROP SCHEMA IF EXISTS {catalog}.{schema} CASCADE")
    statements = [
        s for s in init_landing.build_statements(catalog) if "ground_truth" in s
    ] + ddl.build_gold_statements(catalog)
    for statement in statements:
        spark.sql(statement)
    try:
        spark.sql(
            f"INSERT INTO {catalog}.ground_truth.injected_failures "
            "(failure_id, failure_type, transaction_key, installment_number, payment_id, "
            "expected_status, expected_break_point) "
            "VALUES ('F1', 'ITEM_ATRASADO', 'T1', 1, NULL, 'ATRASADO', 'S2_ITEM'), "
            "('F2', 'CREDITO_ORFAO', NULL, NULL, 'P1', 'ORFAO_CREDITO', 'S3_PAYMENT')"
        )
        spark.sql(
            f"INSERT INTO {catalog}.gold.{ITEM_TABLE} "
            "(transaction_key, installment_number, status, break_point) "
            "VALUES ('T1', 1, 'ATRASADO', 'S2_ITEM'), ('T2', 1, 'CONCILIADO', NULL)"
        )
        spark.sql(
            f"INSERT INTO {catalog}.gold.{PAYMENT_TABLE} (payment_id, status) "
            "VALUES ('P1', 'ORFAO_CREDITO')"
        )

        inputs = d.load_inputs(spark, catalog)

        assert sorted(r["failure_id"] for r in inputs.failures) == ["F1", "F2"]
        assert set(inputs.failures[0]) == set(d.FAILURE_COLUMNS)
        assert set(inputs.items[0]) == set(d.ITEM_READ_COLUMNS)
        assert set(inputs.payments[0]) == set(d.PAYMENT_READ_COLUMNS)
        report = d.validate_detection(*inputs)
        assert report.verdict == d.APPROVED
        assert report.total_injected == 2
        assert report.unattributed_flags == 0
    finally:
        for schema in ("ground_truth", "gold"):
            spark.sql(f"DROP SCHEMA IF EXISTS {catalog}.{schema} CASCADE")
