"""Testes da Bronze, da Silver e da tarefa `ingest_s4` com Spark local (RECON-36).

Usam o catálogo `spark_catalog` (o da sessão local) no lugar de `recon_dev`; o resto do caminho
é o mesmo da tarefa. Cada teste começa com os schemas `bronze` e `silver` vazios. As tabelas
locais não são Delta (o formato padrão do Spark aberto é Parquet), mas o acréscimo e a leitura
funcionam igual.
"""

from datetime import date
from types import SimpleNamespace

import pytest

pytest.importorskip("pyspark")

from recon.generator import files  # noqa: E402
from recon.generator.business_calendar import calendar_days  # noqa: E402
from recon.generator.merchants import make_contracts, make_merchants  # noqa: E402
from recon.pipeline import bronze, ddl, silver  # noqa: E402
from recon.pipeline.executions_model import targets_for  # noqa: E402
from recon.pipeline.sources import CALENDAR, CONTRACTS, MERCHANTS, S4_SOURCES  # noqa: E402
from recon.tasks import ingest_s4  # noqa: E402

CATALOG = "spark_catalog"
START = date(2026, 12, 1)

FILE_A = "s4_merchants_20261201_000001.csv"
FILE_B = "s4_merchants_20261201_000002.csv"
FILE_C = "s4_merchants_20261202_000001.csv"
FILE_LATE = "s4_merchants_20261130_000001.csv"


@pytest.fixture
def schemas(spark):
    """Schemas `bronze` e `silver` vazios, com as tabelas e as views criadas pelo DDL."""
    for schema in ("bronze", "silver"):
        spark.sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    for statement in ddl.build_statements(CATALOG):
        spark.sql(statement)


@pytest.fixture
def volume(spark, tmp_path, monkeypatch):
    """Volume `s4_cadastros` de mentira numa pasta temporária, com schemas vazios."""
    for schema in ("bronze", "silver"):
        spark.sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    directory = tmp_path / "s4_cadastros"
    directory.mkdir()
    monkeypatch.setattr(ingest_s4, "volume_path", lambda catalog, name: str(tmp_path / name))
    return directory


def put(directory, name, *lines):
    (directory / name).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def merchants_file(directory, sequence, *rows, day="20261201"):
    put(directory, f"s4_merchants_{day}_{sequence:06d}.csv", MERCHANTS.header, *rows)


def ingest(spark):
    return ingest_s4.run(spark, SimpleNamespace(catalog=CATALOG))


def counts(measure):
    """O que a tarefa mediu de uma tabela: (lidas, gravadas, duplicadas)."""
    return (measure.rows_read, measure.rows_written, measure.rows_duplicate)


def table(spark, name):
    return spark.table(f"{CATALOG}.{name}")


def count(spark, name):
    return table(spark, name).count()


def roles(spark, entity="merchants"):
    """Linhas da Silver como (lojista, dia do arquivo, revisão, papel, subtipo), em ordem estável."""
    rows = table(spark, f"silver.s4_{entity}").collect()
    return sorted(
        (
            (
                row["merchant_id"],
                row["source_file"][-19:-11],
                row["record_rev"],
                row["record_role"],
                row["duplicate_kind"],
            )
            for row in rows
        ),
        key=lambda item: (item[1], item[2], item[0]),
    )


def lines_frame(spark, rows):
    """Linhas cruas como a Silver as lê da Bronze: (identificador, arquivo, ocorrência, linha)."""
    return spark.createDataFrame(
        rows, "source_record_id string, source_file string, occurrence_no int, raw_line string"
    )


def prepare(spark, source, source_file, *lines):
    """Passa linhas de dados (com o cabeçalho na frente) pela preparação da Silver."""
    rows = [
        (f"id-{index}", source_file, index, line)
        for index, line in enumerate([source.header, *lines], start=1)
    ]
    return silver.prepare_rows(lines_frame(spark, rows), source)


def prepare_merchants(spark, *lines, source_file=FILE_A):
    return prepare(spark, MERCHANTS, source_file, *lines)


# --- Bronze ---------------------------------------------------------------------------------


def read_bronze_rows(spark, directory, run_id="run-1"):
    lines = bronze.read_raw_lines(spark, str(directory), MERCHANTS)
    return bronze.add_control_columns(bronze.add_identity(lines, MERCHANTS), run_id)


def test_bronze_keeps_every_line_including_the_header(spark, volume):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01", "M2;Loja Dois;ACTIVE;2026-12-01")

    frame = read_bronze_rows(spark, volume)
    rows = frame.collect()

    assert frame.columns == [
        "source_record_id",
        "source_file",
        "source_file_modified_at",
        "raw_line",
        "raw_record_hash",
        "occurrence_no",
        "ingested_at",
        "ingest_run_id",
    ]
    assert len(rows) == 3
    assert {row["source_file"] for row in rows} == {FILE_A}
    assert {row["raw_line"] for row in rows} >= {MERCHANTS.header}
    assert all(row["source_file_modified_at"] is not None for row in rows)
    assert {row["ingest_run_id"] for row in rows} == {"run-1"}


def test_bronze_ignores_files_of_other_entities(spark, volume):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01")
    put(volume, "s4_calendar_20261201_000001.csv", CALENDAR.header, "2026-12-01;true;")

    rows = read_bronze_rows(spark, volume).collect()

    assert {row["source_file"] for row in rows} == {FILE_A}


def test_identical_lines_of_the_same_file_get_different_identities(spark, volume):
    same = "M1;Loja Um;ACTIVE;2026-12-01"
    merchants_file(volume, 1, same, same)

    rows = read_bronze_rows(spark, volume).collect()
    repeated = sorted(
        (row["occurrence_no"], row["source_record_id"]) for row in rows if row["raw_line"] == same
    )

    assert [occurrence for occurrence, _ in repeated] == [1, 2]
    assert repeated[0][1] != repeated[1][1]
    assert len({row["source_record_id"] for row in rows}) == 3


def test_identity_does_not_depend_on_the_run(spark, volume):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01")

    first = {r["source_record_id"] for r in read_bronze_rows(spark, volume, "run-1").collect()}
    second = {r["source_record_id"] for r in read_bronze_rows(spark, volume, "run-2").collect()}

    assert first == second


def test_append_new_rows_writes_only_what_is_not_in_the_table_yet(spark, volume, schemas):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01")
    target = f"{CATALOG}.bronze.s4_merchants"

    def load(run_id):
        return bronze.append_new_rows(spark, read_bronze_rows(spark, volume, run_id), target)

    assert load("run-1") == 2
    assert load("run-2") == 0
    merchants_file(volume, 2, "M2;Loja Dois;ACTIVE;2026-12-01")
    assert load("run-3") == 2
    assert count(spark, "bronze.s4_merchants") == 4


# --- Silver: interpretação ------------------------------------------------------------------


def test_prepare_converts_types_and_reads_the_file_name(spark):
    row = prepare_merchants(spark, "M1;Loja Um;ACTIVE;2026-12-01").collect()[0]

    assert (row["merchant_id"], row["merchant_name"], row["status"]) == ("M1", "Loja Um", "ACTIVE")
    assert row["effective_from"] == date(2026, 12, 1)
    assert row["reference_date"] == date(2026, 12, 1)
    assert row["file_sequence"] == 1


def test_prepare_drops_the_header_line_and_the_raw_line(spark):
    frame = prepare_merchants(spark)

    assert frame.count() == 0
    assert "raw_line" not in frame.columns
    assert "problems" not in frame.columns


def test_prepare_reads_the_reference_date_and_sequence_from_a_nested_path(spark):
    frame = prepare_merchants(
        spark, "M1;Loja Um;ACTIVE;2026-12-01", source_file="sub/s4_merchants_20261203_000007.csv"
    )
    row = frame.collect()[0]

    assert (row["reference_date"], row["file_sequence"]) == (date(2026, 12, 3), 7)


def test_same_grain_and_content_give_the_same_hashes_and_other_content_changes_only_content(spark):
    rows = prepare_merchants(
        spark,
        "M1;Loja Um;ACTIVE;2026-12-01",
        "M1;Loja Um;ACTIVE;2026-12-01",
        "M1;Outro Nome;ACTIVE;2026-12-01",
    ).collect()

    assert len({row["business_key"] for row in rows}) == 1
    assert len({row["content_hash"] for row in rows}) == 2


def test_prepare_reads_contracts_with_decimal_and_empty_optional_field(spark):
    line = "M1;DEBIT;VISA;1;1;0.015000;1;;BUSINESS;2026-12-01"

    row = prepare(spark, CONTRACTS, "s4_contracts_20261201_000001.csv", line).collect()[0]

    assert str(row["mdr_rate"]) == "0.015000"
    assert row["installment_interval_days"] is None
    assert row["installments_from"] == 1


def test_prepare_reads_calendar_booleans_and_empty_holiday(spark):
    frame = prepare(
        spark,
        CALENDAR,
        "s4_calendar_20261201_000001.csv",
        "2026-12-25;false;Natal",
        "2026-12-26;true;",
    )
    by_date = {row["calendar_date"]: row for row in frame.collect()}

    assert by_date[date(2026, 12, 25)]["is_business_day"] is False
    assert by_date[date(2026, 12, 25)]["holiday_name"] == "Natal"
    assert by_date[date(2026, 12, 26)]["holiday_name"] is None


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("M1;Loja Um;ACTIVE", "número de campos"),
        ("M1;Loja Um;ACTIVE;2026-12-01;extra", "número de campos"),
        ("M1;Loja Um;ACTIVE;01/12/2026", "não é date"),
        ("M1;Loja Um;ACTIVE;2026-12", "não é date"),
        ("M1;Loja Um;ACTIVE;2026-02-30", "não é date"),
        ("M1;Loja Um;SUSPENSO;2026-12-01", "fora do domínio"),
        (";Loja Um;ACTIVE;2026-12-01", "ausente"),
        ("M1;;ACTIVE;2026-12-01", "ausente"),
    ],
)
def test_prepare_stops_with_a_clear_error_on_an_invalid_row(spark, line, message):
    with pytest.raises(ValueError, match=message) as error:
        prepare_merchants(spark, "M1;Loja Um;ACTIVE;2026-12-01", line)

    assert FILE_A in str(error.value)
    assert "1 linha(s) inválida(s)" in str(error.value)


def test_prepare_stops_on_an_optional_field_with_a_wrong_type(spark):
    line = "M1;DEBIT;VISA;1;1;0.015000;1;abc;BUSINESS;2026-12-01"

    with pytest.raises(ValueError, match="não é int"):
        prepare(spark, CONTRACTS, "s4_contracts_20261201_000001.csv", line)


@pytest.mark.parametrize(
    "name",
    [
        "s4_merchants.csv",
        "s4_merchants_2026-12-01_000001.csv",
        "s4_merchants_20261301_000001.csv",
        "s4_contracts_20261201_000001.csv",
    ],
)
def test_prepare_stops_on_a_file_name_outside_the_pattern(spark, name):
    with pytest.raises(ValueError, match="fora do padrão"):
        prepare_merchants(spark, "M1;Loja Um;ACTIVE;2026-12-01", source_file=name)


# --- Silver: classificação ------------------------------------------------------------------


def classified(spark, rows):
    prepared = silver.prepare_rows(lines_frame(spark, rows), MERCHANTS)
    result = silver.classify(prepared).collect()
    return {
        row["source_record_id"]: (row["record_role"], row["duplicate_kind"], row["key_version_no"])
        + (row["related_source_record_id"],)
        for row in result
    }


def test_classify_follows_the_delivery_order_of_each_grain(spark):
    result = classified(
        spark,
        [
            ("t1", FILE_A, 1, "M1;Loja A;ACTIVE;2026-12-01"),
            ("t2", FILE_B, 1, "M1;Loja A;ACTIVE;2026-12-01"),
            ("t3", FILE_C, 1, "M1;Loja A Nova;INACTIVE;2026-12-01"),
            ("t4", FILE_A, 1, "M2;Loja B;ACTIVE;2026-12-01"),
            ("t5", FILE_A, 1, "M3;Loja C;ACTIVE;2026-12-01"),
            ("t6", FILE_A, 2, "M3;Loja C;ACTIVE;2026-12-01"),
            ("t7", FILE_LATE, 1, "M2;Loja B;ACTIVE;2026-12-01"),
        ],
    )

    assert result == {
        "t1": ("ORIGINAL", None, 1, None),
        "t2": ("DUPLICATE", "REPETICAO", 1, "t1"),
        "t3": ("DUPLICATE", "CONFLITO", 1, "t1"),
        "t4": ("DUPLICATE", "REPETICAO", 1, "t7"),
        "t5": ("ORIGINAL", None, 1, None),
        "t6": ("DUPLICATE", "REPETICAO", 1, "t5"),
        "t7": ("ORIGINAL", None, 1, None),
    }


def test_classify_breaks_a_tie_between_different_contents_of_the_same_file_by_record_id(spark):
    result = classified(
        spark,
        [
            ("zz", FILE_A, 1, "M1;Loja A;ACTIVE;2026-12-01"),
            ("aa", FILE_A, 1, "M1;Loja A;INACTIVE;2026-12-01"),
        ],
    )

    assert result == {
        "aa": ("ORIGINAL", None, 1, None),
        "zz": ("DUPLICATE", "CONFLITO", 1, "aa"),
    }


# --- Silver: planejamento e gravação --------------------------------------------------------


@pytest.mark.parametrize("source", S4_SOURCES, ids=lambda source: source.entity)
def test_plan_has_the_same_columns_as_the_silver_table(spark, schemas, source):
    target = f"{CATALOG}.{source.silver_table}"
    rows = [("t1", f"{source.file_prefix}_20261201_000001.csv", 1, source.header)]
    new_rows = silver.prepare_rows(lines_frame(spark, rows), source)

    plan = silver.plan_rows(new_rows, spark.table(target), source, "run-1")

    assert plan.columns == spark.table(target).columns


def test_plan_follows_rounds_of_arrival_and_only_writes_what_changed(spark, schemas):
    target = f"{CATALOG}.silver.s4_merchants"
    line_m1 = "M1;Loja A;ACTIVE;2026-12-01"
    line_m2 = "M2;Loja B;ACTIVE;2026-12-01"
    arrived_in_bronze = []

    def round_of(arrived, number):
        arrived_in_bronze.extend(arrived)
        existing = spark.table(target)
        prepared = silver.prepare_rows(lines_frame(spark, arrived_in_bronze), MERCHANTS)
        new_rows = silver.select_new_rows(prepared, existing)
        plan = silver.plan_rows(new_rows, existing, MERCHANTS, f"run{number}")
        return silver.append_rows(plan, target)

    assert round_of([("t1", FILE_A, 1, line_m1), ("t4", FILE_A, 1, line_m2)], 1) == 2
    assert round_of([("t2", FILE_B, 1, line_m1)], 2) == 1
    # Um arquivo que chega atrasado, mas vem antes na ordem de entrega, vira o ORIGINAL do M2.
    assert round_of([("t7", FILE_LATE, 1, line_m2)], 3) == 2
    assert round_of([], 4) == 0

    rows = table(spark, "silver.s4_merchants").collect()
    state = sorted(
        (row["source_record_id"], row["record_rev"], row["record_role"], row["duplicate_kind"])
        for row in rows
    )
    assert state == [
        ("t1", 1, "ORIGINAL", None),
        ("t2", 1, "DUPLICATE", "REPETICAO"),
        ("t4", 1, "ORIGINAL", None),
        ("t4", 2, "DUPLICATE", "REPETICAO"),
        ("t7", 1, "ORIGINAL", None),
    ]
    assert {row["silver_run_id"] for row in rows if row["source_record_id"] == "t4"} == {
        "run1",
        "run3",
    }


# --- Tarefa completa ------------------------------------------------------------------------


def test_first_run_loads_bronze_and_silver_and_the_current_view(spark, volume):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01", "M2;Loja Dois;ACTIVE;2026-12-01")
    put(volume, "s4_calendar_20261201_000001.csv", CALENDAR.header, "2026-12-25;false;Natal")

    ingest(spark)

    assert count(spark, "bronze.s4_merchants") == 3
    assert count(spark, "silver.s4_merchants") == 2
    assert count(spark, "silver.s4_calendar") == 1
    assert count(spark, "silver.s4_contracts") == 0
    assert count(spark, "silver.s4_merchants_current") == 2
    assert {r[3] for r in roles(spark)} == {"ORIGINAL"}


def test_second_run_with_the_same_files_writes_nothing(spark, volume):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01")
    ingest(spark)
    names = ("bronze.s4_merchants", "silver.s4_merchants")
    before = {name: count(spark, name) for name in names}

    ingest(spark)

    assert before == {name: count(spark, name) for name in names}
    assert [row[2] for row in roles(spark)] == [1]


def test_the_task_measures_exactly_the_tables_it_declares_to_the_recorder(spark, volume):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01")

    measures = ingest(spark)

    assert set(measures) == {target.table for target in targets_for("ingest_s4")}
    for measure in measures.values():
        assert isinstance(measure.duration_ms, int)
        assert measure.duration_ms >= 0


def test_the_first_run_measures_the_lines_read_and_the_rows_written_of_each_table(spark, volume):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01", "M2;Loja Dois;ACTIVE;2026-12-01")
    put(volume, "s4_calendar_20261201_000001.csv", CALENDAR.header, "2026-12-25;false;Natal")

    measures = ingest(spark)

    # Na Bronze entra a linha de cabeçalho; na Silver, só os registros.
    assert counts(measures["bronze.s4_merchants"]) == (3, 3, None)
    assert counts(measures["bronze.s4_calendar"]) == (2, 2, None)
    assert counts(measures["bronze.s4_contracts"]) == (0, 0, None)
    assert counts(measures["silver.s4_merchants"]) == (2, 2, 0)
    assert counts(measures["silver.s4_calendar"]) == (1, 1, 0)
    assert counts(measures["silver.s4_contracts"]) == (0, 0, 0)


def test_the_second_run_reads_the_files_again_but_writes_nothing(spark, volume):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01")
    ingest(spark)

    measures = ingest(spark)

    assert counts(measures["bronze.s4_merchants"]) == (2, 0, None)
    assert counts(measures["silver.s4_merchants"]) == (0, 0, 0)


def test_a_repetition_in_a_later_file_is_counted_as_a_duplicate_written_to_the_silver(
    spark, volume
):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01")
    ingest(spark)
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01", day="20261202")

    measures = ingest(spark)

    assert counts(measures["bronze.s4_merchants"]) == (4, 2, None)
    assert counts(measures["silver.s4_merchants"]) == (1, 1, 1)


def test_a_new_file_adds_only_its_own_rows(spark, volume):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01")
    ingest(spark)

    merchants_file(volume, 1, "M2;Loja Dois;ACTIVE;2026-12-01", day="20261202")
    ingest(spark)

    assert count(spark, "silver.s4_merchants") == 2
    assert {row[2] for row in roles(spark)} == {1}


def test_same_content_in_a_later_file_is_a_repetition_and_stays_out_of_the_current_view(
    spark, volume
):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01")
    ingest(spark)
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01", day="20261202")

    ingest(spark)

    assert [(r[3], r[4]) for r in roles(spark)] == [("ORIGINAL", None), ("DUPLICATE", "REPETICAO")]
    assert count(spark, "silver.s4_merchants_current") == 1
    duplicate = table(spark, "silver.s4_merchants").filter("record_role = 'DUPLICATE'").collect()[0]
    original = table(spark, "silver.s4_merchants").filter("record_role = 'ORIGINAL'").collect()[0]
    assert duplicate["related_source_record_id"] == original["source_record_id"]


def test_other_content_for_the_same_grain_is_a_conflict_and_the_first_delivery_stays_current(
    spark, volume
):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01")
    ingest(spark)
    merchants_file(volume, 1, "M1;Loja Um;INACTIVE;2026-12-01", day="20261202")

    ingest(spark)

    assert [(r[3], r[4]) for r in roles(spark)] == [("ORIGINAL", None), ("DUPLICATE", "CONFLITO")]
    assert table(spark, "silver.s4_merchants_current").collect()[0]["status"] == "ACTIVE"


def test_a_file_that_arrives_late_but_is_earlier_in_the_delivery_order_takes_over(spark, volume):
    merchants_file(volume, 1, "M1;Loja Um;INACTIVE;2026-12-01", day="20261202")
    ingest(spark)
    assert [r[3] for r in roles(spark)] == ["ORIGINAL"]

    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01", day="20261201")
    measures = ingest(spark)

    rows = table(spark, "silver.s4_merchants").orderBy("source_file", "record_rev").collect()
    assert [(r["source_file"][-19:-11], r["record_rev"], r["record_role"]) for r in rows] == [
        ("20261201", 1, "ORIGINAL"),
        ("20261202", 1, "ORIGINAL"),
        ("20261202", 2, "DUPLICATE"),
    ]
    assert table(spark, "silver.s4_merchants_current").collect()[0]["status"] == "ACTIVE"
    # Uma linha nova lida; duas gravadas (a nova e a revisão 2 da que mudou de papel); uma duplicata.
    assert counts(measures["silver.s4_merchants"]) == (1, 2, 1)


def test_two_versions_of_a_merchant_with_different_start_dates_are_two_grains(spark, volume):
    merchants_file(volume, 1, "M1;Loja Um;ACTIVE;2026-12-01", "M1;Loja Um;INACTIVE;2027-01-01")

    ingest(spark)

    assert count(spark, "silver.s4_merchants_current") == 2
    assert {r[3] for r in roles(spark)} == {"ORIGINAL"}


def test_contract_validity_view_ends_each_version_where_the_next_starts(spark, volume):
    first = "M1;DEBIT;VISA;1;1;0.015000;1;;BUSINESS;2026-12-01"
    second = "M1;DEBIT;VISA;1;1;0.012000;1;;BUSINESS;2027-02-01"
    put(volume, "s4_contracts_20261201_000001.csv", CONTRACTS.header, first, second)

    ingest(spark)

    rows = table(spark, "silver.s4_contracts_effective").orderBy("effective_from").collect()
    assert [(r["effective_from"], r["effective_to"]) for r in rows] == [
        (date(2026, 12, 1), date(2027, 2, 1)),
        (date(2027, 2, 1), None),
    ]


def test_invalid_row_stops_the_silver_but_the_bronze_keeps_the_raw_text_of_every_entity(
    spark, volume
):
    merchants_file(volume, 1, "M1;Loja Um;SUSPENSO;2026-12-01")
    put(volume, "s4_calendar_20261201_000001.csv", CALENDAR.header, "2026-12-25;false;Natal")

    with pytest.raises(ValueError, match="fora do domínio"):
        ingest(spark)

    assert count(spark, "bronze.s4_merchants") == 2
    assert count(spark, "bronze.s4_calendar") == 2
    assert count(spark, "silver.s4_merchants") == 0
    assert count(spark, "silver.s4_merchants_current") == 0


def test_loads_the_files_the_generator_writes(spark, volume):
    merchants = make_merchants(42, 6, START)
    days = calendar_days(START, date(2026, 12, 31))
    rendered = {
        "merchants": files.render_s4_merchants(merchants),
        "contracts": files.render_s4_contracts(make_contracts(42, merchants)),
        "calendar": files.render_s4_calendar(days),
    }
    for entity, content in rendered.items():
        put(volume, files.s4_file_name(entity, START), *content.splitlines())

    ingest(spark)
    ingest(spark)

    assert count(spark, "silver.s4_merchants_current") == 6
    assert count(spark, "silver.s4_contracts_current") == count(spark, "silver.s4_contracts")
    assert count(spark, "silver.s4_calendar_current") == len(days)
    assert count(spark, "silver.s4_contracts_effective") == count(
        spark, "silver.s4_contracts_current"
    )
