"""Ponto único de entrada das tarefas do job (ADR-0008).

O notebook `notebooks/run_task.py` só repassa os parâmetros para `run_task`, que valida o
nome da tarefa e do catálogo, importa `recon.tasks.<tarefa>` e chama `run(spark, contexto)`.
Cada tarefa nova é um módulo em `recon/tasks/` com a função `run`, sem notebook novo.

As tarefas de dados também gravam na `ops.executions` (RECON-40): `STARTED` antes de `run` e
`FINISHED` depois, com `SUCCESS` ou `FAILED` (modelo de dados, decisão 1.8). Quais tarefas e em
que tabelas está em `recon.pipeline.executions_model`. Desde a O1 (RECON-58), o `run` de uma
tarefa de dados devolve o que mediu de cada tabela (`TableMeasure`), e o `FINISHED` leva isso.
"""

import importlib
import re
from dataclasses import dataclass
from datetime import date

from recon.pipeline.executions import ExecutionRecorder
from recon.pipeline.executions_model import targets_for

# Nomes de tarefa e de catálogo entram em `importlib` e em SQL: aceitar só o formato esperado.
_IDENTIFIER = re.compile(r"[a-z][a-z0-9_]*")


@dataclass(frozen=True)
class TaskContext:
    """Parâmetros que todas as tarefas recebem.

    Todos chegam como texto: `reference_date` do parâmetro do job, e `seed`,
    `transactions_per_day` e `history_start` das variáveis do bundle por target (ADR-0008).
    Cada tarefa interpreta os que usa e rejeita o valor vazio.
    """

    catalog: str
    reference_date: str = ""
    seed: str = ""
    transactions_per_day: str = ""
    history_start: str = ""


def _optional(text: str) -> str | None:
    return (text or "").strip() or None


def _optional_date(text: str) -> date | None:
    """A data de referência da execução; nula se não veio (as tarefas de ingestão não a usam)."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"reference_date inválido (esperado AAAA-MM-DD): {text!r}") from exc


def _record_failure(recorder, error: Exception) -> None:
    """Grava o `FINISHED` com `FAILED` sem esconder o erro da tarefa, que é o que importa."""
    try:
        recorder.finished(error=error)
    except Exception as telemetry_error:
        print(f"ops.executions: não gravou o FINISHED com FAILED ({telemetry_error!r})")


def run_task(
    spark,
    task_name: str,
    catalog: str,
    reference_date: str = "",
    seed: str = "",
    transactions_per_day: str = "",
    history_start: str = "",
    job_id: str = "",
    job_run_id: str = "",
) -> None:
    if not _IDENTIFIER.fullmatch(task_name or ""):
        raise ValueError(f"nome de tarefa inválido: {task_name!r}")
    if not _IDENTIFIER.fullmatch(catalog or ""):
        raise ValueError(f"nome de catálogo inválido: {catalog!r}")

    module_name = f"recon.tasks.{task_name}"
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name == module_name:
            raise ValueError(f"tarefa inexistente: {task_name!r}") from exc
        raise

    context = TaskContext(
        catalog=catalog,
        reference_date=reference_date,
        seed=seed,
        transactions_per_day=transactions_per_day,
        history_start=history_start,
    )

    recorder = None
    targets = targets_for(task_name)
    if targets:
        recorder = ExecutionRecorder(
            spark,
            catalog,
            task_name,
            _optional_date(reference_date),
            _optional(job_id),
            _optional(job_run_id),
            targets,
        )
        # Se este STARTED falhar, a tarefa não roda: sem telemetria o job não deve seguir.
        recorder.started()

    try:
        measures = module.run(spark, context)
    except Exception as error:
        if recorder is not None:
            _record_failure(recorder, error)
        raise
    if recorder is not None:
        recorder.finished(measures)
