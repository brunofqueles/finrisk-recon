"""Testes do contrato das fontes S2 e S3 (RECON-37): layout igual ao do gerador, sem Spark."""

from datetime import date
from decimal import Decimal

import pytest

from recon.generator import files
from recon.generator.settlement import Credit, SettlementItem
from recon.pipeline.sources import (
    CONTROL_TYPES,
    S2_S3_SOURCES,
    S2_SETTLEMENT_LINES,
    S3_BANK_ENTRIES,
    SEPARATOR,
    SILVER_CONTROL_COLUMNS,
    Column,
    Source,
)

DAY = date(2026, 12, 2)


def generated_s2_item():
    item = SettlementItem(
        payment_id="PAY-20261202-M1",
        merchant_id="M1",
        nsu="000001",
        authorization_code="A1B2C3",
        installment_number=1,
        gross_amount=Decimal("100.00"),
        fee_amount=Decimal("1.50"),
        net_amount=Decimal("98.50"),
        payment_date=DAY,
    )
    return files.render_s2(DAY, [item]).splitlines()


def generated_s3_entry():
    credit = Credit(
        bank_entry_id="BNK-20261202-0001",
        entry_date=DAY,
        amount=Decimal("98.50"),
        payment_reference="PAY-20261202-M1",
        description="CREDITO ADQUIRENTE",
    )
    return files.render_s3(DAY, [credit]).splitlines()


def test_s2_item_has_as_many_fields_as_the_s2_layout():
    _, item, _ = generated_s2_item()

    assert len(item.split(SEPARATOR)) == len(S2_SETTLEMENT_LINES.columns)


def test_s3_entry_has_as_many_fields_as_the_s3_layout():
    _, entry, _ = generated_s3_entry()

    assert len(entry.split(SEPARATOR)) == len(S3_BANK_ENTRIES.columns)


def test_s2_item_fields_land_in_the_columns_with_the_same_meaning():
    _, item, _ = generated_s2_item()

    fields = dict(
        zip((c.name for c in S2_SETTLEMENT_LINES.columns), item.split(SEPARATOR), strict=True)
    )

    assert fields["record_type"] == "I"
    assert fields["payment_id"] == "PAY-20261202-M1"
    assert (fields["merchant_id"], fields["nsu"], fields["authorization_code"]) == (
        "M1",
        "000001",
        "A1B2C3",
    )
    assert fields["installment_number"] == "1"
    assert (fields["adjustment_type"], fields["adjustment_seq"]) == ("", "")
    assert (fields["gross_amount"], fields["fee_amount"], fields["net_amount"]) == (
        "100.00",
        "1.50",
        "98.50",
    )
    assert (fields["payment_date"], fields["payment_status"]) == ("2026-12-02", "PAID")
    assert fields["resend_flag"] == "false"


def test_s3_entry_fields_land_in_the_columns_with_the_same_meaning():
    _, entry, _ = generated_s3_entry()

    fields = dict(
        zip((c.name for c in S3_BANK_ENTRIES.columns), entry.split(SEPARATOR), strict=True)
    )

    assert fields == {
        "record_type": "E",
        "bank_entry_id": "BNK-20261202-0001",
        "entry_date": "2026-12-02",
        "amount": "98.50",
        "payment_reference": "PAY-20261202-M1",
        "description": "CREDITO ADQUIRENTE",
    }


def test_header_and_footer_use_the_control_types_the_layout_skips():
    for lines in (generated_s2_item(), generated_s3_entry()):
        assert lines[0].split(SEPARATOR)[0] == CONTROL_TYPES[0]
        assert lines[-1].split(SEPARATOR)[0] == CONTROL_TYPES[1]


def test_file_names_follow_the_generator_convention():
    assert files.s2_file_name(DAY) == "s2_20261202_000001.csv"
    assert files.s3_file_name(DAY) == "s3_20261202_000001.csv"
    assert S2_SETTLEMENT_LINES.file_prefix == "s2"
    assert S3_BANK_ENTRIES.file_prefix == "s3"


def test_volumes_and_tables_follow_the_data_model():
    assert (S2_SETTLEMENT_LINES.volume, S3_BANK_ENTRIES.volume) == ("s2_liquidacao", "s3_extrato")
    assert S2_SETTLEMENT_LINES.bronze_table == "bronze.s2_settlement_lines"
    assert S2_SETTLEMENT_LINES.silver_table == "silver.s2_settlement_lines"
    assert S3_BANK_ENTRIES.bronze_table == "bronze.s3_bank_entries"
    assert S3_BANK_ENTRIES.silver_table == "silver.s3_bank_entries"


def test_s2_silver_has_the_transaction_key_right_after_its_components():
    names = [name for name, _ in S2_SETTLEMENT_LINES.business_columns]

    assert names[:6] == [
        "record_type",
        "payment_id",
        "merchant_id",
        "nsu",
        "authorization_code",
        "transaction_key",
    ]
    assert len(names) == 15


def test_s3_silver_does_not_keep_the_record_type():
    names = [name for name, _ in S3_BANK_ENTRIES.business_columns]

    assert names == [
        "bank_entry_id",
        "entry_date",
        "amount",
        "payment_reference",
        "description",
    ]


def test_silver_columns_are_business_columns_followed_by_control_columns():
    for source in S2_S3_SOURCES:
        names = [name for name, _ in source.silver_columns]
        business = [name for name, _ in source.business_columns]

        assert names[: len(business)] == business
        assert names[len(business) :] == [name for name, _ in SILVER_CONTROL_COLUMNS]
        assert len(set(names)) == len(names)


def test_s2_grain_follows_the_data_model():
    assert S2_SETTLEMENT_LINES.grain == (
        "origin_key",
        "installment_number",
        "record_type",
        "adjustment_type",
        "adjustment_seq",
    )
    assert "resend_flag" not in S2_SETTLEMENT_LINES.content
    assert "resend_flag" not in S2_SETTLEMENT_LINES.grain


def test_s3_grain_is_the_bank_entry_and_the_payment_reference_is_required():
    reference = next(c for c in S3_BANK_ENTRIES.columns if c.name == "payment_reference")

    assert S3_BANK_ENTRIES.grain == ("bank_entry_id",)
    assert reference.required


def test_s2_amounts_are_required_only_in_items_and_adjustments_only_in_adjustments():
    columns = {column.name: column for column in S2_SETTLEMENT_LINES.columns}

    for name in ("merchant_id", "nsu", "authorization_code", "installment_number", "gross_amount"):
        assert not columns[name].required
        assert columns[name].required_in == ("I",)
    for name in ("adjustment_type", "adjustment_seq"):
        assert not columns[name].required
        assert columns[name].required_in == ("A",)


def test_source_rejects_an_unstored_column_that_does_not_exist():
    with pytest.raises(ValueError, match="unstored"):
        Source("x", (Column("a", "STRING"),), grain=("a",), content=(), unstored=("b",))


def test_source_with_record_types_needs_record_type_as_the_first_field():
    with pytest.raises(ValueError, match="record_type"):
        Source("x", (Column("a", "STRING"),), grain=("a",), content=(), record_types=("E",))


def test_transaction_key_needs_a_fallback_column_that_exists():
    columns = (Column("record_type", "STRING"), Column("a", "STRING"))

    with pytest.raises(ValueError, match="origin_fallback"):
        Source(
            "x",
            columns,
            grain=("origin_key",),
            content=("a",),
            record_types=("I",),
            transaction_key_from=("a",),
            origin_fallback="b",
        )
