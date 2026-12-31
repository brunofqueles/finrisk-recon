"""Modelo da tabela de execuções `ops.executions` (RECON-40 e RECON-58).

Segue a decisão 1.8 e a seção 7.1 do modelo de dados: a tabela é append-only e tem uma linha por
(tarefa × tabela de destino × fase). Cada tarefa de dados grava `STARTED` ao começar e `FINISHED`
(`SUCCESS` ou `FAILED`) ao terminar. Uma tarefa que morre sem terminar deixa um `STARTED` sem par,
e isso conta como falha no SLO-04.

A F6 (RECON-40) preencheu identificação, tempo e status. A O1 (RECON-58) preenche as contagens e
os bytes e acrescenta duas colunas no fim da tabela: `attempt` (a tentativa da tarefa na execução,
porque o serverless refaz sozinho a tarefa que falha) e `duration_ms` (o tempo de cada tabela, só
no `FINISHED`). Elas vão no fim porque a gravação é por posição (`insertInto`) e a tabela que já
existe no `dev` só pode ganhar colunas no final.

Este módulo não usa Spark: a `init_landing` o usa para criar e migrar a tabela, o gravador, para
montar as linhas, e as tarefas, para devolver o que mediram.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from recon.pipeline.gold_model import ITEM_TABLE, PAYMENT_TABLE
from recon.pipeline.sources import S1_SOURCES, S2_S3_SOURCES, S4_SOURCES, Source

EXECUTIONS_TABLE = "ops.executions"

STAGES = ("GENERATION", "BRONZE", "SILVER", "GOLD")
PHASES = ("STARTED", "FINISHED")
STATUSES = ("SUCCESS", "FAILED")

# A mensagem de erro é truncada (seção 7.1): o texto completo fica na página da execução.
ERROR_MESSAGE_LIMIT = 500

# Ordem e tipos da seção 7.1. A ordem importa: a gravação é por posição.
EXECUTION_COLUMNS = (
    ("job_id", "STRING"),
    ("job_run_id", "STRING"),
    ("task_key", "STRING"),
    ("stage", "STRING"),
    ("source", "STRING"),
    ("target_table", "STRING"),
    ("reference_date", "DATE"),
    ("phase", "STRING"),
    ("status", "STRING"),
    ("event_ts", "TIMESTAMP"),
    ("rows_read", "BIGINT"),
    ("rows_written", "BIGINT"),
    ("rows_quarantined", "BIGINT"),
    ("rows_duplicate", "BIGINT"),
    ("table_size_bytes", "BIGINT"),
    ("error_message", "STRING"),
    # Acrescentadas pela O1 (RECON-58), sempre no fim.
    ("attempt", "BIGINT"),
    ("duration_ms", "BIGINT"),
)


@dataclass(frozen=True)
class TableMeasure:
    """O que a tarefa mediu de uma tabela de destino. `None` quer dizer que não mediu.

    `rows_read`, `rows_written` e `rows_duplicate` seguem a seção 7.1: o que cada etapa conta está
    lá. `rows_quarantined` não aparece porque a quarentena ainda não existe (RECON-44). O tamanho
    da tabela não vem daqui: o gravador o lê depois da tarefa.
    """

    duration_ms: int | None = None
    rows_read: int | None = None
    rows_written: int | None = None
    rows_duplicate: int | None = None


def elapsed_ms(started: float, now: Callable[[], float] = time.monotonic) -> int:
    """Milissegundos desde `started` (um valor de `time.monotonic()`)."""
    return round((now() - started) * 1000)


def missing_columns(existing: Sequence[str]) -> tuple[tuple[str, str], ...]:
    """As colunas do modelo que a tabela já criada ainda não tem, na ordem do modelo.

    A gravação é por posição, então as colunas da tabela têm de ser um começo das do modelo: só
    se acrescenta no fim. Qualquer outra diferença (coluna fora de ordem, a mais ou renomeada) é
    erro, em vez de gravar valores na coluna errada.
    """
    names = [name for name, _ in EXECUTION_COLUMNS]
    present = [column.lower() for column in existing]
    if present != names[: len(present)]:
        raise ValueError(
            f"as colunas de {EXECUTIONS_TABLE} não são o começo das do modelo (seção 7.1): "
            f"tabela {list(existing)}, modelo {names}"
        )
    return EXECUTION_COLUMNS[len(present) :]


@dataclass(frozen=True)
class ExecutionTarget:
    """Uma linha de destino da tarefa: etapa, fonte e tabela (`schema.tabela`, sem o catálogo).

    A geração não grava em tabela (`table` nula) e cobre as quatro fontes (`source` nula). A Gold
    junta as quatro fontes, então `source` também é nula nela (seção 7.1).
    """

    stage: str
    source: str | None
    table: str | None


def _ingestion(sources: tuple[Source, ...]) -> tuple[ExecutionTarget, ...]:
    # Mesma ordem das tarefas de ingestão: a Bronze de todas as entidades, depois a Silver.
    bronze = (ExecutionTarget("BRONZE", s.code.upper(), s.bronze_table) for s in sources)
    silver = (ExecutionTarget("SILVER", s.code.upper(), s.silver_table) for s in sources)
    return (*bronze, *silver)


# Só as tarefas de dados gravam. `smoke` e `init_landing` não são etapa de dados (a
# `init_landing` é quem cria a tabela), e o modelo só prevê os quatro valores de `stage`.
TASK_TARGETS: dict[str, tuple[ExecutionTarget, ...]] = {
    "generate_debit": (ExecutionTarget("GENERATION", None, None),),
    "ingest_s4": _ingestion(S4_SOURCES),
    "ingest_s1": _ingestion(S1_SOURCES),
    "ingest_s2_s3": _ingestion(S2_S3_SOURCES),
    "build_gold": (
        ExecutionTarget("GOLD", None, f"gold.{ITEM_TABLE}"),
        ExecutionTarget("GOLD", None, f"gold.{PAYMENT_TABLE}"),
    ),
}


def targets_for(task_name: str) -> tuple[ExecutionTarget, ...]:
    """Destinos da tarefa; vazio se ela não grava em `ops.executions`."""
    return TASK_TARGETS.get(task_name, ())
