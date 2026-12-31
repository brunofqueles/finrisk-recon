"""Testes do DDL do `landing`, do `ops` e do `ground_truth`: forma e idempotência do SQL, e a
migração da `ops.executions` que já existe (RECON-58)."""

from types import SimpleNamespace

import pytest

from recon.pipeline.executions_model import EXECUTION_COLUMNS
from recon.runner import TaskContext
from recon.tasks import init_landing

ALL_COLUMNS = [name for name, _ in EXECUTION_COLUMNS]
FIRST_VERSION_COLUMNS = ALL_COLUMNS[:16]


class RecordingSpark:
    """Guarda o SQL recebido. `executions_columns` são as colunas que a tabela já tem."""

    def __init__(self, executions_columns=None):
        self.statements = []
        self.read_tables = []
        self.executions_columns = ALL_COLUMNS if executions_columns is None else executions_columns

    def sql(self, statement):
        self.statements.append(statement)

    def table(self, name):
        self.read_tables.append(name)
        return SimpleNamespace(columns=self.executions_columns)


def test_every_statement_is_idempotent():
    for statement in init_landing.build_statements("recon_dev"):
        assert " IF NOT EXISTS " in statement


def test_creates_one_volume_per_source():
    statements = init_landing.build_statements("recon_dev")

    volumes = [s for s in statements if s.startswith("CREATE VOLUME") and ".landing." in s]
    assert volumes == [
        "CREATE VOLUME IF NOT EXISTS recon_dev.landing.s1_gateway",
        "CREATE VOLUME IF NOT EXISTS recon_dev.landing.s2_liquidacao",
        "CREATE VOLUME IF NOT EXISTS recon_dev.landing.s3_extrato",
        "CREATE VOLUME IF NOT EXISTS recon_dev.landing.s4_cadastros",
    ]


def test_creates_the_volume_of_the_streaming_checkpoints_after_its_schema():
    statements = init_landing.build_statements("recon_dev")

    schema = "CREATE SCHEMA IF NOT EXISTS recon_dev.ops"
    volume = "CREATE VOLUME IF NOT EXISTS recon_dev.ops.checkpoints"
    assert statements.count(schema) == 1
    assert statements.count(volume) == 1
    assert statements.index(schema) < statements.index(volume)


def test_schema_comes_before_what_lives_in_it():
    statements = init_landing.build_statements("recon_dev")

    def position(prefix):
        return next(i for i, s in enumerate(statements) if s.startswith(prefix))

    assert position("CREATE SCHEMA IF NOT EXISTS recon_dev.landing") < position("CREATE VOLUME")
    assert position("CREATE SCHEMA IF NOT EXISTS recon_dev.ops") < position(
        "CREATE TABLE IF NOT EXISTS recon_dev.ops.executions"
    )
    assert position("CREATE SCHEMA IF NOT EXISTS recon_dev.ground_truth") < position(
        "CREATE TABLE IF NOT EXISTS recon_dev.ground_truth.injected_failures"
    )


def test_injected_failures_has_the_columns_of_the_data_model():
    (table,) = [s for s in init_landing.build_statements("recon_dev") if "injected_failures" in s]

    assert "CREATE TABLE IF NOT EXISTS recon_dev.ground_truth.injected_failures" in table
    for column in (
        "failure_id STRING",
        "expected_difference_amount DECIMAL(18,2)",
        "seed BIGINT",
        "reference_date DATE",
        "injected_at TIMESTAMP",
    ):
        assert column in table


def test_the_executions_table_has_the_columns_of_the_data_model():
    (table,) = [s for s in init_landing.build_statements("recon_dev") if ".ops.executions" in s]

    assert table.startswith("CREATE TABLE IF NOT EXISTS recon_dev.ops.executions (")
    for column in (
        "job_id STRING",
        "job_run_id STRING",
        "task_key STRING",
        "stage STRING",
        "source STRING",
        "target_table STRING",
        "reference_date DATE",
        "phase STRING",
        "status STRING",
        "event_ts TIMESTAMP",
        "rows_read BIGINT",
        "table_size_bytes BIGINT",
        "error_message STRING",
        "attempt BIGINT",
        "duration_ms BIGINT",
    ):
        assert column in table


def test_uses_the_catalog_of_the_context():
    spark = RecordingSpark()

    init_landing.run(spark, TaskContext(catalog="recon_qa"))

    assert spark.statements == init_landing.build_statements("recon_qa")
    assert all("recon_qa." in s for s in spark.statements)
    assert spark.read_tables == ["recon_qa.ops.executions"]


def test_a_table_of_the_first_version_gets_the_new_columns_added():
    spark = RecordingSpark(executions_columns=FIRST_VERSION_COLUMNS)

    init_landing.run(spark, TaskContext(catalog="recon_dev"))

    create = init_landing.build_statements("recon_dev")
    assert spark.statements == [
        *create,
        "ALTER TABLE recon_dev.ops.executions ADD COLUMNS (attempt BIGINT, duration_ms BIGINT)",
    ]


def test_a_table_with_every_column_is_left_alone():
    spark = RecordingSpark()

    init_landing.run(spark, TaskContext(catalog="recon_dev"))

    assert spark.statements == init_landing.build_statements("recon_dev")
    assert not any(s.startswith("ALTER") for s in spark.statements)


def test_a_table_with_one_of_the_two_new_columns_only_gets_the_other():
    spark = RecordingSpark(executions_columns=ALL_COLUMNS[:17])

    init_landing.run(spark, TaskContext(catalog="recon_dev"))

    assert spark.statements[-1] == (
        "ALTER TABLE recon_dev.ops.executions ADD COLUMNS (duration_ms BIGINT)"
    )


def test_a_table_that_is_not_the_start_of_the_model_stops_the_task_before_changing_it():
    spark = RecordingSpark(executions_columns=["job_run_id", "job_id"])

    with pytest.raises(ValueError, match="não são o começo das do modelo"):
        init_landing.run(spark, TaskContext(catalog="recon_dev"))

    assert not any(s.startswith("ALTER") for s in spark.statements)


def test_migration_statement_is_none_when_nothing_is_missing():
    assert init_landing.migration_statement("recon_dev", ALL_COLUMNS) is None


def test_migration_statement_adds_what_is_missing_at_the_end():
    statement = init_landing.migration_statement("recon_dev", FIRST_VERSION_COLUMNS)

    assert statement == (
        "ALTER TABLE recon_dev.ops.executions ADD COLUMNS (attempt BIGINT, duration_ms BIGINT)"
    )


def test_the_migration_runs_on_a_real_table_and_the_old_rows_stay(spark):
    from datetime import date

    from recon.pipeline.executions import ExecutionRecorder
    from recon.pipeline.executions_model import targets_for

    table = "spark_catalog.ops.executions"
    first_version = ", ".join(f"{name} {sql_type}" for name, sql_type in EXECUTION_COLUMNS[:16])
    spark.sql("DROP SCHEMA IF EXISTS spark_catalog.ops CASCADE")
    spark.sql("CREATE SCHEMA spark_catalog.ops")
    try:
        spark.sql(f"CREATE TABLE {table} ({first_version})")
        spark.sql(
            f"INSERT INTO {table} VALUES ('9', '1', 'build_gold', 'GOLD', NULL, "
            "'gold.item_reconciliation', DATE'2026-12-01', 'STARTED', NULL, "
            "TIMESTAMP'2026-12-01 10:00:00', NULL, NULL, NULL, NULL, NULL, NULL)"
        )

        spark.sql(init_landing.migration_statement("spark_catalog", spark.table(table).columns))
        recorder = ExecutionRecorder(
            spark,
            "spark_catalog",
            "build_gold",
            date(2026, 12, 8),
            "9",
            "1",
            targets_for("build_gold"),
            size_reader=lambda name: None,
        )
        recorder.started()

        assert spark.table(table).columns == ALL_COLUMNS
        rows = spark.table(table).orderBy("event_ts").collect()
        assert [(row["phase"], row["attempt"]) for row in rows] == [
            ("STARTED", None),
            ("STARTED", 1),
            ("STARTED", 1),
        ]
        assert {row["duration_ms"] for row in rows} == {None}
    finally:
        spark.sql("DROP SCHEMA IF EXISTS spark_catalog.ops CASCADE")
