"""Testes do `recon.runner`: validação dos nomes e despacho para `recon.tasks.<tarefa>`."""

import pytest

from recon.runner import run_task


class FakeSpark:
    version = "0.0-teste"


@pytest.mark.parametrize("task_name", ["", "Smoke", "smoke; drop", "../smoke", "1smoke", "a.b"])
def test_rejects_invalid_task_name(task_name):
    with pytest.raises(ValueError, match="nome de tarefa inválido"):
        run_task(FakeSpark(), task_name=task_name, catalog="recon_dev")


@pytest.mark.parametrize("catalog", ["", "Recon_Dev", "recon-dev", "recon_dev; drop", "1recon"])
def test_rejects_invalid_catalog(catalog):
    with pytest.raises(ValueError, match="nome de catálogo inválido"):
        run_task(FakeSpark(), task_name="smoke", catalog=catalog)


def test_rejects_unknown_task():
    with pytest.raises(ValueError, match="tarefa inexistente"):
        run_task(FakeSpark(), task_name="nao_existe", catalog="recon_dev")


def test_runs_task_with_context(capsys):
    run_task(FakeSpark(), task_name="smoke", catalog="recon_dev", reference_date="2026-12-01")

    output = capsys.readouterr().out
    assert "catalog: 'recon_dev'" in output
    assert "reference_date: '2026-12-01'" in output
    assert "spark: 0.0-teste" in output
