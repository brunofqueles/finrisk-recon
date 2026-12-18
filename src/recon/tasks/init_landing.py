"""DDL idempotente do `landing`, do `ops` e do `ground_truth` (RECON-35, RECON-38 e RECON-40).

Cria o schema `landing` com um Volume por fonte, o schema `ops` com o Volume `checkpoints`
(checkpoints dos streamings da Bronze, ADR-0005) e a tabela `executions` (modelo de dados, seção
7.1), e o schema `ground_truth` com a tabela `injected_failures` vazia (seção 7.2). Roda quantas
vezes for preciso: tudo usa `IF NOT EXISTS`, então uma segunda execução não muda nada. Isso
também significa que uma mudança de colunas de `injected_failures` ou de `executions` não é
aplicada por aqui.
"""

from recon.pipeline.executions_model import EXECUTION_COLUMNS, EXECUTIONS_TABLE

SOURCE_VOLUMES = ("s1_gateway", "s2_liquidacao", "s3_extrato", "s4_cadastros")

_INJECTED_FAILURES_COLUMNS = (
    ("failure_id", "STRING"),
    ("scenario_id", "STRING"),
    ("failure_type", "STRING"),
    ("target_source", "STRING"),
    ("transaction_key", "STRING"),
    ("installment_number", "INT"),
    ("payment_id", "STRING"),
    ("bank_entry_id", "STRING"),
    ("source_file", "STRING"),
    ("reference_date", "DATE"),
    ("expected_status", "STRING"),
    ("expected_break_point", "STRING"),
    ("expected_difference_amount", "DECIMAL(18,2)"),
    ("real_world_reference", "STRING"),
    ("generator_run_id", "STRING"),
    ("seed", "BIGINT"),
    ("injected_at", "TIMESTAMP"),
)


def build_statements(catalog: str) -> list[str]:
    """Devolve o DDL na ordem de execução: cada schema antes do que vive nele."""
    columns = ", ".join(f"{name} {sql_type}" for name, sql_type in _INJECTED_FAILURES_COLUMNS)
    executions_columns = ", ".join(f"{name} {sql_type}" for name, sql_type in EXECUTION_COLUMNS)
    return [
        f"CREATE SCHEMA IF NOT EXISTS {catalog}.landing",
        *(f"CREATE VOLUME IF NOT EXISTS {catalog}.landing.{volume}" for volume in SOURCE_VOLUMES),
        f"CREATE SCHEMA IF NOT EXISTS {catalog}.ops",
        f"CREATE VOLUME IF NOT EXISTS {catalog}.ops.checkpoints",
        f"CREATE TABLE IF NOT EXISTS {catalog}.{EXECUTIONS_TABLE} ({executions_columns})",
        f"CREATE SCHEMA IF NOT EXISTS {catalog}.ground_truth",
        f"CREATE TABLE IF NOT EXISTS {catalog}.ground_truth.injected_failures ({columns})",
    ]


def run(spark, context) -> None:
    for statement in build_statements(context.catalog):
        print(statement)
        spark.sql(statement)
