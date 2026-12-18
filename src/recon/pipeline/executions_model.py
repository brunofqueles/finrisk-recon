"""Modelo da tabela de execuções `ops.executions` (RECON-40).

Segue a decisão 1.8 e a seção 7.1 do modelo de dados: a tabela é append-only e tem uma linha por
(tarefa × tabela de destino × fase). Cada tarefa de dados grava `STARTED` ao começar e `FINISHED`
(`SUCCESS` ou `FAILED`) ao terminar. Uma tarefa que morre sem terminar deixa um `STARTED` sem par,
e isso conta como falha no SLO-04.

A F6 preenche identificação, tempo e status. As colunas de contagem e de bytes existem e ficam
nulas até a O1 (RECON-58), que as preenche sem mudar o esquema (critério de aceite 12 do Charter).

Este módulo só tem constantes, sem Spark: a `init_landing` o usa para criar a tabela e o runner,
para saber em que tabelas cada tarefa grava.
"""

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
)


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
