"""Testes da tarefa `generate_debit`: arquivos gravados, nomes, conteúdo do S4 e idempotência."""

import time
from datetime import date
from types import SimpleNamespace

import pytest

from recon import runner
from recon.generator import files
from recon.generator.business_calendar import CALENDAR_END, CALENDAR_START
from recon.runner import run_task
from recon.tasks import generate_debit
from recon.tasks.init_landing import SOURCE_VOLUMES

ARGS = {
    "catalog": "recon_dev",
    "reference_date": "2026-12-01",
    "seed": "42",
    "transactions_per_day": "300",
    "history_start": "2026-12-01",
}


def volume_dir(root, volume):
    return root / "recon_dev" / "landing" / volume


def s4_dir(root):
    return volume_dir(root, "s4_cadastros")


@pytest.fixture
def volumes_root(tmp_path):
    """Raiz de Volumes de mentira, com os 4 Volumes já criados (como a `init_landing`)."""
    for volume in SOURCE_VOLUMES:
        volume_dir(tmp_path, volume).mkdir(parents=True)
    return tmp_path


def test_writes_the_three_s4_files_with_the_naming_convention(volumes_root):
    paths = generate_debit.generate(volumes_root=volumes_root, **ARGS)

    s4_names = sorted(p.name for p in paths if p.parent == s4_dir(volumes_root))
    assert s4_names == [
        "s4_calendar_20261201_000001.csv",
        "s4_contracts_20261201_000001.csv",
        "s4_merchants_20261201_000001.csv",
    ]


def test_writes_24_s1_files_for_the_reference_date(volumes_root):
    generate_debit.generate(volumes_root=volumes_root, **ARGS)

    names = sorted(p.name for p in volume_dir(volumes_root, "s1_gateway").iterdir())
    assert names == [f"s1_20261201_{sequence:06d}.json" for sequence in range(1, 25)]


def test_business_day_writes_s2_and_s3(volumes_root):
    generate_debit.generate(volumes_root=volumes_root, **{**ARGS, "reference_date": "2026-12-02"})

    assert [p.name for p in volume_dir(volumes_root, "s2_liquidacao").iterdir()] == [
        "s2_20261202_000001.csv"
    ]
    assert [p.name for p in volume_dir(volumes_root, "s3_extrato").iterdir()] == [
        "s3_20261202_000001.csv"
    ]


def test_weekend_writes_s1_but_no_s2_or_s3(volumes_root):
    generate_debit.generate(volumes_root=volumes_root, **{**ARGS, "reference_date": "2026-12-05"})

    assert len(list(volume_dir(volumes_root, "s1_gateway").iterdir())) == 24
    assert not list(volume_dir(volumes_root, "s2_liquidacao").iterdir())
    assert not list(volume_dir(volumes_root, "s3_extrato").iterdir())


def test_first_day_of_history_has_s2_and_s3_without_items(volumes_root):
    """Não há captura antes de `history_start`: os arquivos saem só com cabeçalho e rodapé."""
    generate_debit.generate(volumes_root=volumes_root, **ARGS)

    s2 = (volume_dir(volumes_root, "s2_liquidacao") / "s2_20261201_000001.csv").read_text("utf-8")
    s3 = (volume_dir(volumes_root, "s3_extrato") / "s3_20261201_000001.csv").read_text("utf-8")
    assert s2 == "H;2026-12-01;1\nT;0;0.00\n"
    assert s3 == "H;2026-12-01;1\nT;0;0.00\n"


def test_s4_content_has_header_and_one_line_per_row(volumes_root):
    generate_debit.generate(volumes_root=volumes_root, **ARGS)

    merchants = (s4_dir(volumes_root) / "s4_merchants_20261201_000001.csv").read_text("utf-8")
    contracts = (s4_dir(volumes_root) / "s4_contracts_20261201_000001.csv").read_text("utf-8")
    calendar = (s4_dir(volumes_root) / "s4_calendar_20261201_000001.csv").read_text("utf-8")

    assert merchants.splitlines()[0] == "merchant_id;merchant_name;status;effective_from"
    assert len(merchants.splitlines()) == 1 + 200
    assert len(contracts.splitlines()) == 1 + 200 * 3
    assert len(calendar.splitlines()) == 1 + (CALENDAR_END - CALENDAR_START).days + 1
    assert contracts.splitlines()[1].startswith("M000001;DEBIT;VISA;1;1;0.")
    assert "2026-12-25;false;Natal" in calendar
    assert "2026-02-16;false;Carnaval (segunda-feira)" in calendar
    assert "2026-07-09;false;Revolução Constitucionalista (estadual)" in calendar
    assert "2026-02-18;true;" in calendar
    assert sum(not line.endswith(";") for line in calendar.splitlines()[1:]) == 30
    assert all(
        text.endswith("\n") and "\r" not in text for text in (merchants, contracts, calendar)
    )


def test_running_again_rewrites_the_same_bytes(volumes_root):
    first = generate_debit.generate(volumes_root=volumes_root, **ARGS)
    before = {p.name: p.read_bytes() for p in first}

    second = generate_debit.generate(volumes_root=volumes_root, **ARGS)

    assert {p.name: p.read_bytes() for p in second} == before


def test_a_different_seed_changes_the_merchants_file(volumes_root):
    generate_debit.generate(volumes_root=volumes_root, **ARGS)
    before = (s4_dir(volumes_root) / "s4_merchants_20261201_000001.csv").read_bytes()

    generate_debit.generate(volumes_root=volumes_root, **{**ARGS, "seed": "43"})

    assert (s4_dir(volumes_root) / "s4_merchants_20261201_000001.csv").read_bytes() != before


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("reference_date", "", "reference_date inválido"),
        ("reference_date", "01/12/2026", "reference_date inválido"),
        ("history_start", "", "history_start inválido"),
        ("seed", "", "seed inválido"),
        ("seed", "0", "seed deve ser positivo"),
        ("transactions_per_day", "dez mil", "transactions_per_day inválido"),
        ("transactions_per_day", "-5", "transactions_per_day deve ser positivo"),
        ("reference_date", "2026-11-30", "anterior a history_start"),
    ],
)
def test_rejects_invalid_parameters(volumes_root, field, value, message):
    with pytest.raises(ValueError, match=message):
        generate_debit.generate(volumes_root=volumes_root, **{**ARGS, field: value})
    assert not any(volumes_root.rglob("*.csv"))


def test_fails_clearly_when_the_volume_does_not_exist(tmp_path):
    with pytest.raises(FileNotFoundError):
        generate_debit.generate(volumes_root=tmp_path, **ARGS)


def test_csv_line_rejects_separator_inside_a_value():
    with pytest.raises(ValueError, match="separador"):
        files.csv_line(["ok", "a;b"])


def test_format_value_for_each_type():
    assert files.format_value(None) == ""
    assert files.format_value(True) == "true"
    assert files.format_value(date(2026, 12, 1)) == "2026-12-01"
    assert files.csv_line([1, None, "x"]) == "1;;x"


def test_task_is_reachable_through_the_runner(monkeypatch):
    class Spark:
        version = "0.0-teste"

    class SilentRecorder:
        """A tarefa grava na `ops.executions`; aqui só importa que o runner chega nela."""

        def __init__(self, *arguments):
            pass

        def started(self):
            pass

        def finished(self, measures=None, *, error=None):
            pass

    monkeypatch.setattr(runner, "ExecutionRecorder", SilentRecorder)

    with pytest.raises(ValueError, match="reference_date inválido"):
        run_task(Spark(), task_name="generate_debit", catalog="recon_dev")


def test_run_measures_only_the_time_of_the_whole_step_because_there_is_no_table(monkeypatch):
    def slow_generate(**arguments):
        time.sleep(0.05)
        return ["/Volumes/recon_dev/landing/s4_cadastros/arquivo.csv"]

    monkeypatch.setattr(generate_debit, "generate", slow_generate)
    context = SimpleNamespace(
        catalog="recon_dev",
        reference_date="2026-12-01",
        seed="42",
        transactions_per_day="300",
        history_start="2026-12-01",
    )

    measures = generate_debit.run(None, context)

    assert set(measures) == {None}
    measure = measures[None]
    assert 50 <= measure.duration_ms < 5000
    assert (measure.rows_read, measure.rows_written, measure.rows_duplicate) == (None, None, None)
