"""Grava a tabela de execuções `ops.executions` (RECON-40).

`ExecutionRecorder` serve a uma tarefa: `started()` grava uma linha `STARTED` por tabela de
destino e `finished()` grava uma linha `FINISHED` por tabela, com `SUCCESS` ou `FAILED`. Todas as
linhas de uma chamada levam o mesmo instante, então o tempo por tabela é o da tarefa; o tempo
exato por tabela e as contagens ficam para a O1 (RECON-58).

A tabela é criada pela `init_landing`. Gravar é um acréscimo simples (nunca lê nem altera linha),
então as tarefas em paralelo do job não disputam linhas.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from pyspark.sql import types as T

from recon.pipeline.executions_model import (
    ERROR_MESSAGE_LIMIT,
    EXECUTION_COLUMNS,
    EXECUTIONS_TABLE,
    ExecutionTarget,
)

_SPARK_TYPES = {
    "STRING": T.StringType(),
    "DATE": T.DateType(),
    "TIMESTAMP": T.TimestampType(),
    "BIGINT": T.LongType(),
}

SCHEMA = T.StructType(
    [T.StructField(name, _SPARK_TYPES[sql_type], True) for name, sql_type in EXECUTION_COLUMNS]
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def error_text(error: BaseException) -> str:
    """Tipo e mensagem do erro, truncados no limite da coluna `error_message`."""
    return f"{type(error).__name__}: {error}"[:ERROR_MESSAGE_LIMIT]


@dataclass
class ExecutionRecorder:
    spark: object
    catalog: str
    task_key: str
    reference_date: date | None
    job_id: str | None
    job_run_id: str | None
    targets: tuple[ExecutionTarget, ...]
    clock: Callable[[], datetime] = field(default=_utc_now)

    def rows(self, phase: str, status: str | None, error: str | None) -> list[tuple]:
        """Uma linha por tabela de destino, na ordem de `EXECUTION_COLUMNS`."""
        when = self.clock()
        rows = []
        for target in self.targets:
            values = {
                "job_id": self.job_id,
                "job_run_id": self.job_run_id,
                "task_key": self.task_key,
                "stage": target.stage,
                "source": target.source,
                "target_table": target.table,
                "reference_date": self.reference_date,
                "phase": phase,
                "status": status,
                "event_ts": when,
                "error_message": error,
            }
            rows.append(tuple(values.get(name) for name, _ in EXECUTION_COLUMNS))
        return rows

    def _append(self, rows: list[tuple]) -> None:
        frame = self.spark.createDataFrame(rows, SCHEMA)
        frame.write.mode("append").insertInto(f"{self.catalog}.{EXECUTIONS_TABLE}")

    def started(self) -> None:
        self._append(self.rows("STARTED", None, None))

    def finished(self, error: BaseException | None = None) -> None:
        if error is None:
            self._append(self.rows("FINISHED", "SUCCESS", None))
        else:
            self._append(self.rows("FINISHED", "FAILED", error_text(error)))
