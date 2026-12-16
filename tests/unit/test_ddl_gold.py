"""Testes do DDL da Gold (RECON-39), sem Spark."""

import re

from recon.pipeline import ddl
from recon.pipeline import gold_model as model

CATALOG = "recon_dev"


def statements():
    return ddl.build_gold_statements(CATALOG)


def test_every_statement_can_be_run_again_without_changing_anything():
    assert all(
        statement.startswith(("CREATE SCHEMA IF NOT EXISTS", "CREATE TABLE IF NOT EXISTS"))
        for statement in statements()
    )


def test_order_is_the_schema_then_the_two_tables():
    created = [" ".join(statement.split()[:2]) for statement in statements()]

    assert created == ["CREATE SCHEMA", "CREATE TABLE", "CREATE TABLE"]
    assert statements()[0] == f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.gold"


def test_creates_the_item_and_the_payment_tables():
    created = {
        match.group(1)
        for statement in statements()
        if (match := re.match(r"CREATE TABLE IF NOT EXISTS (\S+)", statement))
    }

    assert created == {
        f"{CATALOG}.gold.item_reconciliation",
        f"{CATALOG}.gold.payment_reconciliation",
    }


def test_the_tables_follow_the_columns_of_the_data_model():
    item, payment = statements()[1:]

    assert len(model.ITEM_COLUMNS) == 29
    assert len(model.PAYMENT_COLUMNS) == 17
    for name, sql_type in model.ITEM_COLUMNS:
        assert f"{name} {sql_type}" in item
    for name, sql_type in model.PAYMENT_COLUMNS:
        assert f"{name} {sql_type}" in payment


def test_the_grains_are_columns_of_the_tables():
    names = {name for name, _ in model.ITEM_COLUMNS}

    assert set(model.ITEM_KEY) <= names
    assert set(model.PAYMENT_KEY) <= {name for name, _ in model.PAYMENT_COLUMNS}


def test_the_result_hash_is_the_last_column_and_the_metadata_columns_exist():
    for columns in (model.ITEM_COLUMNS, model.PAYMENT_COLUMNS):
        names = [name for name, _ in columns]
        assert names[-1] == "result_hash"
        assert set(model.METADATA_COLUMNS) <= set(names)


def test_does_not_touch_the_objects_of_the_silver():
    assert not any(
        layer in statement for statement in statements() for layer in ("bronze", "silver")
    )
