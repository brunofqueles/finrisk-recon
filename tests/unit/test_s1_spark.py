"""Testes da Bronze em streaming, da Silver e da tarefa `ingest_s1` com Spark local (RECON-38).

Mesmo esquema dos testes do S4 e do S2 e S3: catálogo `spark_catalog` no lugar de `recon_dev`,
tabelas locais (Parquet no lugar de Delta) e schemas `bronze` e `silver` vazios em cada teste. O
Volume de landing e a pasta de checkpoint são pastas temporárias. Sem Delta aqui, o histórico da
tabela (`DESCRIBE HISTORY`) só foi conferido no notebook, no Databricks. O que os testes locais
não provam é o `foreachBatch` rodando no Spark Connect do serverless: isso é provado no job.
"""

import hashlib
import json
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest

pytest.importorskip("pyspark")

from pyspark import cloudpickle  # noqa: E402

from recon.pipeline import bronze, ddl, silver  # noqa: E402
from recon.pipeline.executions_model import targets_for  # noqa: E402
from recon.pipeline.sources import S1_GATEWAY_EVENTS  # noqa: E402
from recon.tasks import generate_debit, ingest_s1  # noqa: E402
from recon.tasks.init_landing import SOURCE_VOLUMES  # noqa: E402

CATALOG = "spark_catalog"
S1 = S1_GATEWAY_EVENTS
BRONZE_TABLE = "bronze.s1_gateway_events"
SILVER_TABLE = "silver.s1_events"
CURRENT_VIEW = "silver.s1_events_current"

FILE_1 = "s1_20261202_000001.json"
FILE_2 = "s1_20261202_000002.json"
FILE_NEXT_DAY = "s1_20261203_000001.json"
FILE_PREVIOUS_DAY = "s1_20261201_000001.json"

EPOCH = str(int(datetime(2026, 12, 2, 10, 15, 30, tzinfo=UTC).timestamp()))


def make_line(**changes):
    """Linha JSON de teste no formato do gerador; `changes` troca ou, com None, tira campos."""
    record = {
        "event_id": "EVT-20261202-0000001",
        "merchant_id": "M1",
        "nsu": "N1",
        "authorization_code": "C1",
        "event_type": "AUTHORIZED",
        "event_seq": 1,
        "event_time": "2026-12-02T10:15:30Z",
        "amount": "100.00",
        "product": "DEBIT",
        "brand": "VISA",
        "installments": 1,
    }
    record.update(changes)
    record = {key: value for key, value in record.items() if value is not None}
    return json.dumps(record, separators=(",", ":"))


@pytest.fixture
def landing(spark, tmp_path, monkeypatch):
    """Volume `s1_gateway` e pasta de checkpoint de mentira, com schemas vazios."""
    for schema in ("bronze", "silver"):
        spark.sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    root = tmp_path / "recon_dev" / "landing"
    s1 = root / S1.volume
    s1.mkdir(parents=True)
    checkpoints = tmp_path / "ops" / "checkpoints"
    monkeypatch.setattr(ingest_s1, "volume_path", lambda catalog, name: str(root / name))
    monkeypatch.setattr(ingest_s1, "checkpoint_path", lambda catalog, name: str(checkpoints / name))
    return SimpleNamespace(root=tmp_path, s1=s1, checkpoint=checkpoints / S1.checkpoint_name)


def put(directory, name, *lines):
    (directory / name).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def ingest(spark):
    return ingest_s1.run(spark, SimpleNamespace(catalog=CATALOG))


def counts(measure):
    """O que a tarefa mediu de uma tabela: (lidas, gravadas, duplicadas)."""
    return (measure.rows_read, measure.rows_written, measure.rows_duplicate)


def create_tables(spark):
    for statement in ddl.build_gateway_statements(CATALOG):
        spark.sql(statement)


def stream(spark, landing, run_id):
    """Só a Bronze em streaming (as tabelas precisam existir); devolve as linhas desta execução."""
    return bronze.ingest_stream(
        spark,
        str(landing.s1),
        S1,
        f"{CATALOG}.{S1.bronze_table}",
        str(landing.checkpoint),
        run_id,
    )


def table(spark, name):
    return spark.table(f"{CATALOG}.{name}")


def count(spark, name):
    return table(spark, name).count()


def lines_frame(spark, rows):
    """Linhas cruas como a Silver as lê da Bronze: (identificador, arquivo, ocorrência, linha)."""
    return spark.createDataFrame(
        rows, "source_record_id string, source_file string, occurrence_no int, raw_line string"
    )


def prepare_rows(spark, rows):
    return silver.prepare_rows(lines_frame(spark, rows), S1)


def prepare(spark, *lines, source_file=FILE_1):
    """Passa linhas cruas (ids t1, t2, ...) do mesmo arquivo pela preparação da Silver."""
    rows = [(f"t{index}", source_file, 1, line) for index, line in enumerate(lines, start=1)]
    return prepare_rows(spark, rows)


def sha(*parts):
    """sha2 de 256 bits dos valores unidos por `|`, calculado fora do Spark."""
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def roles(spark):
    """Linhas da Silver como (event_id, dia do arquivo, revisão, papel, subtipo), em ordem estável."""
    rows = table(spark, SILVER_TABLE).collect()
    return sorted(
        (
            (
                row["event_id"],
                row["source_file"][3:11],
                row["record_rev"],
                row["record_role"],
                row["duplicate_kind"],
            )
            for row in rows
        ),
        key=lambda item: (item[1], item[2], item[0]),
    )


# --- Bronze em streaming ---------------------------------------------------------------------


def test_bronze_keeps_each_json_line_as_raw_text_with_its_file_name(spark, landing):
    create_tables(spark)
    put(landing.s1, FILE_1, make_line(), make_line(event_type="CAPTURED"))

    assert stream(spark, landing, "run-1") == 2

    rows = table(spark, BRONZE_TABLE).collect()
    assert sorted(row["raw_line"] for row in rows) == sorted(
        [make_line(), make_line(event_type="CAPTURED")]
    )
    assert {row["source_file"] for row in rows} == {FILE_1}
    assert {row["ingest_run_id"] for row in rows} == {"run-1"}
    assert [name for name in table(spark, BRONZE_TABLE).columns] == [
        name for name, _ in bronze.BRONZE_COLUMNS
    ]


def test_the_stream_reads_only_the_json_files_with_the_prefix_of_the_source(spark, landing):
    create_tables(spark)
    put(landing.s1, FILE_1, make_line())
    put(landing.s1, "s2_20261202_000001.json", make_line(event_id="OUTRA-FONTE"))
    put(landing.s1, "s1_20261202_000002.csv", make_line(event_id="OUTRO-FORMATO"))

    assert stream(spark, landing, "run-1") == 1

    assert {row["source_file"] for row in table(spark, BRONZE_TABLE).collect()} == {FILE_1}


def test_a_second_run_with_the_same_files_reads_and_writes_nothing(spark, landing):
    create_tables(spark)
    put(landing.s1, FILE_1, make_line(), make_line(event_type="CAPTURED"))
    stream(spark, landing, "run-1")

    assert stream(spark, landing, "run-2") == 0

    assert count(spark, BRONZE_TABLE) == 2


def test_a_new_file_after_the_checkpoint_adds_only_its_own_rows(spark, landing):
    create_tables(spark)
    put(landing.s1, FILE_1, make_line(), make_line(event_type="CAPTURED"))
    first = stream(spark, landing, "run-1")

    put(landing.s1, FILE_2, make_line(event_id="EVT-2", nsu="N2"))
    second = stream(spark, landing, "run-2")
    third = stream(spark, landing, "run-3")

    assert (first, second, third) == (2, 1, 0)
    assert count(spark, BRONZE_TABLE) == 3
    new_file = [r for r in table(spark, BRONZE_TABLE).collect() if r["source_file"] == FILE_2]
    assert {row["ingest_run_id"] for row in new_file} == {"run-2"}


def test_losing_the_checkpoint_does_not_duplicate_the_bronze(spark, landing):
    # O stream relê os arquivos; o `source_record_id` na tabela é que barra o que já entrou.
    create_tables(spark)
    put(landing.s1, FILE_1, make_line(), make_line(event_type="CAPTURED"))
    stream(spark, landing, "run-1")
    shutil.rmtree(landing.checkpoint)

    assert stream(spark, landing, "run-2") == 0

    assert count(spark, BRONZE_TABLE) == 2
    assert count(spark, BRONZE_TABLE) == len(
        {row["source_record_id"] for row in table(spark, BRONZE_TABLE).collect()}
    )


def test_identical_lines_of_one_file_get_different_occurrences_and_ids(spark, landing):
    # A ocorrência usa uma janela, calculada dentro do foreachBatch (um stream não a aceita).
    create_tables(spark)
    put(landing.s1, FILE_1, make_line(), make_line(), make_line(event_type="CAPTURED"))

    assert stream(spark, landing, "run-1") == 3

    rows = table(spark, BRONZE_TABLE).collect()
    repeated = [row for row in rows if row["raw_line"] == make_line()]
    assert sorted(row["occurrence_no"] for row in repeated) == [1, 2]
    assert len({row["source_record_id"] for row in rows}) == 3


def test_the_same_line_in_two_files_has_two_identities(spark, landing):
    create_tables(spark)
    put(landing.s1, FILE_1, make_line())
    put(landing.s1, FILE_2, make_line())

    assert stream(spark, landing, "run-1") == 2

    assert len({row["source_record_id"] for row in table(spark, BRONZE_TABLE).collect()}) == 2


def test_the_serialized_callback_does_not_need_the_recon_package_on_the_other_side():
    # No Spark Connect o foreachBatch roda num processo do servidor, sem a pasta `src` no
    # `sys.path`. Este teste desserializa a função num Python isolado, sem `recon`.
    bronze._ship_code_with_the_callback()
    callback = bronze.make_batch_processor(S1, f"{CATALOG}.{S1.bronze_table}", "run-1")
    script = (
        "import pickle, sys\n"
        "callback = pickle.loads(sys.stdin.buffer.read())\n"
        "assert 'recon' not in sys.modules, 'recon foi importado'\n"
        "print(callback.__name__)\n"
    )

    result = subprocess.run(
        [sys.executable, "-I", "-c", script],
        input=cloudpickle.dumps(callback),
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr.decode()
    assert result.stdout.decode().strip() == "process_batch"


# --- Silver: interpretação ------------------------------------------------------------------


def test_prepare_converts_the_types_of_an_event(spark):
    frame = prepare(spark, make_line())
    row = frame.collect()[0]

    assert (row["event_id"], row["merchant_id"], row["nsu"]) == ("EVT-20261202-0000001", "M1", "N1")
    assert (row["event_type"], row["event_seq"], row["installments"]) == ("AUTHORIZED", 1, 1)
    assert row["amount"] == Decimal("100.00")
    assert (row["product"], row["brand"]) == ("DEBIT", "VISA")
    assert (
        row["event_time"].timestamp() == datetime(2026, 12, 2, 10, 15, 30, tzinfo=UTC).timestamp()
    )
    assert row["reference_date"] == date(2026, 12, 2)
    assert row["file_sequence"] == 1
    assert "raw_line" not in frame.columns
    assert "problems" not in frame.columns


def test_a_number_written_as_a_json_number_or_as_text_is_the_same_value(spark):
    rows = prepare(spark, make_line(), make_line(event_seq="1", installments="1")).collect()

    assert {(row["event_seq"], row["installments"]) for row in rows} == {(1, 1)}


def test_an_amount_written_as_a_json_number_is_read_with_two_decimals(spark):
    # O `get_json_object` devolve o número reescrito (100.5 em vez de 100.50); o valor é o mesmo.
    rows = prepare(spark, make_line(amount=100.5), make_line(amount=100)).collect()

    assert [row["amount"] for row in rows] == [Decimal("100.50"), Decimal("100.00")]


BAD_LINES = [
    ("sem event_id", make_line(event_id=None), "event_id ausente (obrigatório)"),
    ("sem merchant_id", make_line(merchant_id=None), "merchant_id ausente (obrigatório)"),
    ("campo vazio", make_line(nsu=" "), "nsu ausente (obrigatório)"),
    ("campo que falta", make_line(brand=None), "brand ausente (obrigatório)"),
    (
        "campo com null no JSON",
        make_line().replace('"brand":"VISA"', '"brand":null'),
        "brand ausente (obrigatório)",
    ),
    (
        "tipo de evento fora do domínio",
        make_line(event_type="PENDING"),
        "event_type = 'PENDING' fora do domínio",
    ),
    ("produto fora do domínio", make_line(product="PIX"), "product = 'PIX' fora do domínio"),
    (
        "valor com 3 casas decimais",
        make_line(amount="100.005"),
        "amount = '100.005' não é decimal(18,2)",
    ),
    ("valor não numérico", make_line(amount="abc"), "amount = 'abc' não é decimal(18,2)"),
    (
        "hora fora do formato com Z",
        make_line(event_time="2026-12-02 10:15:30"),
        "event_time = '2026-12-02 10:15:30' não é timestamp",
    ),
    (
        "hora impossível",
        make_line(event_time="2026-12-02T25:15:30Z"),
        "event_time = '2026-12-02T25:15:30Z' não é timestamp",
    ),
    ("sequência não numérica", make_line(event_seq="x"), "event_seq = 'x' não é int"),
    ("parcelas com decimal", make_line(installments=1.5), "installments = '1.5' não é int"),
    ("texto que não é JSON", "texto solto", "event_id ausente (obrigatório)"),
    ("JSON cortado no meio", make_line()[:-25], "event_id ausente (obrigatório)"),
    ("linha vazia", "", "event_id ausente (obrigatório)"),
]


@pytest.mark.parametrize(("case", "line", "message"), BAD_LINES, ids=[c[0] for c in BAD_LINES])
def test_an_invalid_line_stops_the_preparation_with_the_reason(spark, case, line, message):
    with pytest.raises(ValueError) as error:
        prepare(spark, line).collect()

    assert message in str(error.value)
    assert "S1 events" in str(error.value)


@pytest.mark.parametrize(
    "file_name",
    ["s1_20261301_000001.json", "s1_20261202_1.json", "s1_20261202_000001.csv", "eventos.json"],
)
def test_a_file_name_outside_the_pattern_is_invalid(spark, file_name):
    with pytest.raises(ValueError, match="fora do padrão s1_AAAAMMDD_NNNNNN.json"):
        prepare(spark, make_line(), source_file=file_name).collect()


def test_the_file_name_is_read_without_the_folder(spark):
    row = prepare(spark, make_line(), source_file="pasta/s1_20261203_000007.json").collect()[0]

    assert (row["reference_date"], row["file_sequence"]) == (date(2026, 12, 3), 7)


# --- Silver: chaves -------------------------------------------------------------------------


def test_keys_follow_the_data_model(spark):
    lines = [
        make_line(),  # t1: autorização
        make_line(event_id="EVT-OUTRO"),  # t2: só o event_id muda
        make_line(amount="120.00"),  # t3: valor diferente
        make_line(event_type="CAPTURED"),  # t4: outro tipo de evento
        make_line(event_seq=2),  # t5: outra sequência
        make_line(nsu="N2"),  # t6: outra transação
        make_line(event_time="2026-12-02T10:15:31Z"),  # t7: um segundo depois
    ]
    got = {row["source_record_id"]: row for row in prepare(spark, *lines).collect()}
    transaction_key = sha("M1", "N1", "C1")

    assert got["t1"].transaction_key == transaction_key
    assert got["t1"].business_key == sha(transaction_key, "AUTHORIZED", "1")
    assert got["t1"].content_hash == sha("100.00", EPOCH, "DEBIT", "VISA", "1")
    assert (got["t2"].business_key, got["t2"].content_hash) == (
        got["t1"].business_key,
        got["t1"].content_hash,
    )
    assert got["t3"].business_key == got["t1"].business_key
    assert got["t3"].content_hash != got["t1"].content_hash
    assert got["t4"].transaction_key == transaction_key
    assert got["t4"].business_key != got["t1"].business_key
    assert got["t5"].business_key != got["t1"].business_key
    assert got["t6"].transaction_key != transaction_key
    assert got["t7"].business_key == got["t1"].business_key
    assert got["t7"].content_hash != got["t1"].content_hash


def test_the_hashes_do_not_depend_on_the_time_zone_of_the_session(spark):
    # O texto de um timestamp muda com o fuso da sessão; por isso a hora entra no hash em segundos.
    original = spark.conf.get("spark.sql.session.timeZone")
    try:
        hashes = []
        for zone in ("UTC", "America/Sao_Paulo", "Asia/Tokyo"):
            spark.conf.set("spark.sql.session.timeZone", zone)
            row = prepare(spark, make_line()).collect()[0]
            hashes.append((row["business_key"], row["content_hash"]))
    finally:
        spark.conf.set("spark.sql.session.timeZone", original)

    assert len(set(hashes)) == 1
    assert hashes[0][1] == sha("100.00", EPOCH, "DEBIT", "VISA", "1")


# --- Silver: classificação -------------------------------------------------------------------


def test_classification_follows_the_delivery_order(spark):
    auth = make_line()
    capture = make_line(event_type="CAPTURED")
    other_transaction = make_line(nsu="N2")
    rows = [
        ("t1", "s1_20261201_000001.json", 1, auth),
        ("t2", "s1_20261201_000002.json", 1, make_line(event_id="EVT-OUTRO")),
        ("t3", "s1_20261202_000001.json", 1, make_line(amount="120.00")),
        ("t4", "s1_20261201_000001.json", 1, capture),
        ("t5", "s1_20261201_000001.json", 1, other_transaction),
        ("t6", "s1_20261201_000001.json", 2, other_transaction),
        ("t7", "s1_20261130_000001.json", 1, capture),
        # t8: mesmo event_id e mesmo conteúdo do t1. O modelo o chamaria de REENTREGA; aqui sai
        # como REPETICAO até a RECON-49.
        ("t8", "s1_20261201_000002.json", 2, auth),
    ]
    expected = {
        "t1": ("ORIGINAL", None, None),
        "t2": ("DUPLICATE", "REPETICAO", "t1"),
        "t3": ("DUPLICATE", "CONFLITO", "t1"),
        "t4": ("DUPLICATE", "REPETICAO", "t7"),
        "t5": ("ORIGINAL", None, None),
        "t6": ("DUPLICATE", "REPETICAO", "t5"),
        "t7": ("ORIGINAL", None, None),
        "t8": ("DUPLICATE", "REPETICAO", "t1"),
    }

    classified = silver.classify(prepare_rows(spark, rows))

    got = {
        row["source_record_id"]: (
            row["record_role"],
            row["duplicate_kind"],
            row["related_source_record_id"],
        )
        for row in classified.collect()
    }
    assert got == expected


# --- Silver: ordem de colunas ----------------------------------------------------------------


def test_silver_table_holds_each_value_in_the_column_of_its_name(spark, landing):
    # `insertInto` casa as colunas por posição: o plano precisa sair na ordem da tabela.
    put(landing.s1, FILE_1, make_line())

    ingest(spark)

    event = table(spark, SILVER_TABLE).collect()[0]
    assert event["transaction_key"] == sha("M1", "N1", "C1")
    assert (event["event_type"], event["event_seq"], event["installments"]) == ("AUTHORIZED", 1, 1)
    assert (event["amount"], event["product"], event["brand"]) == (
        Decimal("100.00"),
        "DEBIT",
        "VISA",
    )
    assert (
        event["event_time"].timestamp() == datetime(2026, 12, 2, 10, 15, 30, tzinfo=UTC).timestamp()
    )
    assert (event["record_rev"], event["record_role"], event["file_sequence"]) == (1, "ORIGINAL", 1)
    assert table(spark, SILVER_TABLE).columns == [name for name, _ in S1.silver_columns]


# --- Tarefa de ponta a ponta -----------------------------------------------------------------


def test_cold_start_creates_the_tables_and_loads_the_bronze_and_the_silver(spark, landing):
    put(landing.s1, FILE_1, make_line(), make_line(event_type="CAPTURED"))
    put(landing.s1, FILE_2, make_line(event_id="EVT-2", nsu="N2"))

    ingest(spark)

    assert count(spark, BRONZE_TABLE) == 3
    assert count(spark, SILVER_TABLE) == 3
    assert count(spark, CURRENT_VIEW) == 3
    assert {row["record_role"] for row in table(spark, SILVER_TABLE).collect()} == {"ORIGINAL"}


def test_the_task_measures_exactly_the_tables_it_declares_to_the_recorder(spark, landing):
    put(landing.s1, FILE_1, make_line())

    measures = ingest(spark)

    assert set(measures) == {target.table for target in targets_for("ingest_s1")}
    for measure in measures.values():
        assert isinstance(measure.duration_ms, int)
        assert measure.duration_ms >= 0


def test_the_first_run_measures_what_entered_each_table_and_the_stream_does_not_say_what_it_read(
    spark, landing
):
    put(landing.s1, FILE_1, make_line(), make_line(event_type="CAPTURED"))
    put(landing.s1, FILE_2, make_line(event_id="EVT-2", nsu="N2"))

    measures = ingest(spark)

    assert counts(measures[BRONZE_TABLE]) == (None, 3, None)
    assert counts(measures[SILVER_TABLE]) == (3, 3, 0)


def test_the_second_run_writes_nothing_and_finds_nothing_new_for_the_silver(spark, landing):
    put(landing.s1, FILE_1, make_line())
    ingest(spark)

    measures = ingest(spark)

    assert counts(measures[BRONZE_TABLE]) == (None, 0, None)
    assert counts(measures[SILVER_TABLE]) == (0, 0, 0)


def test_a_repetition_in_a_later_file_is_counted_as_a_duplicate_written_to_the_silver(
    spark, landing
):
    put(landing.s1, FILE_1, make_line())
    ingest(spark)
    put(landing.s1, FILE_NEXT_DAY, make_line(event_id="EVT-OUTRO"))

    measures = ingest(spark)

    assert counts(measures[BRONZE_TABLE]) == (None, 1, None)
    assert counts(measures[SILVER_TABLE]) == (1, 1, 1)


def test_second_run_with_the_same_files_writes_nothing(spark, landing):
    put(landing.s1, FILE_1, make_line())
    ingest(spark)
    before = (count(spark, BRONZE_TABLE), count(spark, SILVER_TABLE))

    ingest(spark)

    assert before == (count(spark, BRONZE_TABLE), count(spark, SILVER_TABLE))
    assert [row[2] for row in roles(spark)] == [1]


def test_second_run_prints_zero_new_rows(spark, landing, capsys):
    put(landing.s1, FILE_1, make_line())
    ingest(spark)
    capsys.readouterr()

    ingest(spark)

    output = capsys.readouterr().out
    assert "s1_events: 0 linha(s) nova(s) na Bronze" in output
    assert "s1_events: 0 linha(s) gravada(s) na Silver" in output


def test_second_run_after_losing_the_checkpoint_writes_nothing(spark, landing):
    put(landing.s1, FILE_1, make_line(), make_line(event_type="CAPTURED"))
    ingest(spark)
    shutil.rmtree(landing.checkpoint)

    ingest(spark)

    assert count(spark, BRONZE_TABLE) == 2
    assert count(spark, SILVER_TABLE) == 2
    assert {row[2] for row in roles(spark)} == {1}


def test_a_new_file_adds_only_its_own_rows(spark, landing):
    put(landing.s1, FILE_1, make_line())
    ingest(spark)

    put(landing.s1, FILE_NEXT_DAY, make_line(event_id="EVT-2", nsu="N2"))
    ingest(spark)

    assert count(spark, BRONZE_TABLE) == 2
    assert count(spark, SILVER_TABLE) == 2
    assert {row[2] for row in roles(spark)} == {1}


def test_same_content_in_a_later_file_is_a_repetition_and_stays_out_of_the_current_view(
    spark, landing
):
    put(landing.s1, FILE_1, make_line())
    ingest(spark)
    put(landing.s1, FILE_NEXT_DAY, make_line(event_id="EVT-OUTRO"))

    ingest(spark)

    assert [(r[3], r[4]) for r in roles(spark)] == [("ORIGINAL", None), ("DUPLICATE", "REPETICAO")]
    assert count(spark, CURRENT_VIEW) == 1


def test_the_same_event_id_with_the_same_content_is_still_a_repetition_until_recon_49(
    spark, landing
):
    # O modelo chama de REENTREGA o mesmo event_id em outro arquivo; a distinção é da RECON-49.
    put(landing.s1, FILE_1, make_line())
    ingest(spark)
    put(landing.s1, FILE_NEXT_DAY, make_line())

    ingest(spark)

    assert [(r[3], r[4]) for r in roles(spark)] == [("ORIGINAL", None), ("DUPLICATE", "REPETICAO")]


def test_identical_lines_of_one_file_are_an_original_and_a_repetition(spark, landing):
    put(landing.s1, FILE_1, make_line(), make_line())

    ingest(spark)

    assert count(spark, BRONZE_TABLE) == 2
    assert [(r[3], r[4]) for r in roles(spark)] == [("ORIGINAL", None), ("DUPLICATE", "REPETICAO")]


def test_other_content_for_the_same_grain_is_a_conflict_and_the_first_delivery_stays_current(
    spark, landing
):
    put(landing.s1, FILE_1, make_line())
    ingest(spark)
    put(landing.s1, FILE_NEXT_DAY, make_line(amount="120.00"))

    ingest(spark)

    assert [(r[3], r[4]) for r in roles(spark)] == [("ORIGINAL", None), ("DUPLICATE", "CONFLITO")]
    assert table(spark, CURRENT_VIEW).collect()[0]["amount"] == Decimal("100.00")


def test_a_file_that_arrives_late_but_is_earlier_in_the_delivery_order_takes_over(spark, landing):
    put(landing.s1, FILE_NEXT_DAY, make_line(amount="120.00"))
    ingest(spark)

    put(landing.s1, FILE_1, make_line())
    ingest(spark)

    assert [(r[1], r[2], r[3], r[4]) for r in roles(spark)] == [
        ("20261202", 1, "ORIGINAL", None),
        ("20261203", 1, "ORIGINAL", None),
        ("20261203", 2, "DUPLICATE", "CONFLITO"),
    ]
    assert table(spark, CURRENT_VIEW).collect()[0]["amount"] == Decimal("100.00")


def test_authorization_and_capture_of_one_transaction_are_two_records_of_one_transaction(
    spark, landing
):
    put(landing.s1, FILE_1, make_line(), make_line(event_type="CAPTURED", event_id="EVT-2"))

    ingest(spark)

    rows = table(spark, SILVER_TABLE).collect()
    assert len({row["transaction_key"] for row in rows}) == 1
    assert len({row["business_key"] for row in rows}) == 2
    assert count(spark, CURRENT_VIEW) == 2


def test_invalid_row_stops_the_silver_but_the_bronze_keeps_the_raw_text(spark, landing):
    put(landing.s1, FILE_1, make_line(event_type="PENDING"), make_line(event_id="EVT-2"))

    with pytest.raises(ValueError, match="S1 events.*fora do domínio"):
        ingest(spark)

    assert count(spark, BRONZE_TABLE) == 2
    assert count(spark, SILVER_TABLE) == 0


def test_loads_the_files_the_generator_writes(spark, landing):
    arguments = {
        "catalog": "recon_dev",
        "reference_date": "2026-12-02",
        "seed": "42",
        "transactions_per_day": "300",
        "history_start": "2026-12-01",
    }
    for volume in SOURCE_VOLUMES:
        (landing.root / "recon_dev" / "landing" / volume).mkdir(parents=True, exist_ok=True)
    generate_debit.generate(volumes_root=landing.root, **arguments)
    generated = sorted(landing.s1.glob("s1_*.json"))
    lines = [
        line for path in generated for line in path.read_text(encoding="utf-8").splitlines() if line
    ]

    ingest(spark)
    ingest(spark)

    assert len(generated) > 0
    assert len(lines) > 0
    assert count(spark, BRONZE_TABLE) == len(lines)
    assert count(spark, SILVER_TABLE) == len(lines)
    assert count(spark, CURRENT_VIEW) == len(lines)
    silver_rows = table(spark, SILVER_TABLE).collect()
    assert {row["record_role"] for row in silver_rows} == {"ORIGINAL"}
    assert len({row["event_id"] for row in silver_rows}) == len(lines)
    assert {row["event_type"] for row in silver_rows} == {"AUTHORIZED", "CAPTURED"}
