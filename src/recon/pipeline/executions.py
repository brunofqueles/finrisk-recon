"""Grava a tabela de execuções `ops.executions` (RECON-40 e RECON-58).

`ExecutionRecorder` serve a uma tarefa: `started()` grava uma linha `STARTED` por tabela de
destino e `finished()` grava uma linha `FINISHED` por tabela, com `SUCCESS` ou `FAILED`.

O que a O1 (RECON-58) acrescentou, por tabela de destino:
- `attempt`: a tentativa da tarefa nesta execução do job. O serverless refaz sozinho a tarefa que
  falha, com o mesmo `job_run_id`. O gravador conta no `started()`: 1 mais a maior tentativa já
  gravada para a mesma execução e a mesma tarefa. Sem `job_run_id` (execução manual) fica nula.
- `duration_ms`, `rows_read`, `rows_written` e `rows_duplicate`: o que a própria tarefa mediu e
  devolveu de `run` (`TableMeasure`). Na falha, `duration_ms` é o tempo desde o começo da tarefa e
  as contagens ficam nulas.
- `table_size_bytes`: o tamanho da tabela depois da tarefa, pelo `DESCRIBE DETAIL`, só no
  `SUCCESS`. Se não der para medir, grava nulo e avisa: a medida não é o resultado da tarefa.

`rows_quarantined` fica nula até a quarentena existir (RECON-44).

A tabela é criada pela `init_landing`. Gravar é um acréscimo simples, então as tarefas em paralelo
do job não disputam linhas. A única leitura é a da tentativa, filtrada pela execução e pela
tarefa, que só as linhas da própria tarefa alteram.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from pyspark.sql import functions as F
from pyspark.sql import types as T

from recon.pipeline.executions_model import (
    ERROR_MESSAGE_LIMIT,
    EXECUTION_COLUMNS,
    EXECUTIONS_TABLE,
    ExecutionTarget,
    TableMeasure,
    elapsed_ms,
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
    monotonic: Callable[[], float] = field(default=time.monotonic)
    # Lê o tamanho em bytes de uma tabela (`schema.tabela`, sem o catálogo). Sem ele, usa o
    # `DESCRIBE DETAIL`, que só existe para tabelas Delta.
    size_reader: Callable[[str], int | None] | None = None
    attempt: int | None = field(default=None, init=False)
    _started_at: float | None = field(default=None, init=False, repr=False)

    def rows(
        self,
        phase: str,
        status: str | None,
        error: str | None,
        measured: dict[str | None, dict] | None = None,
    ) -> list[tuple]:
        """Uma linha por tabela de destino, na ordem de `EXECUTION_COLUMNS`.

        `measured` traz, por tabela de destino, os valores das colunas de medida.
        """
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
                "attempt": self.attempt,
            }
            values.update((measured or {}).get(target.table, {}))
            rows.append(tuple(values.get(name) for name, _ in EXECUTION_COLUMNS))
        return rows

    def _append(self, rows: list[tuple]) -> None:
        frame = self.spark.createDataFrame(rows, SCHEMA)
        frame.write.mode("append").insertInto(f"{self.catalog}.{EXECUTIONS_TABLE}")

    def _next_attempt(self) -> int | None:
        """1 mais a maior tentativa já gravada para esta execução e esta tarefa."""
        if self.job_run_id is None:
            return None
        previous = (
            self.spark.table(f"{self.catalog}.{EXECUTIONS_TABLE}")
            .filter((F.col("job_run_id") == self.job_run_id) & (F.col("task_key") == self.task_key))
            .agg(F.max("attempt"))
            .first()[0]
        )
        return (previous or 0) + 1

    def _elapsed_ms(self) -> int | None:
        if self._started_at is None:
            return None
        return elapsed_ms(self._started_at, self.monotonic)

    def _read_size(self, table: str) -> int | None:
        if self.size_reader is not None:
            return self.size_reader(table)
        detail = self.spark.sql(f"DESCRIBE DETAIL {self.catalog}.{table}").first()
        return None if detail is None else int(detail["sizeInBytes"])

    def _table_size(self, table: str | None) -> int | None:
        """O tamanho da tabela; nulo (com aviso) se não der para medir, sem derrubar a tarefa."""
        if table is None:
            return None
        try:
            return self._read_size(table)
        except Exception as error:
            print(f"ops.executions: não mediu o tamanho de {table} ({type(error).__name__})")
            return None

    def _success_values(self, measures: dict[str | None, TableMeasure]) -> dict[str | None, dict]:
        declared = {target.table for target in self.targets}
        for table in measures.keys() - declared:
            print(f"ops.executions: a tarefa {self.task_key} mediu {table}, que não declarou")
        elapsed = self._elapsed_ms()
        values = {}
        for target in self.targets:
            measure = measures.get(target.table)
            if measure is None:
                print(f"ops.executions: a tarefa {self.task_key} não mediu {target.table}")
                measure = TableMeasure(duration_ms=elapsed)
            values[target.table] = {
                "duration_ms": measure.duration_ms,
                "rows_read": measure.rows_read,
                "rows_written": measure.rows_written,
                "rows_duplicate": measure.rows_duplicate,
                "table_size_bytes": self._table_size(target.table),
            }
        return values

    def started(self) -> None:
        self.attempt = self._next_attempt()
        self._started_at = self.monotonic()
        self._append(self.rows("STARTED", None, None))

    def finished(
        self,
        measures: dict[str | None, TableMeasure] | None = None,
        *,
        error: BaseException | None = None,
    ) -> None:
        if error is not None:
            elapsed = self._elapsed_ms()
            failed = {target.table: {"duration_ms": elapsed} for target in self.targets}
            self._append(self.rows("FINISHED", "FAILED", error_text(error), failed))
        else:
            values = self._success_values(measures or {})
            self._append(self.rows("FINISHED", "SUCCESS", None, values))
