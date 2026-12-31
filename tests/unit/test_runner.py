"""Testes do `recon.runner`: validação dos nomes, despacho para `recon.tasks.<tarefa>` e registro
das tarefas de dados na `ops.executions` (RECON-40), aqui com um registrador de mentira."""

from datetime import date
from types import SimpleNamespace

import pytest

from recon import runner
from recon.pipeline.executions_model import targets_for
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


class FakeRecorder:
    """Troca o `ExecutionRecorder`: guarda o que o runner pediu, na ordem em que aconteceu."""

    events = []
    fail_on = None

    def __init__(self, spark, catalog, task_key, reference_date, job_id, job_run_id, targets):
        self.arguments = (catalog, task_key, reference_date, job_id, job_run_id, targets)
        FakeRecorder.events.append(("created", self.arguments))

    def started(self):
        FakeRecorder.events.append(("started",))
        if FakeRecorder.fail_on == "started":
            raise RuntimeError("telemetria fora do ar")

    def finished(self, measures=None, *, error=None):
        FakeRecorder.events.append(("finished", measures, error))
        if FakeRecorder.fail_on == "finished":
            raise RuntimeError("telemetria fora do ar")


@pytest.fixture
def telemetry(monkeypatch):
    """Registrador de mentira e um módulo de tarefa de mentira que só anota que rodou."""
    FakeRecorder.events = []
    FakeRecorder.fail_on = None
    monkeypatch.setattr(runner, "ExecutionRecorder", FakeRecorder)
    outcome = SimpleNamespace(error=None, measures={"gold.item_reconciliation": "medida"})

    def run(spark, context):
        FakeRecorder.events.append(("ran",))
        if outcome.error is not None:
            raise outcome.error
        return outcome.measures

    monkeypatch.setattr(runner.importlib, "import_module", lambda name: SimpleNamespace(run=run))
    return outcome


def steps():
    return [event[0] for event in FakeRecorder.events]


def test_a_data_task_records_started_before_and_finished_after_the_run(telemetry):
    run_task(
        FakeSpark(),
        task_name="build_gold",
        catalog="recon_dev",
        reference_date="2026-12-08",
        job_id="11",
        job_run_id="22",
    )

    assert steps() == ["created", "started", "ran", "finished"]
    assert FakeRecorder.events[0][1] == (
        "recon_dev",
        "build_gold",
        date(2026, 12, 8),
        "11",
        "22",
        targets_for("build_gold"),
    )
    assert FakeRecorder.events[-1] == ("finished", telemetry.measures, None)


def test_what_the_task_measured_is_what_finished_records(telemetry):
    telemetry.measures = {"silver.s1_gateway_events": "medida do silver", None: "medida"}

    run_task(FakeSpark(), task_name="ingest_s1", catalog="recon_dev", job_run_id="22")

    assert FakeRecorder.events[-1] == ("finished", telemetry.measures, None)


@pytest.mark.parametrize("task_name", ["smoke", "init_landing"])
def test_the_tasks_that_are_not_data_stages_do_not_record(telemetry, task_name):
    run_task(FakeSpark(), task_name=task_name, catalog="recon_dev")

    assert steps() == ["ran"]


def test_missing_job_ids_and_date_are_passed_as_none(telemetry):
    run_task(FakeSpark(), task_name="ingest_s1", catalog="recon_dev", job_id=" ", job_run_id="")

    assert FakeRecorder.events[0][1][2:5] == (None, None, None)


def test_a_failed_task_records_finished_with_the_error_and_raises_it(telemetry):
    telemetry.error = ValueError("S2_AUSENTE_APOS_PRAZO")

    with pytest.raises(ValueError, match="S2_AUSENTE_APOS_PRAZO") as raised:
        run_task(
            FakeSpark(), task_name="build_gold", catalog="recon_dev", reference_date="2026-12-10"
        )

    assert steps() == ["created", "started", "ran", "finished"]
    assert FakeRecorder.events[-1] == ("finished", None, raised.value)


def test_if_started_cannot_be_recorded_the_task_does_not_run(telemetry):
    FakeRecorder.fail_on = "started"

    with pytest.raises(RuntimeError, match="telemetria fora do ar"):
        run_task(FakeSpark(), task_name="build_gold", catalog="recon_dev")

    assert steps() == ["created", "started"]


def test_if_finished_cannot_be_recorded_after_success_the_task_fails(telemetry):
    FakeRecorder.fail_on = "finished"

    with pytest.raises(RuntimeError, match="telemetria fora do ar"):
        run_task(FakeSpark(), task_name="build_gold", catalog="recon_dev")

    assert steps() == ["created", "started", "ran", "finished"]


def test_a_failure_to_record_failed_does_not_hide_the_error_of_the_task(telemetry, capsys):
    telemetry.error = ValueError("erro da tarefa")
    FakeRecorder.fail_on = "finished"

    with pytest.raises(ValueError, match="erro da tarefa"):
        run_task(FakeSpark(), task_name="build_gold", catalog="recon_dev")

    assert "não gravou o FINISHED com FAILED" in capsys.readouterr().out


def test_an_invalid_reference_date_stops_before_recording_anything(telemetry):
    with pytest.raises(ValueError, match="reference_date inválido"):
        run_task(FakeSpark(), task_name="build_gold", catalog="recon_dev", reference_date="hoje")

    assert steps() == []
