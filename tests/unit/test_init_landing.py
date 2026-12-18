"""Testes do DDL do `landing`, do `ops` e do `ground_truth`: forma e idempotência do SQL."""

from recon.runner import TaskContext
from recon.tasks import init_landing


class RecordingSpark:
    def __init__(self):
        self.statements = []

    def sql(self, statement):
        self.statements.append(statement)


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
    ):
        assert column in table


def test_uses_the_catalog_of_the_context():
    spark = RecordingSpark()

    init_landing.run(spark, TaskContext(catalog="recon_qa"))

    assert spark.statements == init_landing.build_statements("recon_qa")
    assert all("recon_qa." in s for s in spark.statements)
