"""Ponto único de entrada das tarefas do job (ADR-0008).

O notebook `notebooks/run_task.py` só repassa os parâmetros para `run_task`, que valida o
nome da tarefa e do catálogo, importa `recon.tasks.<tarefa>` e chama `run(spark, contexto)`.
Cada tarefa nova é um módulo em `recon/tasks/` com a função `run`, sem notebook novo.
"""

import importlib
import re
from dataclasses import dataclass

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


def run_task(
    spark,
    task_name: str,
    catalog: str,
    reference_date: str = "",
    seed: str = "",
    transactions_per_day: str = "",
    history_start: str = "",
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
    module.run(spark, context)
