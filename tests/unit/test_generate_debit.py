"""Testes da tarefa `generate_debit`, na parte do S4: arquivos, conteúdo e idempotência."""

from datetime import date

import pytest

from recon.generator import files
from recon.generator.business_calendar import CALENDAR_END, CALENDAR_START
from recon.runner import run_task
from recon.tasks import generate_debit

ARGS = {
    "catalog": "recon_dev",
    "reference_date": "2026-12-01",
    "seed": "42",
    "transactions_per_day": "10000",
    "history_start": "2026-12-01",
}


def s4_dir(root):
    return root / "recon_dev" / "landing" / "s4_cadastros"


@pytest.fixture
def volumes_root(tmp_path):
    """Raiz de Volumes de mentira, com o Volume `s4_cadastros` já criado (como a `init_landing`)."""
    s4_dir(tmp_path).mkdir(parents=True)
    return tmp_path


def test_writes_the_three_s4_files_with_the_naming_convention(volumes_root):
    paths = generate_debit.generate(volumes_root=volumes_root, **ARGS)

    assert sorted(p.name for p in paths) == [
        "s4_calendar_20261201_000001.csv",
        "s4_contracts_20261201_000001.csv",
        "s4_merchants_20261201_000001.csv",
    ]
    assert all(p.parent == s4_dir(volumes_root) for p in paths)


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


def test_task_is_reachable_through_the_runner():
    class Spark:
        version = "0.0-teste"

    with pytest.raises(ValueError, match="reference_date inválido"):
        run_task(Spark(), task_name="generate_debit", catalog="recon_dev")
