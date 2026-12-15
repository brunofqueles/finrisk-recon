"""Testes do contrato das fontes do S4 (RECON-36): cabeçalhos iguais aos do gerador e consistência."""

import re

import pytest

from recon.generator import files
from recon.pipeline.sources import (
    BRONZE_COLUMNS,
    CALENDAR,
    CONTRACTS,
    MERCHANTS,
    S1_SOURCES,
    S2_S3_SOURCES,
    S4_SOURCES,
    SILVER_CONTROL_COLUMNS,
    TYPE_FORMATS,
    Column,
    Source,
)

RENDERERS = {
    "merchants": files.render_s4_merchants,
    "contracts": files.render_s4_contracts,
    "calendar": files.render_s4_calendar,
}


@pytest.mark.parametrize("source", S4_SOURCES, ids=lambda source: source.entity)
def test_header_matches_the_header_the_generator_writes(source):
    generated_header = RENDERERS[source.entity]([]).splitlines()[0]

    assert source.header == generated_header


def test_every_s4_entity_is_covered():
    assert {source.entity for source in S4_SOURCES} == set(RENDERERS)


def test_table_and_file_names_follow_the_entity():
    assert MERCHANTS.file_prefix == "s4_merchants"
    assert MERCHANTS.bronze_table == "bronze.s4_merchants"
    assert MERCHANTS.silver_table == "silver.s4_merchants"
    assert CALENDAR.volume == "s4_cadastros"


@pytest.mark.parametrize("source", S4_SOURCES, ids=lambda source: source.entity)
def test_grain_and_content_split_the_business_columns_without_overlap(source):
    names = {column.name for column in source.columns}

    assert set(source.grain) | set(source.content) == names
    assert not set(source.grain) & set(source.content)


def test_silver_columns_are_business_columns_followed_by_control_columns():
    names = [name for name, _ in CONTRACTS.silver_columns]

    assert names[: len(CONTRACTS.columns)] == [column.name for column in CONTRACTS.columns]
    assert names[len(CONTRACTS.columns) :] == [name for name, _ in SILVER_CONTROL_COLUMNS]


def test_bronze_columns_are_the_eight_of_the_data_model():
    assert [name for name, _ in BRONZE_COLUMNS] == [
        "source_record_id",
        "source_file",
        "source_file_modified_at",
        "raw_line",
        "raw_record_hash",
        "occurrence_no",
        "ingested_at",
        "ingest_run_id",
    ]


def test_no_business_column_collides_with_a_control_column():
    control = {name for name, _ in SILVER_CONTROL_COLUMNS}

    for source in S4_SOURCES:
        assert not {column.name for column in source.columns} & control


def test_source_rejects_a_grain_column_that_does_not_exist():
    with pytest.raises(ValueError, match="grain"):
        Source("x", (Column("a", "STRING"),), grain=("b",), content=())


def test_source_rejects_a_column_in_both_grain_and_content():
    columns = (Column("a", "STRING"), Column("b", "STRING"))

    with pytest.raises(ValueError, match="repetir"):
        Source("x", columns, grain=("a",), content=("a", "b"))


def test_every_non_text_type_has_a_format_to_check():
    sources = (*S4_SOURCES, *S2_S3_SOURCES, *S1_SOURCES)
    types = {column.sql_type for source in sources for column in source.columns}

    assert types - {"STRING"} == set(TYPE_FORMATS)


@pytest.mark.parametrize(
    ("sql_type", "text", "valid"),
    [
        ("DATE", "2026-12-01", True),
        ("DATE", "2026-12", False),
        ("DATE", "01/12/2026", False),
        ("INT", "-3", True),
        ("INT", "1.5", False),
        ("DECIMAL(9,6)", "0.015000", True),
        ("DECIMAL(9,6)", "0.0150001", False),
        ("DECIMAL(9,6)", "abc", False),
        ("DECIMAL(18,2)", "1082747.33", True),
        ("DECIMAL(18,2)", "-5", True),
        ("DECIMAL(18,2)", "10.123", False),
        ("DECIMAL(18,2)", "1,5", False),
        ("BOOLEAN", "true", True),
        ("BOOLEAN", "TRUE", False),
    ],
)
def test_format_accepts_only_what_the_generator_writes(sql_type, text, valid):
    assert bool(re.match(TYPE_FORMATS[sql_type], text)) is valid
