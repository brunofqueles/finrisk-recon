"""Testes do contrato da fonte S1 (RECON-38): layout igual ao do gerador, sem Spark."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from recon.generator import files
from recon.generator.transactions import Transaction
from recon.pipeline.sources import (
    MERCHANTS,
    S1_GATEWAY_EVENTS,
    S1_SOURCES,
    S2_S3_SOURCES,
    S4_SOURCES,
    SILVER_CONTROL_COLUMNS,
    Column,
    Source,
    checkpoint_path,
)

S1 = S1_GATEWAY_EVENTS
DAY = date(2026, 12, 2)
AUTHORIZED_AT = datetime(2026, 12, 2, 10, 15, 30, tzinfo=UTC)


def generated_events():
    transaction = Transaction(
        merchant_id="M1",
        nsu="000001",
        authorization_code="A1B2C3",
        brand="VISA",
        amount=Decimal("100.00"),
        authorized_at=AUTHORIZED_AT,
        captured_at=AUTHORIZED_AT + timedelta(seconds=3),
    )
    contents = files.render_s1_files(DAY, [transaction])
    return [json.loads(line) for content in contents for line in content.splitlines()]


def test_event_has_the_same_fields_as_the_s1_layout_in_the_same_order():
    authorized, captured = generated_events()

    assert list(authorized) == [column.name for column in S1.columns]
    assert list(captured) == list(authorized)


def test_event_fields_land_in_the_columns_with_the_same_meaning():
    authorized, captured = generated_events()

    assert authorized == {
        "event_id": "EVT-20261202-0000001",
        "merchant_id": "M1",
        "nsu": "000001",
        "authorization_code": "A1B2C3",
        "event_type": "AUTHORIZED",
        "event_seq": 1,
        "event_time": "2026-12-02T10:15:30Z",
        "amount": "100.00",
        "product": "DEBIT",
        "brand": "VISA",
        "installments": 1,
    }
    assert (captured["event_type"], captured["event_time"]) == ("CAPTURED", "2026-12-02T10:15:33Z")


def test_the_generator_values_pass_the_domains_of_the_layout():
    domains = {column.name: column.domain for column in S1.columns if column.domain}

    for event in generated_events():
        for name, allowed in domains.items():
            assert event[name] in allowed


def test_file_names_follow_the_generator_convention():
    assert files.s1_file_name(DAY, 1) == "s1_20261202_000001.json"
    assert S1.file_prefix == "s1"
    assert S1.file_format == "json"


def test_volume_checkpoint_and_tables_follow_the_data_model():
    assert S1.volume == "s1_gateway"
    assert S1.bronze_table == "bronze.s1_gateway_events"
    assert S1.silver_table == "silver.s1_events"
    assert S1.table_name == "s1_events"
    assert S1.checkpoint_name == "s1_bronze"
    assert checkpoint_path("recon_dev", S1.checkpoint_name) == (
        "/Volumes/recon_dev/ops/checkpoints/s1_bronze"
    )


def test_silver_has_the_transaction_key_right_after_its_components():
    names = [name for name, _ in S1.business_columns]

    assert names == [
        "event_id",
        "merchant_id",
        "nsu",
        "authorization_code",
        "transaction_key",
        "event_type",
        "event_seq",
        "event_time",
        "amount",
        "product",
        "brand",
        "installments",
    ]


def test_silver_columns_are_business_columns_followed_by_control_columns():
    names = [name for name, _ in S1.silver_columns]
    business = [name for name, _ in S1.business_columns]

    assert names[: len(business)] == business
    assert names[len(business) :] == [name for name, _ in SILVER_CONTROL_COLUMNS]
    assert len(set(names)) == len(names) == 26


def test_grain_and_content_follow_the_data_model():
    assert S1.grain == ("transaction_key", "event_type", "event_seq")
    assert S1.content == ("amount", "event_time", "product", "brand", "installments")
    # O event_id é identificador técnico: nem grão nem conteúdo.
    assert "event_id" not in S1.grain + S1.content


def test_every_field_of_the_event_is_required():
    assert all(column.required and not column.required_in for column in S1.columns)


def test_only_the_s1_has_a_timestamp_that_goes_into_the_hash_as_epoch_seconds():
    assert S1.timestamp_columns == ("event_time",)
    for source in (*S4_SOURCES, *S2_S3_SOURCES):
        assert source.timestamp_columns == ()


def test_the_csv_sources_keep_their_format_and_table_names():
    assert MERCHANTS.file_format == "csv"
    assert MERCHANTS.bronze_table == "bronze.s4_merchants"
    assert MERCHANTS.silver_table == "silver.s4_merchants"
    assert S1_SOURCES == (S1,)


def test_source_rejects_an_unknown_file_format():
    with pytest.raises(ValueError, match="file_format"):
        Source("x", (Column("a", "STRING"),), grain=("a",), content=(), file_format="xml")


def test_a_grain_with_origin_key_needs_a_fallback_column():
    columns = (Column("record_type", "STRING"), Column("a", "STRING"))

    with pytest.raises(ValueError, match="origin_fallback"):
        Source(
            "x",
            columns,
            grain=("origin_key",),
            content=("a",),
            record_types=("I",),
            transaction_key_from=("a",),
        )
