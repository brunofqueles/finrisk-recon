"""Testes da tarefa `build_gold` (RECON-39): ordem das etapas, porta de falha e saída.

Usa a Silver gravada no Spark local (tabelas Parquet com o nome das views `_current`). O `MERGE`
do Delta não roda aqui: `gold.merge_into` é trocado por um registro das chamadas, e o que ele
faz de verdade é provado no Databricks.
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


@pytest.mark.parametrize("text", ["", "2026-13-01", "01/12/2026", "hoje"])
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
