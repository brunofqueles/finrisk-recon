"""Testes da Bronze, da Silver e da tarefa `ingest_s2_s3` com Spark local (RECON-37).

Mesmo esquema dos testes do S4: catálogo `spark_catalog` no lugar de `recon_dev`, tabelas locais
(Parquet no lugar de Delta) e schemas `bronze` e `silver` vazios em cada teste. Os Volumes são
pastas temporárias; o rodapé (`T`) que os testes escrevem não é conferido pela Silver (a
conferência de totais é da C1, junto da `silver.file_registry`).
"""

import hashlib
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

pytest.importorskip("pyspark")

from recon.generator import files  # noqa: E402
from recon.pipeline import bronze, silver  # noqa: E402
from recon.pipeline.executions_model import targets_for  # noqa: E402
from recon.pipeline.sources import S2_S3_SOURCES, S2_SETTLEMENT_LINES, S3_BANK_ENTRIES  # noqa: E402
from recon.tasks import generate_debit, ingest_s2_s3  # noqa: E402
from recon.tasks.init_landing import SOURCE_VOLUMES  # noqa: E402

CATALOG = "spark_catalog"
S2 = S2_SETTLEMENT_LINES
S3 = S3_BANK_ENTRIES

S2_TABLE = "silver.s2_settlement_lines"
S3_TABLE = "silver.s3_bank_entries"

FILE_S2 = "s2_20261202_000001.csv"
FILE_S3 = "s3_20261202_000001.csv"

ITEM = "I;PAY-1;M1;N1;C1;1;;;100.00;1.50;98.50;2026-12-02;PAID;false"
ADJUSTMENT = "A;PAY-1;M1;N1;C1;1;CANCELLATION;1;;;-10.00;2026-12-02;PAID;false"
ADJUSTMENT_WITHOUT_ORIGIN = "A;PAY-2;;;;;DEBIT_COMPENSATION;1;;;-5.00;2026-12-02;PAID;false"
ENTRY = "E;BE-1;2026-12-02;98.50;PAY-1;CREDITO TESTE"


@pytest.fixture
def volumes(spark, tmp_path, monkeypatch):
    """Volumes `s2_liquidacao` e `s3_extrato` de mentira, com schemas vazios."""
    for schema in ("bronze", "silver"):
        spark.sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    root = tmp_path / "recon_dev" / "landing"
    for source in S2_S3_SOURCES:
        (root / source.volume).mkdir(parents=True)
    monkeypatch.setattr(ingest_s2_s3, "volume_path", lambda catalog, name: str(root / name))
    return SimpleNamespace(root=tmp_path, s2=root / S2.volume, s3=root / S3.volume)


def put(directory, name, *lines):
    (directory / name).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def s2_file(volumes, *records, day="20261202", sequence=1):
    """Arquivo do S2 com cabeçalho, os registros dados e rodapé."""
    put(volumes.s2, f"s2_{day}_{sequence:06d}.csv", "H;2026-12-02;1", *records, "T;0;0.00")


def s3_file(volumes, *records, day="20261202", sequence=1):
    """Arquivo do S3 com cabeçalho, os lançamentos dados e rodapé."""
    put(volumes.s3, f"s3_{day}_{sequence:06d}.csv", "H;2026-12-02;1", *records, "T;0;0.00")


def ingest(spark):
    return ingest_s2_s3.run(spark, SimpleNamespace(catalog=CATALOG))


def counts(measure):
    """O que a tarefa mediu de uma tabela: (lidas, gravadas, duplicadas)."""
    return (measure.rows_read, measure.rows_written, measure.rows_duplicate)


def table(spark, name):
    return spark.table(f"{CATALOG}.{name}")


def count(spark, name):
    return table(spark, name).count()


def lines_frame(spark, rows):
    """Linhas cruas como a Silver as lê da Bronze: (identificador, arquivo, ocorrência, linha)."""
    return spark.createDataFrame(
        rows, "source_record_id string, source_file string, occurrence_no int, raw_line string"
    )


def prepare(spark, source, source_file, *lines):
    """Passa linhas cruas (ids t1, t2, ...) pela preparação da Silver."""
    rows = [(f"t{index}", source_file, 1, line) for index, line in enumerate(lines, start=1)]
    return silver.prepare_rows(lines_frame(spark, rows), source)


def prepare_s2(spark, *lines, source_file=FILE_S2):
    return prepare(spark, S2, source_file, *lines)


def prepare_s3(spark, *lines, source_file=FILE_S3):
    return prepare(spark, S3, source_file, *lines)


def sha(*parts):
    """sha2 de 256 bits dos valores unidos por `|`, calculado fora do Spark."""
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def roles(spark, name=S3_TABLE, key="bank_entry_id"):
    """Linhas da Silver como (chave, dia do arquivo, revisão, papel, subtipo), em ordem estável."""
    rows = table(spark, name).collect()
    return sorted(
        (
            (
                row[key],
                row["source_file"][-19:-11],
                row["record_rev"],
                row["record_role"],
                row["duplicate_kind"],
            )
            for row in rows
        ),
        key=lambda item: (item[1], item[2], item[0]),
    )


# --- Bronze ---------------------------------------------------------------------------------


def read_bronze_rows(spark, directory, source, run_id="run-1"):
    lines = bronze.read_raw_lines(spark, str(directory), source)
    return bronze.add_control_columns(bronze.add_identity(lines, source), run_id)


def test_bronze_keeps_header_records_and_footer_as_raw_text(spark, volumes):
    s2_file(volumes, ITEM)

    rows = read_bronze_rows(spark, volumes.s2, S2).collect()

    assert sorted(row["raw_line"][0] for row in rows) == ["H", "I", "T"]
    assert {row["source_file"] for row in rows} == {FILE_S2}
    assert {row["ingest_run_id"] for row in rows} == {"run-1"}


def test_bronze_reads_only_the_files_with_the_prefix_of_the_source(spark, volumes):
    s2_file(volumes, ITEM)
    put(volumes.s2, "s3_20261202_000001.csv", "H;2026-12-02;1", ENTRY, "T;1;98.50")

    rows = read_bronze_rows(spark, volumes.s2, S2).collect()

    assert {row["source_file"] for row in rows} == {FILE_S2}


def test_header_and_footer_lines_of_two_files_do_not_collide(spark, volumes):
    s3_file(volumes, ENTRY, day="20261202")
    s3_file(volumes, ENTRY, day="20261203")

    rows = read_bronze_rows(spark, volumes.s3, S3).collect()

    assert len(rows) == 6
    assert len({row["source_record_id"] for row in rows}) == 6


# --- Silver: interpretação ------------------------------------------------------------------


def test_prepare_skips_header_and_footer_of_both_sources(spark):
    s2 = prepare_s2(spark, "H;2026-12-02;1", ITEM, "T;1;98.50")
    s3 = prepare_s3(spark, "H;2026-12-02;1", ENTRY, "T;1;98.50")

    assert [row["source_record_id"] for row in s2.collect()] == ["t2"]
    assert [row["source_record_id"] for row in s3.collect()] == ["t2"]


def test_prepare_converts_the_types_of_an_s2_item(spark):
    row = prepare_s2(spark, ITEM).collect()[0]

    assert (row["record_type"], row["payment_id"], row["merchant_id"]) == ("I", "PAY-1", "M1")
    assert row["installment_number"] == 1
    assert (row["adjustment_type"], row["adjustment_seq"]) == (None, None)
    assert (row["gross_amount"], row["fee_amount"], row["net_amount"]) == (
        Decimal("100.00"),
        Decimal("1.50"),
        Decimal("98.50"),
    )
    assert row["payment_date"] == date(2026, 12, 2)
    assert (row["payment_status"], row["resend_flag"]) == ("PAID", False)
    assert row["reference_date"] == date(2026, 12, 2)
    assert row["file_sequence"] == 1


def test_prepare_converts_the_types_of_an_s3_entry(spark):
    frame = prepare_s3(spark, ENTRY)
    row = frame.collect()[0]

    assert (row["bank_entry_id"], row["payment_reference"]) == ("BE-1", "PAY-1")
    assert row["entry_date"] == date(2026, 12, 2)
    assert row["amount"] == Decimal("98.50")
    assert row["description"] == "CREDITO TESTE"
    assert "raw_line" not in frame.columns


def test_s3_description_is_optional(spark):
    row = prepare_s3(spark, "E;BE-1;2026-12-02;98.50;PAY-1;").collect()[0]

    assert row["description"] is None


BAD_LINES = [
    (
        S2,
        "I;PAY-1;;N1;C1;1;;;100.00;1.50;98.50;2026-12-02;PAID;false",
        "merchant_id ausente (obrigatório em I)",
    ),
    (
        S2,
        "I;PAY-1;M1;N1;C1;1;;;100.00;1.50;98.00;2026-12-02;PAID;false",
        "esperado gross_amount - fee_amount",
    ),
    (
        S2,
        "A;PAY-1;M1;N1;C1;1;;1;;;-10.00;2026-12-02;PAID;false",
        "adjustment_type ausente (obrigatório em A)",
    ),
    (
        S2,
        "A;PAY-1;M1;N1;C1;1;CANCELLATION;;;;-10.00;2026-12-02;PAID;false",
        "adjustment_seq ausente (obrigatório em A)",
    ),
    (
        S2,
        "I;PAY-1;M1;N1;C1;1;;;100.00;1.50;98.50;2026-12-02;PENDING;false",
        "payment_status = 'PENDING' fora do domínio",
    ),
    (
        S2,
        "I;PAY-1;M1;N1;C1;1;;;100.00;1.50;98.50;2026-12;PAID;false",
        "payment_date = '2026-12' não é date",
    ),
    (
        S2,
        "I;PAY-1;M1;N1;C1;1;;;100.005;1.50;98.50;2026-12-02;PAID;false",
        "gross_amount = '100.005' não é decimal(18,2)",
    ),
    (
        S2,
        "I;PAY-1;M1;N1;C1;1;;;100.00;1.50;98.50;2026-12-02;PAID",
        "número de campos = 13, esperado 14",
    ),
    (
        S2,
        "X;PAY-1;M1;N1;C1;1;;;100.00;1.50;98.50;2026-12-02;PAID;false",
        "record_type = 'X' fora do domínio",
    ),
    (
        S2,
        "I;PAY-1;M1;N1;C1;1;;;100.00;1.50;98.50;2026-12-02;PAID;S",
        "resend_flag = 'S' não é boolean",
    ),
    (S2, "", "record_type ausente (obrigatório)"),
    (S3, "E;BE-1;2026-12-02;10.00;;CREDITO TESTE", "payment_reference ausente (obrigatório)"),
    (S3, "E;BE-1;2026-12-02;10.00;PAY-1", "número de campos = 5, esperado 6"),
    (
        S3,
        "I;PAY-1;M1;N1;C1;1;;;100.00;1.50;98.50;2026-12-02;PAID;false",
        "record_type = 'I' fora do domínio",
    ),
]


@pytest.mark.parametrize(("source", "line", "message"), BAD_LINES)
def test_an_invalid_line_stops_the_preparation_with_the_reason(spark, source, line, message):
    with pytest.raises(ValueError) as error:
        prepare(spark, source, f"{source.file_prefix}_20261202_000001.csv", line).collect()

    assert message in str(error.value)
    assert f"{source.code.upper()} {source.entity}" in str(error.value)


def test_a_file_name_outside_the_pattern_is_invalid(spark):
    with pytest.raises(ValueError, match="fora do padrão s2_AAAAMMDD_NNNNNN.csv"):
        prepare_s2(spark, ITEM, source_file="liquidacao_20261202.csv").collect()


def test_net_amount_is_only_checked_in_items_not_in_adjustments(spark):
    rows = prepare_s2(spark, ADJUSTMENT, ADJUSTMENT_WITHOUT_ORIGIN).collect()

    assert [row["net_amount"] for row in rows] == [Decimal("-10.00"), Decimal("-5.00")]


# --- Silver: chaves -------------------------------------------------------------------------


def test_keys_of_the_s2_follow_the_data_model(spark):
    lines = [
        ITEM,  # t1
        ITEM.replace(";false", ";true"),  # t2: só o resend_flag muda
        ITEM.replace("1.50;98.50", "2.50;97.50"),  # t3: taxa e líquido mudam
        ITEM.replace(";N1;C1;1;", ";N1;C1;2;"),  # t4: outra parcela
        ADJUSTMENT,  # t5: ajuste com origem
        ADJUSTMENT_WITHOUT_ORIGIN,  # t6: ajuste sem origem
        ADJUSTMENT_WITHOUT_ORIGIN.replace("PAY-2", "PAY-3"),  # t7: outro pagamento sem origem
    ]
    got = {row["source_record_id"]: row for row in prepare_s2(spark, *lines).collect()}
    transaction_key = sha("M1", "N1", "C1")

    assert got["t1"].transaction_key == transaction_key
    assert got["t1"].business_key == sha(transaction_key, "1", "I", "", "")
    assert (got["t2"].business_key, got["t2"].content_hash) == (
        got["t1"].business_key,
        got["t1"].content_hash,
    )
    assert got["t3"].business_key == got["t1"].business_key
    assert got["t3"].content_hash != got["t1"].content_hash
    assert got["t4"].business_key != got["t1"].business_key
    assert got["t5"].transaction_key == transaction_key
    assert got["t5"].business_key == sha(transaction_key, "1", "A", "CANCELLATION", "1")
    assert got["t6"].transaction_key is None
    assert got["t6"].business_key == sha("PAYMENT:PAY-2", "", "A", "DEBIT_COMPENSATION", "1")
    assert got["t7"].business_key != got["t6"].business_key


def test_keys_of_the_s3_are_the_bank_entry_and_its_content(spark):
    lines = [
        ENTRY,  # t1
        ENTRY.replace("98.50", "99.00"),  # t2: outro valor, mesmo lançamento
        ENTRY.replace("BE-1", "BE-2"),  # t3: outro lançamento
    ]
    got = {row["source_record_id"]: row for row in prepare_s3(spark, *lines).collect()}

    assert got["t1"].business_key == sha("BE-1")
    assert got["t2"].business_key == got["t1"].business_key
    assert got["t2"].content_hash != got["t1"].content_hash
    assert got["t3"].business_key != got["t1"].business_key


# --- Silver: ordem de colunas ----------------------------------------------------------------


def test_silver_tables_hold_each_value_in_the_column_of_its_name(spark, volumes):
    # `insertInto` casa as colunas por posição: o plano precisa sair na ordem da tabela.
    s2_file(volumes, ITEM)
    s3_file(volumes, ENTRY)

    ingest(spark)

    item = table(spark, S2_TABLE).collect()[0]
    entry = table(spark, S3_TABLE).collect()[0]
    assert item["transaction_key"] == sha("M1", "N1", "C1")
    assert (item["installment_number"], item["gross_amount"]) == (1, Decimal("100.00"))
    assert (item["net_amount"], item["payment_status"], item["resend_flag"]) == (
        Decimal("98.50"),
        "PAID",
        False,
    )
    assert (entry["bank_entry_id"], entry["amount"], entry["payment_reference"]) == (
        "BE-1",
        Decimal("98.50"),
        "PAY-1",
    )
    assert "record_type" not in table(spark, S3_TABLE).columns
    assert table(spark, S2_TABLE).columns == [name for name, _ in S2.silver_columns]
    assert table(spark, S3_TABLE).columns == [name for name, _ in S3.silver_columns]


# --- Tarefa de ponta a ponta -----------------------------------------------------------------


def test_cold_start_creates_the_tables_and_loads_both_sources(spark, volumes):
    s2_file(volumes, ITEM, ADJUSTMENT, ADJUSTMENT_WITHOUT_ORIGIN)
    s3_file(volumes, ENTRY)

    ingest(spark)

    assert count(spark, "bronze.s2_settlement_lines") == 5
    assert count(spark, "bronze.s3_bank_entries") == 3
    assert count(spark, S2_TABLE) == 3
    assert count(spark, S3_TABLE) == 1
    assert count(spark, "silver.s2_settlement_lines_current") == 3
    assert count(spark, "silver.s3_bank_entries_current") == 1
    assert {row["record_role"] for row in table(spark, S2_TABLE).collect()} == {"ORIGINAL"}


def test_the_task_measures_exactly_the_tables_it_declares_to_the_recorder(spark, volumes):
    s2_file(volumes, ITEM)
    s3_file(volumes, ENTRY)

    measures = ingest(spark)

    assert set(measures) == {target.table for target in targets_for("ingest_s2_s3")}
    for measure in measures.values():
        assert isinstance(measure.duration_ms, int)
        assert measure.duration_ms >= 0


def test_the_first_run_measures_the_lines_read_and_the_rows_written_of_each_table(spark, volumes):
    s2_file(volumes, ITEM, ADJUSTMENT, ADJUSTMENT_WITHOUT_ORIGIN)
    s3_file(volumes, ENTRY)

    measures = ingest(spark)

    # Na Bronze entram cabeçalho e rodapé; na Silver, só os registros.
    assert counts(measures["bronze.s2_settlement_lines"]) == (5, 5, None)
    assert counts(measures["bronze.s3_bank_entries"]) == (3, 3, None)
    assert counts(measures[S2_TABLE]) == (3, 3, 0)
    assert counts(measures[S3_TABLE]) == (1, 1, 0)


def test_the_second_run_reads_the_files_again_but_writes_nothing(spark, volumes):
    s2_file(volumes, ITEM)
    s3_file(volumes, ENTRY)
    ingest(spark)

    measures = ingest(spark)

    assert counts(measures["bronze.s3_bank_entries"]) == (3, 0, None)
    assert counts(measures[S3_TABLE]) == (0, 0, 0)
    assert counts(measures[S2_TABLE]) == (0, 0, 0)


def test_a_repetition_in_a_later_file_is_counted_as_a_duplicate_written_to_the_silver(
    spark, volumes
):
    s3_file(volumes, ENTRY)
    ingest(spark)
    s3_file(volumes, ENTRY, day="20261203")

    measures = ingest(spark)

    assert counts(measures["bronze.s3_bank_entries"]) == (6, 3, None)
    assert counts(measures[S3_TABLE]) == (1, 1, 1)


def test_second_run_with_the_same_files_writes_nothing(spark, volumes):
    s2_file(volumes, ITEM)
    s3_file(volumes, ENTRY)
    ingest(spark)
    names = ("bronze.s2_settlement_lines", S2_TABLE, "bronze.s3_bank_entries", S3_TABLE)
    before = {name: count(spark, name) for name in names}

    ingest(spark)

    assert before == {name: count(spark, name) for name in names}
    assert [row[2] for row in roles(spark)] == [1]


def test_a_new_file_adds_only_its_own_rows(spark, volumes):
    s3_file(volumes, ENTRY)
    ingest(spark)

    s3_file(volumes, ENTRY.replace("BE-1", "BE-2"), day="20261203")
    ingest(spark)

    assert count(spark, S3_TABLE) == 2
    assert {row[2] for row in roles(spark)} == {1}


def test_same_content_in_a_later_file_is_a_repetition_and_stays_out_of_the_current_view(
    spark, volumes
):
    s3_file(volumes, ENTRY)
    ingest(spark)
    s3_file(volumes, ENTRY, day="20261203")

    ingest(spark)

    assert [(r[3], r[4]) for r in roles(spark)] == [("ORIGINAL", None), ("DUPLICATE", "REPETICAO")]
    assert count(spark, "silver.s3_bank_entries_current") == 1


def test_other_content_for_the_same_grain_is_a_conflict_and_the_first_delivery_stays_current(
    spark, volumes
):
    s3_file(volumes, ENTRY)
    ingest(spark)
    s3_file(volumes, ENTRY.replace("98.50", "99.00"), day="20261203")

    ingest(spark)

    assert [(r[3], r[4]) for r in roles(spark)] == [("ORIGINAL", None), ("DUPLICATE", "CONFLITO")]
    assert table(spark, "silver.s3_bank_entries_current").collect()[0]["amount"] == Decimal("98.50")


def test_a_file_that_arrives_late_but_is_earlier_in_the_delivery_order_takes_over(spark, volumes):
    s3_file(volumes, ENTRY.replace("98.50", "99.00"), day="20261203")
    ingest(spark)

    s3_file(volumes, ENTRY, day="20261202")
    ingest(spark)

    assert [(r[1], r[2], r[3], r[4]) for r in roles(spark)] == [
        ("20261202", 1, "ORIGINAL", None),
        ("20261203", 1, "ORIGINAL", None),
        ("20261203", 2, "DUPLICATE", "CONFLITO"),
    ]
    assert table(spark, "silver.s3_bank_entries_current").collect()[0]["amount"] == Decimal("98.50")


def test_item_and_adjustments_of_the_same_payment_are_different_records(spark, volumes):
    s2_file(volumes, ITEM, ADJUSTMENT, ADJUSTMENT_WITHOUT_ORIGIN)

    ingest(spark)

    rows = {
        row["record_type"] + (row["adjustment_type"] or ""): row
        for row in table(spark, S2_TABLE).collect()
    }
    assert set(rows) == {"I", "ACANCELLATION", "ADEBIT_COMPENSATION"}
    assert rows["I"]["transaction_key"] == rows["ACANCELLATION"]["transaction_key"]
    assert rows["ADEBIT_COMPENSATION"]["transaction_key"] is None
    assert len({row["business_key"] for row in rows.values()}) == 3


def test_the_resend_flag_does_not_change_the_classification_yet(spark, volumes):
    # RECON-73 transforma o reenvio em CORRECTION; até lá, o mesmo conteúdo é uma repetição.
    s2_file(volumes, ITEM)
    ingest(spark)
    s2_file(volumes, ITEM.replace(";false", ";true"), day="20261203")

    ingest(spark)

    rows = roles(spark, S2_TABLE, "payment_id")
    assert [(r[3], r[4]) for r in rows] == [("ORIGINAL", None), ("DUPLICATE", "REPETICAO")]


def test_invalid_row_stops_the_silver_but_the_bronze_keeps_the_raw_text_of_both_sources(
    spark, volumes
):
    s2_file(volumes, ITEM.replace("PAID", "PENDING"))
    s3_file(volumes, ENTRY)

    with pytest.raises(ValueError, match="S2 settlement_lines.*fora do domínio"):
        ingest(spark)

    assert count(spark, "bronze.s2_settlement_lines") == 3
    assert count(spark, "bronze.s3_bank_entries") == 3
    assert count(spark, S2_TABLE) == 0
    assert count(spark, S3_TABLE) == 0


def test_loads_the_files_the_generator_writes(spark, volumes):
    arguments = {
        "catalog": "recon_dev",
        "reference_date": "2026-12-02",
        "seed": "42",
        "transactions_per_day": "300",
        "history_start": "2026-12-01",
    }
    for volume in SOURCE_VOLUMES:
        (volumes.root / "recon_dev" / "landing" / volume).mkdir(parents=True, exist_ok=True)
    generate_debit.generate(volumes_root=volumes.root, **arguments)
    s2_lines = (volumes.s2 / FILE_S2).read_text(encoding="utf-8").splitlines()
    s3_lines = (volumes.s3 / FILE_S3).read_text(encoding="utf-8").splitlines()
    items = [line for line in s2_lines if line.startswith("I;")]
    entries = [line for line in s3_lines if line.startswith("E;")]

    ingest(spark)
    ingest(spark)

    assert len(items) > 0
    assert count(spark, S2_TABLE) == len(items)
    assert count(spark, S3_TABLE) == len(entries)
    assert count(spark, "silver.s2_settlement_lines_current") == len(items)
    assert count(spark, "silver.s3_bank_entries_current") == len(entries)
    assert s2_lines[-1].split(";")[1] == str(len(items))
    assert s3_lines[-1].split(";")[1] == str(len(entries))
    assert files.s2_file_name(date(2026, 12, 2)) == FILE_S2
