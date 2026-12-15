"""Testes do DDL da Bronze e da Silver do S1 (RECON-38), sem Spark."""

import re

from recon.pipeline import ddl
from recon.pipeline.sources import S1_SOURCES

CATALOG = "recon_dev"


def statements():
    return ddl.build_gateway_statements(CATALOG)


def test_every_statement_can_be_run_again_without_changing_anything():
    allowed = (
        "CREATE SCHEMA IF NOT EXISTS",
        "CREATE TABLE IF NOT EXISTS",
        "CREATE OR REPLACE VIEW",
    )

    assert all(statement.startswith(allowed) for statement in statements())


def test_order_is_schemas_then_tables_then_the_view():
    kinds = [" ".join(statement.split()[:2]) for statement in statements()]

    assert kinds == ["CREATE SCHEMA", "CREATE SCHEMA", "CREATE TABLE", "CREATE TABLE", "CREATE OR"]


def test_creates_one_bronze_and_one_silver_table():
    created = {
        match.group(1)
        for statement in statements()
        if (match := re.match(r"CREATE TABLE IF NOT EXISTS (\S+)", statement))
    }

    assert created == {
        f"{CATALOG}.bronze.s1_gateway_events",
        f"{CATALOG}.silver.s1_events",
    }
    assert len(S1_SOURCES) == 1


def test_does_not_create_volumes_because_the_init_landing_does():
    assert not any("VOLUME" in statement for statement in statements())


def test_does_not_touch_the_objects_of_the_other_sources():
    assert not any(
        name in statement for statement in statements() for name in ("s2_", "s3_", "s4_")
    )


def test_bronze_table_has_the_eight_columns_in_order():
    statement = next(s for s in statements() if "bronze.s1_gateway_events (" in s)

    assert "(source_record_id STRING, source_file STRING, source_file_modified_at TIMESTAMP," in (
        statement
    )
    assert statement.endswith("ingested_at TIMESTAMP, ingest_run_id STRING)")


def test_silver_table_has_the_transaction_key_and_the_typed_fields():
    statement = next(s for s in statements() if "silver.s1_events (" in s)

    assert (
        f"CREATE TABLE IF NOT EXISTS {CATALOG}.silver.s1_events "
        "(event_id STRING, merchant_id STRING, nsu STRING, authorization_code STRING, "
        "transaction_key STRING, event_type STRING, event_seq INT, event_time TIMESTAMP, "
        "amount DECIMAL(18,2), product STRING, brand STRING, installments INT, source_record_id"
    ) in statement
    assert statement.endswith("version_effective_at TIMESTAMP, silver_run_id STRING)")


def test_there_is_a_current_view_of_the_silver_table():
    (view,) = [s for s in statements() if s.startswith("CREATE OR REPLACE VIEW")]

    assert f"CREATE OR REPLACE VIEW {CATALOG}.silver.s1_events_current AS" in view
    assert f"FROM {CATALOG}.silver.s1_events QUALIFY" in view
    assert "WHERE record_role IN ('ORIGINAL', 'CORRECTION')" in view


def test_statements_are_single_line_so_the_log_of_the_task_stays_readable():
    assert all("\n" not in statement for statement in statements())
