"""Testes da tarefa `build_gold` (RECON-39): ordem das etapas, porta de falha e saída.

Usa a Silver gravada no Spark local (tabelas Parquet com o nome das views `_current`). O `MERGE`
do Delta não roda aqui: `gold.merge_into` é trocado por um registro das chamadas, e o que ele
faz de verdade é provado no Databricks. A tarefa passa pelo runner de verdade, então cada teste
com Spark também grava na `ops.executions` local (RECON-40).
"""

from datetime import date

import pytest

pytest.importorskip("pyspark")

from gold_support import (  # noqa: E402
    CAPTURED_ON_TUESDAY,
    PAID_ON_WEDNESDAY,
    event,
    payment_of,
    s2_line,
    s3_entry,
    silver_tables,
)

from recon.pipeline import gold  # noqa: E402
from recon.pipeline import gold_model as model  # noqa: E402
from recon.runner import run_task  # noqa: E402

CATALOG = "spark_catalog"


@pytest.fixture(autouse=True)
def _executions_table(request):
    """Cria a `ops.executions` local nos testes que usam Spark (o runner grava nela)."""
    if "spark" in request.fixturenames:
        request.getfixturevalue("ops_executions")


def recorded(spark):
    """O que a `ops.executions` tem: (fase, status, tabela), em ordem estável."""
    rows = spark.table(f"{CATALOG}.ops.executions").collect()
    return sorted((r["phase"], r["status"] or "", r["target_table"]) for r in rows)


@pytest.fixture
def silver(spark):
    """Grava a Silver da amostra e a apaga no fim; devolve a função que a grava."""

    def write(**sources):
        spark.sql("DROP SCHEMA IF EXISTS silver CASCADE")
        spark.sql("CREATE SCHEMA silver")
        for name, (schema, data) in silver_tables(**sources).items():
            spark.createDataFrame(data, schema).write.saveAsTable(f"silver.{name}")

    yield write
    spark.sql("DROP SCHEMA IF EXISTS silver CASCADE")
    spark.sql("DROP SCHEMA IF EXISTS gold CASCADE")


@pytest.fixture
def merges(monkeypatch):
    """Troca o `MERGE` por um registro: tabela, linhas e chave de cada chamada."""
    calls = []

    def fake(spark, table, source, keys):
        calls.append((table, source.count(), list(keys), source.columns))
        return {"inserted": source.count(), "updated": 0}

    monkeypatch.setattr(gold, "merge_into", fake)
    return calls


def settled():
    return {
        "events": [event("1", CAPTURED_ON_TUESDAY), event("2", CAPTURED_ON_TUESDAY)],
        "s2": [s2_line("1", PAID_ON_WEDNESDAY), s2_line("2", PAID_ON_WEDNESDAY)],
        "s3": [s3_entry(payment_of(PAID_ON_WEDNESDAY), "198.00", PAID_ON_WEDNESDAY)],
    }


def run(spark, reference_date="2026-12-02"):
    run_task(spark, task_name="build_gold", catalog=CATALOG, reference_date=reference_date)


def test_creates_the_gold_then_merges_the_items_then_the_payments(spark, silver, merges):
    silver(**settled())

    run(spark)

    assert spark.catalog.tableExists("spark_catalog.gold.item_reconciliation")
    assert spark.catalog.tableExists("spark_catalog.gold.payment_reconciliation")
    assert [(table, rows, keys) for table, rows, keys, _ in merges] == [
        (
            "spark_catalog.gold.item_reconciliation",
            2,
            ["transaction_key", "installment_number"],
        ),
        ("spark_catalog.gold.payment_reconciliation", 1, ["payment_id"]),
    ]


def test_merges_only_the_declared_columns_of_each_table(spark, silver, merges):
    silver(**settled())

    run(spark)

    item_columns = [name for name, _ in model.ITEM_COLUMNS]
    payment_columns = [name for name, _ in model.PAYMENT_COLUMNS]
    assert [columns for *_, columns in merges] == [item_columns, payment_columns]
    assert "unhandled_reason" not in item_columns + payment_columns


def test_prints_the_evaluated_status_and_the_merge_result(spark, silver, merges, capsys):
    silver(**settled())

    run(spark)

    output = capsys.readouterr().out
    assert "Data de referência: 2026-12-02" in output
    assert "item_reconciliation: 2 avaliado(s) {'CONCILIADO': 2}" in output
    assert "item_reconciliation: 2 inserido(s), 0 atualizado(s)" in output
    assert "payment_reconciliation: 1 avaliado(s) {'CONCILIADO': 1}" in output


def test_pending_items_are_written_as_pending(spark, silver, merges, capsys):
    silver(events=[event("1", CAPTURED_ON_TUESDAY)])

    run(spark, reference_date="2026-12-01")

    assert "item_reconciliation: 1 avaliado(s) {'PENDENTE_LIQUIDACAO': 1}" in (
        capsys.readouterr().out
    )
    assert [rows for _, rows, _, _ in merges] == [1, 0]


def test_an_unhandled_case_stops_the_task_before_any_merge(spark, silver, merges):
    silver(**settled() | {"s3": []})

    with pytest.raises(gold.UnhandledCasesError, match="nada foi gravado"):
        run(spark, reference_date="2026-12-04")

    assert merges == []


@pytest.mark.parametrize("text", ["2026-13-01", "01/12/2026", "hoje"])
def test_an_invalid_reference_date_stops_before_touching_spark(text):
    class Untouched:
        def __getattr__(self, name):
            raise AssertionError(f"não devia usar o Spark ({name})")

    with pytest.raises(ValueError, match="reference_date inválido"):
        run_task(Untouched(), task_name="build_gold", catalog=CATALOG, reference_date=text)


def test_the_reference_date_is_the_parameter_not_the_clock(spark, silver, merges, capsys):
    silver(events=[event("1", CAPTURED_ON_TUESDAY)])

    run(spark, reference_date="2026-12-01")
    first = capsys.readouterr().out
    run(spark, reference_date="2026-12-03")
    second = capsys.readouterr().out

    assert f"Data de referência: {date(2026, 12, 1)}" in first
    assert f"Data de referência: {date(2026, 12, 3)}" in second


def test_the_run_is_recorded_as_started_and_finished_for_each_gold_table(spark, silver, merges):
    silver(**settled())

    run_task(
        spark,
        task_name="build_gold",
        catalog=CATALOG,
        reference_date="2026-12-02",
        job_id="11",
        job_run_id="22",
    )

    assert recorded(spark) == [
        ("FINISHED", "SUCCESS", "gold.item_reconciliation"),
        ("FINISHED", "SUCCESS", "gold.payment_reconciliation"),
        ("STARTED", "", "gold.item_reconciliation"),
        ("STARTED", "", "gold.payment_reconciliation"),
    ]
    rows = spark.table(f"{CATALOG}.ops.executions").collect()
    assert {(r["job_id"], r["job_run_id"], r["task_key"]) for r in rows} == {
        ("11", "22", "build_gold")
    }
    assert {r["reference_date"] for r in rows} == {date(2026, 12, 2)}


def finished_by_table(spark):
    """As linhas FINISHED da `ops.executions` local, por tabela de destino."""
    rows = spark.table(f"{CATALOG}.ops.executions").filter("phase = 'FINISHED'").collect()
    return {row["target_table"]: row for row in rows}


def test_the_finished_rows_carry_what_was_evaluated_and_what_the_merge_wrote(spark, silver, merges):
    silver(**settled())

    run(spark)

    rows = finished_by_table(spark)
    item, payment = rows["gold.item_reconciliation"], rows["gold.payment_reconciliation"]
    assert (item["rows_read"], item["rows_written"]) == (2, 2)
    assert (payment["rows_read"], payment["rows_written"]) == (1, 1)
    assert item["rows_duplicate"] is None
    assert item["rows_quarantined"] is None
    assert item["duration_ms"] >= 0
    assert payment["duration_ms"] >= 0


def test_the_rows_written_are_the_inserted_plus_the_updated_of_the_merge(
    spark, silver, monkeypatch
):
    silver(**settled())
    monkeypatch.setattr(gold, "merge_into", lambda *args: {"inserted": 1, "updated": 4})

    run(spark)

    rows = finished_by_table(spark)
    assert rows["gold.item_reconciliation"]["rows_written"] == 5
    assert rows["gold.payment_reconciliation"]["rows_written"] == 5
    assert rows["gold.item_reconciliation"]["rows_read"] == 2


def test_a_table_that_cannot_be_sized_is_recorded_without_size_and_the_task_still_succeeds(
    spark, silver, merges, capsys
):
    # A Gold local é Parquet: o `DESCRIBE DETAIL` só existe no Delta, então o tamanho fica nulo.
    silver(**settled())

    run(spark)

    rows = finished_by_table(spark)
    assert {row["status"] for row in rows.values()} == {"SUCCESS"}
    assert {row["table_size_bytes"] for row in rows.values()} == {None}
    assert "não mediu o tamanho de gold.item_reconciliation" in capsys.readouterr().out


def test_a_failed_run_records_the_duration_and_no_counts(spark, silver, merges):
    silver(**settled() | {"s3": []})

    with pytest.raises(gold.UnhandledCasesError):
        run(spark, reference_date="2026-12-04")

    for row in finished_by_table(spark).values():
        assert row["status"] == "FAILED"
        assert row["duration_ms"] >= 0
        assert (row["rows_read"], row["rows_written"], row["table_size_bytes"]) == (None,) * 3


def test_a_retry_in_the_same_run_is_attempt_two(spark, silver, merges):
    silver(**settled() | {"s3": []})
    arguments = {"task_name": "build_gold", "catalog": CATALOG, "job_id": "11", "job_run_id": "22"}

    with pytest.raises(gold.UnhandledCasesError):
        run_task(spark, reference_date="2026-12-04", **arguments)
    silver(**settled())
    run_task(spark, reference_date="2026-12-02", **arguments)

    rows = spark.table(f"{CATALOG}.ops.executions").collect()
    assert {(r["phase"], r["status"], r["attempt"]) for r in rows} == {
        ("STARTED", None, 1),
        ("FINISHED", "FAILED", 1),
        ("STARTED", None, 2),
        ("FINISHED", "SUCCESS", 2),
    }


def test_an_unhandled_case_is_recorded_as_failed_with_its_reason(spark, silver, merges):
    silver(**settled() | {"s3": []})

    with pytest.raises(gold.UnhandledCasesError):
        run(spark, reference_date="2026-12-04")

    assert [phase_status[:2] for phase_status in recorded(spark)] == [
        ("FINISHED", "FAILED"),
        ("FINISHED", "FAILED"),
        ("STARTED", ""),
        ("STARTED", ""),
    ]
    failed = [r for r in spark.table(f"{CATALOG}.ops.executions").collect() if r["status"]]
    assert all("nada foi gravado" in r["error_message"] for r in failed)


def test_an_empty_reference_date_is_recorded_as_started_then_failed(spark, silver, merges):
    silver(**settled())

    with pytest.raises(ValueError, match="reference_date inválido"):
        run(spark, reference_date="")

    assert [phase_status[:2] for phase_status in recorded(spark)] == [
        ("FINISHED", "FAILED"),
        ("FINISHED", "FAILED"),
        ("STARTED", ""),
        ("STARTED", ""),
    ]
