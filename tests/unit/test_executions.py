"""Testes do `ExecutionRecorder` (RECON-40 e RECON-58): as linhas que ele monta, as medidas, a
tentativa e o que grava no Spark local.

Usam o catálogo `spark_catalog` (o da sessão local) no lugar de `recon_dev`. A tabela local é
Parquet, não Delta; o acréscimo funciona igual, mas o `DESCRIBE DETAIL` (o tamanho da tabela) só
existe para Delta: aqui o tamanho vem de um leitor de mentira. Que a gravação concorrente de três
tarefas na mesma tabela Delta e o `DESCRIBE DETAIL` dentro do job funcionam só se prova no
Databricks.
"""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("pyspark")

from recon.pipeline.executions import SCHEMA, ExecutionRecorder, error_text  # noqa: E402
from recon.pipeline.executions_model import (  # noqa: E402
    ERROR_MESSAGE_LIMIT,
    EXECUTION_COLUMNS,
    TableMeasure,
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
        "size_reader": lambda table: None,  # a tabela local é Parquet: não há DESCRIBE DETAIL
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


def test_rows_without_measures_have_null_counts_sizes_and_duration():
    for row in recorder().rows("FINISHED", "SUCCESS", None):
        values = as_dict(row)
        for column in ("rows_read", "rows_written", "rows_quarantined", "rows_duplicate"):
            assert values[column] is None
        assert values["table_size_bytes"] is None
        assert values["duration_ms"] is None


def test_rows_carry_the_attempt_and_the_measures_of_each_table():
    rec = recorder()
    rec.attempt = 2
    measured = {
        "bronze.s2_settlement_lines": {"rows_read": 10, "duration_ms": 5},
        "silver.s3_bank_entries": {"rows_written": 7, "table_size_bytes": 900},
    }

    rows = {
        as_dict(row)["target_table"]: as_dict(row)
        for row in rec.rows("FINISHED", "SUCCESS", None, measured)
    }

    assert {row["attempt"] for row in rows.values()} == {2}
    assert rows["bronze.s2_settlement_lines"]["rows_read"] == 10
    assert rows["bronze.s2_settlement_lines"]["duration_ms"] == 5
    assert rows["bronze.s2_settlement_lines"]["rows_written"] is None
    assert rows["silver.s3_bank_entries"]["rows_written"] == 7
    assert rows["silver.s3_bank_entries"]["table_size_bytes"] == 900
    assert rows["silver.s2_settlement_lines"]["rows_written"] is None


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
    rec.finished(error=ValueError("S2_AUSENTE_APOS_PRAZO: 20000"))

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


# --- RECON-58: medidas, tamanho, duração e tentativa ---------------------------------------------

BRONZE_S2 = "bronze.s2_settlement_lines"
BRONZE_S3 = "bronze.s3_bank_entries"
SILVER_S2 = "silver.s2_settlement_lines"
SILVER_S3 = "silver.s3_bank_entries"


def capturing(rec):
    """Troca a gravação por uma lista: testa o que seria gravado, sem Spark."""
    captured = []
    rec._append = captured.extend
    return captured


def ticking_monotonic(*values):
    ticks = iter(values)
    return lambda: next(ticks)


def by_table(captured):
    return {as_dict(row)["target_table"]: as_dict(row) for row in captured}


def test_a_success_records_the_measures_of_each_table_and_the_size_after_the_task():
    rec = recorder(task="ingest_s2_s3", size_reader=lambda table: len(table) * 1000)
    captured = capturing(rec)
    rec._started_at = 0.0

    rec.finished(
        {
            BRONZE_S2: TableMeasure(duration_ms=1200, rows_read=50, rows_written=48),
            BRONZE_S3: TableMeasure(duration_ms=800, rows_read=30, rows_written=30),
            SILVER_S2: TableMeasure(
                duration_ms=3000, rows_read=48, rows_written=48, rows_duplicate=3
            ),
            SILVER_S3: TableMeasure(duration_ms=900, rows_read=30, rows_written=31),
        }
    )

    rows = by_table(captured)
    assert {row["status"] for row in rows.values()} == {"SUCCESS"}
    assert rows[BRONZE_S2]["rows_read"] == 50
    assert rows[BRONZE_S2]["rows_written"] == 48
    assert rows[BRONZE_S2]["rows_duplicate"] is None
    assert rows[SILVER_S2]["rows_duplicate"] == 3
    assert rows[SILVER_S3]["rows_written"] == 31
    assert rows[SILVER_S2]["duration_ms"] == 3000
    assert rows[BRONZE_S3]["table_size_bytes"] == len(BRONZE_S3) * 1000
    assert {row["rows_quarantined"] for row in rows.values()} == {None}


def test_the_size_is_not_read_for_the_generation_which_has_no_table():
    asked = []
    rec = recorder(task="generate_debit", size_reader=lambda table: asked.append(table) or 1)
    captured = capturing(rec)
    rec._started_at = 0.0

    rec.finished({None: TableMeasure(duration_ms=4000)})

    (row,) = [as_dict(r) for r in captured]
    assert asked == []
    assert row["table_size_bytes"] is None
    assert row["duration_ms"] == 4000
    assert row["status"] == "SUCCESS"


def test_a_failure_to_read_the_size_records_null_warns_and_does_not_fail(capsys):
    def broken(table):
        raise RuntimeError("DESCRIBE DETAIL indisponível")

    rec = recorder(task="build_gold", size_reader=broken)
    captured = capturing(rec)
    rec._started_at = 0.0

    rec.finished(
        {
            "gold.item_reconciliation": TableMeasure(duration_ms=10, rows_written=5),
            "gold.payment_reconciliation": TableMeasure(duration_ms=20, rows_written=2),
        }
    )

    rows = by_table(captured)
    assert {row["status"] for row in rows.values()} == {"SUCCESS"}
    assert {row["table_size_bytes"] for row in rows.values()} == {None}
    assert rows["gold.item_reconciliation"]["rows_written"] == 5
    output = capsys.readouterr().out
    assert "não mediu o tamanho de gold.item_reconciliation (RuntimeError)" in output
    assert "não mediu o tamanho de gold.payment_reconciliation (RuntimeError)" in output


def test_a_size_reader_that_finds_no_table_gives_null():
    rec = recorder(task="build_gold", size_reader=lambda table: None)
    captured = capturing(rec)
    rec._started_at = 0.0

    rec.finished(
        {
            "gold.item_reconciliation": TableMeasure(duration_ms=1),
            "gold.payment_reconciliation": TableMeasure(duration_ms=1),
        }
    )

    assert {as_dict(row)["table_size_bytes"] for row in captured} == {None}


def test_describe_detail_is_the_default_way_to_read_the_size():
    statements = []

    class DetailSpark:
        def sql(self, statement):
            statements.append(statement)
            return SimpleNamespace(first=lambda: {"sizeInBytes": 7307175})

    rec = recorder(DetailSpark(), task="build_gold", size_reader=None)
    captured = capturing(rec)
    rec._started_at = 0.0

    rec.finished(
        {
            "gold.item_reconciliation": TableMeasure(duration_ms=1),
            "gold.payment_reconciliation": TableMeasure(duration_ms=1),
        }
    )

    assert statements == [
        f"DESCRIBE DETAIL {CATALOG}.gold.item_reconciliation",
        f"DESCRIBE DETAIL {CATALOG}.gold.payment_reconciliation",
    ]
    assert {as_dict(row)["table_size_bytes"] for row in captured} == {7307175}


def test_a_table_the_task_did_not_measure_falls_back_to_the_total_time_and_warns(capsys):
    rec = recorder(task="build_gold", size_reader=lambda table: 1)
    captured = capturing(rec)
    rec._started_at = 100.0
    rec.monotonic = ticking_monotonic(103.0)

    rec.finished({"gold.item_reconciliation": TableMeasure(duration_ms=10, rows_written=5)})

    rows = by_table(captured)
    assert rows["gold.item_reconciliation"]["duration_ms"] == 10
    assert rows["gold.payment_reconciliation"]["duration_ms"] == 3000
    assert rows["gold.payment_reconciliation"]["rows_written"] is None
    assert "build_gold não mediu gold.payment_reconciliation" in capsys.readouterr().out


def test_a_measure_for_a_table_the_task_did_not_declare_is_ignored_and_warns(capsys):
    rec = recorder(task="build_gold", size_reader=lambda table: 1)
    captured = capturing(rec)
    rec._started_at = 0.0

    rec.finished(
        {
            "gold.item_reconciliation": TableMeasure(duration_ms=1),
            "gold.payment_reconciliation": TableMeasure(duration_ms=1),
            "gold.outra": TableMeasure(duration_ms=9, rows_written=99),
        }
    )

    assert len(captured) == 2
    assert 99 not in {as_dict(row)["rows_written"] for row in captured}
    assert "build_gold mediu gold.outra, que não declarou" in capsys.readouterr().out


def test_finishing_without_measures_records_success_with_the_total_time_and_warns(capsys):
    rec = recorder(task="build_gold", size_reader=lambda table: 1)
    captured = capturing(rec)
    rec._started_at = 50.0
    rec.monotonic = ticking_monotonic(51.5)

    rec.finished()

    assert {as_dict(row)["status"] for row in captured} == {"SUCCESS"}
    assert {as_dict(row)["duration_ms"] for row in captured} == {1500}
    assert "não mediu gold.item_reconciliation" in capsys.readouterr().out


def test_a_failure_records_the_time_since_the_start_and_no_counts_or_sizes():
    rec = recorder(
        task="build_gold",
        job_run_id=None,
        monotonic=ticking_monotonic(100.0, 104.25),
        size_reader=lambda table: pytest.fail("não deve medir o tamanho de uma tarefa que falhou"),
    )
    captured = capturing(rec)
    rec.started()

    rec.finished(error=ValueError("erro da tarefa"))

    failed = [as_dict(row) for row in captured if as_dict(row)["phase"] == "FINISHED"]
    assert [row["status"] for row in failed] == ["FAILED", "FAILED"]
    assert {row["duration_ms"] for row in failed} == {4250}
    for column in ("rows_read", "rows_written", "rows_duplicate", "table_size_bytes"):
        assert {row[column] for row in failed} == {None}
    assert {row["error_message"] for row in failed} == {"ValueError: erro da tarefa"}


def test_the_started_rows_do_not_carry_duration_or_counts(spark, ops_executions):
    rec = recorder(spark, task="build_gold")

    rec.started()

    for row in stored(spark):
        assert row["phase"] == "STARTED"
        for column in ("duration_ms", "rows_read", "rows_written", "table_size_bytes"):
            assert row[column] is None


def test_the_first_attempt_is_one_and_it_is_stored_in_every_row(spark, ops_executions):
    rec = recorder(spark, task="build_gold")

    rec.started()
    rec.finished({})

    assert rec.attempt == 1
    assert {r["attempt"] for r in stored(spark)} == {1}


def test_a_retry_of_the_same_task_in_the_same_run_is_the_next_attempt(spark, ops_executions):
    first = recorder(spark, task="build_gold")
    first.started()
    first.finished(error=ValueError("falhou"))

    second = recorder(spark, task="build_gold")
    second.started()
    second.finished({})

    third = recorder(spark, task="build_gold")
    third.started()

    assert (first.attempt, second.attempt, third.attempt) == (1, 2, 3)
    attempts = {(r["phase"], r["status"], r["attempt"]) for r in stored(spark)}
    assert ("FINISHED", "FAILED", 1) in attempts
    assert ("FINISHED", "SUCCESS", 2) in attempts
    assert ("STARTED", None, 3) in attempts


def test_the_attempt_counts_only_the_same_task_in_the_same_run(spark, ops_executions):
    recorder(spark, task="build_gold").started()
    recorder(spark, task="build_gold").started()

    other_task = recorder(spark, task="ingest_s1")
    other_run = recorder(spark, task="build_gold", job_run_id="23")
    other_task.started()
    other_run.started()

    assert other_task.attempt == 1
    assert other_run.attempt == 1


def test_without_a_job_run_id_the_attempt_is_null_and_the_table_is_not_read():
    class NoReads:
        def table(self, name):
            raise AssertionError("não deve ler a tabela sem job_run_id")

    rec = recorder(NoReads(), task="build_gold", job_run_id=None)
    captured = capturing(rec)

    rec.started()

    assert rec.attempt is None
    assert {as_dict(row)["attempt"] for row in captured} == {None}


def test_if_the_attempt_cannot_be_read_nothing_is_recorded_and_the_error_goes_up():
    class Broken:
        def table(self, name):
            raise RuntimeError("tabela ilegível")

    rec = recorder(Broken(), task="build_gold")
    captured = capturing(rec)

    with pytest.raises(RuntimeError, match="tabela ilegível"):
        rec.started()

    assert captured == []


def test_rows_already_in_the_table_without_attempt_do_not_break_the_count(spark, ops_executions):
    # Linhas de antes da RECON-58 ficam com `attempt` nulo; a primeira tentativa nova é a 1.
    spark.sql(
        f"INSERT INTO {TABLE} VALUES ('11', '22', 'build_gold', 'GOLD', NULL, "
        "'gold.item_reconciliation', DATE'2026-12-08', 'STARTED', NULL, "
        "TIMESTAMP'2026-12-18 13:00:00', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL)"
    )
    rec = recorder(spark, task="build_gold")

    rec.started()

    assert rec.attempt == 1
