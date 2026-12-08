"""Testes do DDL da Bronze e da Silver do S4 (RECON-36), sem Spark."""

import re

from recon.pipeline import ddl
from recon.pipeline.sources import S4_SOURCES, volume_path

CATALOG = "recon_dev"


def statements():
    return ddl.build_statements(CATALOG)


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


def test_creates_one_bronze_and_one_silver_table_per_entity():
    created = {
        match.group(1)
        for statement in statements()
        if (match := re.match(r"CREATE TABLE IF NOT EXISTS (\S+)", statement))
    }

    expected = {f"{CATALOG}.{source.bronze_table}" for source in S4_SOURCES} | {
        f"{CATALOG}.{source.silver_table}" for source in S4_SOURCES
    }
    assert created == expected


def test_every_object_is_qualified_with_the_catalog():
    for statement in statements():
        assert re.search(rf"\b{CATALOG}\.(bronze|silver)\b", statement), statement


def test_bronze_table_has_the_eight_columns_in_order():
    statement = next(s for s in statements() if "bronze.s4_calendar (" in s)

    assert "(source_record_id STRING, source_file STRING, source_file_modified_at TIMESTAMP," in (
        statement
    )
    assert statement.endswith("ingested_at TIMESTAMP, ingest_run_id STRING)")


def test_silver_table_puts_business_columns_before_control_columns():
    statement = next(s for s in statements() if "silver.s4_calendar (" in s)

    assert (
        "(calendar_date DATE, is_business_day BOOLEAN, holiday_name STRING, source_record_id"
        in (statement)
    )
    assert statement.endswith("version_effective_at TIMESTAMP, silver_run_id STRING)")


def test_there_is_a_current_view_per_entity_and_the_contract_validity_view():
    views = [s for s in statements() if s.startswith("CREATE OR REPLACE VIEW")]

    assert len(views) == len(S4_SOURCES) + 1
    assert any(f"{CATALOG}.silver.s4_contracts_effective" in view for view in views)


def test_current_view_keeps_the_latest_revision_of_originals_and_corrections_only():
    view = next(s for s in statements() if f"{CATALOG}.silver.s4_merchants_current AS" in s)

    assert f"FROM {CATALOG}.silver.s4_merchants QUALIFY" in view
    assert "PARTITION BY source_record_id ORDER BY record_rev DESC) = 1" in view
    assert "WHERE record_role IN ('ORIGINAL', 'CORRECTION')" in view
    assert "PARTITION BY business_key ORDER BY key_version_no DESC) = 1" in view


def test_validity_end_comes_from_the_next_row_of_the_same_contract():
    view = next(s for s in statements() if "AS SELECT *, LEAD(" in s)

    assert f"{CATALOG}.silver.s4_contracts_effective AS" in view
    assert "LEAD(effective_from) OVER (" in view
    assert "PARTITION BY merchant_id, product, brand, installments_from" in view
    assert "ORDER BY effective_from ) AS effective_to" in view
    assert f"FROM {CATALOG}.silver.s4_contracts_current" in view


def test_view_queries_are_single_line_so_the_log_of_the_task_stays_readable():
    assert all("\n" not in statement for statement in statements())


def test_volume_path_points_at_the_s4_volume_of_the_catalog():
    assert volume_path("recon_dev", "s4_cadastros") == "/Volumes/recon_dev/landing/s4_cadastros"
