"""Testes do modelo da `ops.executions`: colunas da seção 7.1, destinos de cada tarefa (RECON-40) e
as medidas da O1 (RECON-58)."""

import importlib.util
import re

import pytest

from recon.pipeline import ddl
from recon.pipeline.executions_model import (
    EXECUTION_COLUMNS,
    EXECUTIONS_TABLE,
    STAGES,
    TASK_TARGETS,
    TableMeasure,
    elapsed_ms,
    missing_columns,
    targets_for,
)

DATA_TASKS = {"generate_debit", "ingest_s4", "ingest_s1", "ingest_s2_s3", "build_gold"}
CREATED_TABLE = re.compile(r"CREATE TABLE IF NOT EXISTS recon_dev\.(\S+) ")


def created_tables(statements):
    return {CREATED_TABLE.match(s).group(1) for s in statements if CREATED_TABLE.match(s)}


def test_the_table_is_ops_executions():
    assert EXECUTIONS_TABLE == "ops.executions"


def test_columns_follow_section_7_1_of_the_data_model():
    assert EXECUTION_COLUMNS == (
        ("job_id", "STRING"),
        ("job_run_id", "STRING"),
        ("task_key", "STRING"),
        ("stage", "STRING"),
        ("source", "STRING"),
        ("target_table", "STRING"),
        ("reference_date", "DATE"),
        ("phase", "STRING"),
        ("status", "STRING"),
        ("event_ts", "TIMESTAMP"),
        ("rows_read", "BIGINT"),
        ("rows_written", "BIGINT"),
        ("rows_quarantined", "BIGINT"),
        ("rows_duplicate", "BIGINT"),
        ("table_size_bytes", "BIGINT"),
        ("error_message", "STRING"),
        ("attempt", "BIGINT"),
        ("duration_ms", "BIGINT"),
    )


def test_the_columns_of_the_first_version_stay_first_so_old_tables_can_be_extended():
    names = [name for name, _ in EXECUTION_COLUMNS]

    assert names[:16] == [
        "job_id",
        "job_run_id",
        "task_key",
        "stage",
        "source",
        "target_table",
        "reference_date",
        "phase",
        "status",
        "event_ts",
        "rows_read",
        "rows_written",
        "rows_quarantined",
        "rows_duplicate",
        "table_size_bytes",
        "error_message",
    ]
    assert names[16:] == ["attempt", "duration_ms"]


def test_missing_columns_of_a_table_that_has_the_first_sixteen():
    names = [name for name, _ in EXECUTION_COLUMNS][:16]

    assert missing_columns(names) == (("attempt", "BIGINT"), ("duration_ms", "BIGINT"))


def test_missing_columns_of_a_table_that_is_complete_is_empty():
    assert missing_columns([name for name, _ in EXECUTION_COLUMNS]) == ()


def test_missing_columns_ignores_the_case_of_the_names():
    names = [name.upper() for name, _ in EXECUTION_COLUMNS][:17]

    assert missing_columns(names) == (("duration_ms", "BIGINT"),)


@pytest.mark.parametrize(
    "existing",
    [
        ["job_run_id", "job_id"],  # fora de ordem
        ["job_id", "job_run_id", "coluna_a_mais"],  # coluna que o modelo não tem
        [name for name, _ in EXECUTION_COLUMNS] + ["coluna_a_mais"],  # a mais, depois das do modelo
    ],
)
def test_missing_columns_refuses_a_table_that_is_not_the_start_of_the_model(existing):
    with pytest.raises(ValueError, match="não são o começo das do modelo"):
        missing_columns(existing)


def test_a_measure_defaults_to_nothing_measured():
    measure = TableMeasure()

    assert (measure.duration_ms, measure.rows_read) == (None, None)
    assert (measure.rows_written, measure.rows_duplicate) == (None, None)


def test_elapsed_ms_is_the_rounded_difference_in_milliseconds():
    assert elapsed_ms(10.0, lambda: 12.3456) == 2346
    assert elapsed_ms(10.0, lambda: 10.0) == 0


def test_only_the_data_tasks_record():
    assert set(TASK_TARGETS) == DATA_TASKS
    for task_name in ("smoke", "init_landing", "nao_existe"):
        assert targets_for(task_name) == ()


@pytest.mark.parametrize("task_name", sorted(DATA_TASKS))
def test_every_recording_task_exists_as_a_task_module(task_name):
    assert importlib.util.find_spec(f"recon.tasks.{task_name}") is not None


@pytest.mark.parametrize("task_name", sorted(DATA_TASKS))
def test_stages_are_the_four_of_the_model_and_tables_have_no_catalog(task_name):
    for target in targets_for(task_name):
        assert target.stage in STAGES
        if target.table is not None:
            schema, name = target.table.split(".")
            assert schema in ("bronze", "silver", "gold")
            assert name


def test_generation_has_no_table_and_no_single_source():
    (target,) = targets_for("generate_debit")

    assert (target.stage, target.source, target.table) == ("GENERATION", None, None)


def test_gold_has_the_two_tables_and_no_source():
    assert [(t.stage, t.source, t.table) for t in targets_for("build_gold")] == [
        ("GOLD", None, "gold.item_reconciliation"),
        ("GOLD", None, "gold.payment_reconciliation"),
    ]


@pytest.mark.parametrize(
    ("task_name", "sources"),
    [
        ("ingest_s4", ["S4"] * 3),
        ("ingest_s1", ["S1"]),
        ("ingest_s2_s3", ["S2", "S3"]),
    ],
)
def test_ingestion_records_the_bronze_before_the_silver(task_name, sources):
    targets = targets_for(task_name)

    assert [t.stage for t in targets] == ["BRONZE"] * len(sources) + ["SILVER"] * len(sources)
    assert [t.source for t in targets] == sources * 2
    assert all(t.table.startswith("bronze.") for t in targets[: len(sources)])
    assert all(t.table.startswith("silver.") for t in targets[len(sources) :])


@pytest.mark.parametrize(
    ("task_name", "build_ddl"),
    [
        ("ingest_s4", ddl.build_statements),
        ("ingest_s1", ddl.build_gateway_statements),
        ("ingest_s2_s3", ddl.build_settlement_statements),
        ("build_gold", ddl.build_gold_statements),
    ],
)
def test_the_tables_of_a_task_are_the_ones_its_ddl_creates(task_name, build_ddl):
    # Quem acrescentar uma tabela a uma tarefa tem de acrescentá-la aqui também.
    declared = {t.table for t in targets_for(task_name)}

    assert declared == created_tables(build_ddl("recon_dev"))
