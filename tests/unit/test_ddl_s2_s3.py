"""Testes do DDL da Bronze e da Silver do S2 e do S3 (RECON-37), sem Spark."""

import re

from recon.pipeline import ddl
from recon.pipeline.sources import S2_S3_SOURCES

CATALOG = "recon_dev"


def statements():
    return ddl.build_settlement_statements(CATALOG)


def test_every_statement_can_be_run_again_without_changing_anything():
    allowed = (
        "CREATE SCHEMA IF NOT EXISTS",
        "CREATE TABLE IF NOT EXISTS",
        "CREATE OR REPLACE VIEW",
    )

    assert all(statement.startswith(allowed) for statement in statements())


def test_order_is_schemas_then_tables_then_views():
    kinds = [" ".join(statement.split()[:2]) for statement in statements()]
    first_view = kinds.index("CREATE OR")
    last_table = max(index for index, kind in enumerate(kinds) if kind == "CREATE TABLE")

    assert kinds[:2] == ["CREATE SCHEMA", "CREATE SCHEMA"]
    assert last_table < first_view
    assert all(kind == "CREATE OR" for kind in kinds[first_view:])


def test_creates_one_bronze_and_one_silver_table_per_source():
    created = {
        match.group(1)
        for statement in statements()
        if (match := re.match(r"CREATE TABLE IF NOT EXISTS (\S+)", statement))
    }

    expected = {f"{CATALOG}.{source.bronze_table}" for source in S2_S3_SOURCES} | {
        f"{CATALOG}.{source.silver_table}" for source in S2_S3_SOURCES
    }
    assert created == expected


def test_does_not_touch_the_s4_objects():
    assert not any("s4_" in statement for statement in statements())


def test_bronze_table_has_the_eight_columns_in_order():
    statement = next(s for s in statements() if "bronze.s2_settlement_lines (" in s)

    assert "(source_record_id STRING, source_file STRING, source_file_modified_at TIMESTAMP," in (
        statement
    )
    assert statement.endswith("ingested_at TIMESTAMP, ingest_run_id STRING)")


def test_s2_silver_table_has_the_transaction_key_and_the_typed_amounts():
    statement = next(s for s in statements() if "silver.s2_settlement_lines (" in s)

    assert (
        "(record_type STRING, payment_id STRING, merchant_id STRING, nsu STRING, "
        "authorization_code STRING, transaction_key STRING, installment_number INT, "
        "adjustment_type STRING, adjustment_seq INT, gross_amount DECIMAL(18,2), "
        "fee_amount DECIMAL(18,2), net_amount DECIMAL(18,2), payment_date DATE, "
        "payment_status STRING, resend_flag BOOLEAN, source_record_id" in statement
    )
    assert statement.endswith("version_effective_at TIMESTAMP, silver_run_id STRING)")


def test_s3_silver_table_has_no_record_type():
    statement = next(s for s in statements() if "silver.s3_bank_entries (" in s)

    assert statement.startswith(
        f"CREATE TABLE IF NOT EXISTS {CATALOG}.silver.s3_bank_entries "
        "(bank_entry_id STRING, entry_date DATE, amount DECIMAL(18,2), "
        "payment_reference STRING, description STRING, source_record_id"
    )
    assert "record_type" not in statement


def test_there_is_a_current_view_per_source():
    views = [s for s in statements() if s.startswith("CREATE OR REPLACE VIEW")]

    assert len(views) == len(S2_S3_SOURCES)
    for source in S2_S3_SOURCES:
        name = f"{CATALOG}.silver.{source.table_name}_current AS"
        view = next(v for v in views if name in v)
        assert f"FROM {CATALOG}.{source.silver_table} QUALIFY" in view
        assert "WHERE record_role IN ('ORIGINAL', 'CORRECTION')" in view


def test_view_queries_are_single_line_so_the_log_of_the_task_stays_readable():
    assert all("\n" not in statement for statement in statements())
