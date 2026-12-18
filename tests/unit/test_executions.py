"""Testes do `ExecutionRecorder` (RECON-40): as linhas que ele monta e o que grava no Spark local.

Usam o catálogo `spark_catalog` (o da sessão local) no lugar de `recon_dev`. A tabela local é
Parquet, não Delta; o acréscimo funciona igual. Que a gravação concorrente de três tarefas na mesma
tabela Delta funciona só se prova no Databricks.
"""

from datetime import UTC, date, datetime, timedelta

import pytest

pytest.importorskip("pyspark")

from recon.pipeline.executions import SCHEMA, ExecutionRecorder, error_text  # noqa: E402
from recon.pipeline.executions_model import (  # noqa: E402
    ERROR_MESSAGE_LIMIT,
    EXECUTION_COLUMNS,
    targets_for,
)

CATALOG = "spark_catalog"
TABLE = f"{CATALOG}.ops.executions"
START = datetime(2026, 12, 18, 13, 0, 0, tzinfo=UTC)


def ticking_clock():
    """Um instante novo a cada chamada: 13:00:00, 13:00:01, ..."""
    ticks = iter(START + timedelta(seconds=n) for n in range(100))
    return lambda: next(ticks)


def recorder(spark=None, task="ingest_s2_s3", **kwargs):
    arguments = {
        "reference_date": date(2026, 12, 8),
        "job_id": "11",
        "job_run_id": "22",
        "clock": ticking_clock(),
    } | kwargs
    return ExecutionRecorder(spark, CATALOG, task, targets=targets_for(task), **arguments)


def as_dict(row):
    return dict(zip([name for name, _ in EXECUTION_COLUMNS], row, strict=True))


def stored(spark):
    return [row.asDict() for row in spark.table(TABLE).collect()]


def test_the_spark_schema_has_the_columns_of_the_model_in_order():
    assert [field.name for field in SCHEMA.fields] == [name for name, _ in EXECUTION_COLUMNS]
    assert all(field.nullable for field in SCHEMA.fields)


def test_started_rows_have_one_line_per_target_and_no_status():
    rows = [as_dict(row) for row in recorder().rows("STARTED", None, None)]

    assert [row["target_table"] for row in rows] == [
        "bronze.s2_settlement_lines",
        "bronze.s3_bank_entries",
        "silver.s2_settlement_lines",
        "silver.s3_bank_entries",
    ]
    assert {row["phase"] for row in rows} == {"STARTED"}
    assert {row["status"] for row in rows} == {None}
    assert {row["event_ts"] for row in rows} == {START}


def test_rows_carry_the_identification_of_the_run():
    (row,) = [as_dict(r) for r in recorder(task="generate_debit").rows("STARTED", None, None)]

    assert row["job_id"] == "11"
    assert row["job_run_id"] == "22"
    assert row["task_key"] == "generate_debit"
    assert row["reference_date"] == date(2026, 12, 8)
    assert (row["stage"], row["source"], row["target_table"]) == ("GENERATION", None, None)


def test_counts_and_sizes_stay_null_until_the_telemetry_story():
    for row in recorder().rows("FINISHED", "SUCCESS", None):
        values = as_dict(row)
        for column in ("rows_read", "rows_written", "rows_quarantined", "rows_duplicate"):
            assert values[column] is None
        assert values["table_size_bytes"] is None


def test_each_call_takes_a_new_instant_and_all_rows_of_a_call_share_it():
    rec = recorder()

    first = {as_dict(row)["event_ts"] for row in rec.rows("STARTED", None, None)}
    second = {as_dict(row)["event_ts"] for row in rec.rows("FINISHED", "SUCCESS", None)}

    assert first == {START}
    assert second == {START + timedelta(seconds=1)}


def test_the_error_text_has_the_type_and_is_truncated():
    assert error_text(ValueError("campo inválido")) == "ValueError: campo inválido"
    assert len(error_text(RuntimeError("x" * 5000))) == ERROR_MESSAGE_LIMIT


def test_started_then_finished_are_appended_to_the_table(spark, ops_executions):
    rec = recorder(spark)

    rec.started()
    rec.finished()

    rows = stored(spark)
    assert len(rows) == 8
    assert sorted({(r["phase"], r["status"]) for r in rows}, key=str) == [
        ("FINISHED", "SUCCESS"),
        ("STARTED", None),
    ]
    assert {r["job_run_id"] for r in rows} == {"22"}
    assert {r["task_key"] for r in rows} == {"ingest_s2_s3"}
    assert {r["error_message"] for r in rows} == {None}


def test_a_failure_is_recorded_with_the_error(spark, ops_executions):
    rec = recorder(spark, task="build_gold")

    rec.started()
    rec.finished(ValueError("S2_AUSENTE_APOS_PRAZO: 20000"))

    failed = [r for r in stored(spark) if r["phase"] == "FINISHED"]
    assert [(r["target_table"], r["status"]) for r in failed] == [
        ("gold.item_reconciliation", "FAILED"),
        ("gold.payment_reconciliation", "FAILED"),
    ]
    assert {r["error_message"] for r in failed} == {"ValueError: S2_AUSENTE_APOS_PRAZO: 20000"}


def test_runs_accumulate_and_nothing_is_overwritten(spark, ops_executions):
    recorder(spark, task="build_gold").started()
    recorder(spark, task="build_gold", job_run_id="23").started()

    assert sorted(r["job_run_id"] for r in stored(spark)) == ["22", "22", "23", "23"]


def test_a_missing_reference_date_and_job_ids_are_stored_as_null(spark, ops_executions):
    recorder(
        spark, task="generate_debit", reference_date=None, job_id=None, job_run_id=None
    ).started()

    (row,) = stored(spark)
    assert row["reference_date"] is None
    assert row["job_id"] is None
    assert row["job_run_id"] is None
