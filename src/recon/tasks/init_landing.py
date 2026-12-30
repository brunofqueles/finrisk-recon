"""DDL idempotente do `landing`, do `ops` e do `ground_truth` (RECON-35, RECON-38 e RECON-40).

Cria o schema `landing` com um Volume por fonte, o schema `ops` com o Volume `checkpoints`
(checkpoints dos streamings da Bronze, ADR-0005) e a tabela `executions` (modelo de dados, seção
7.1), e o schema `ground_truth` com a tabela `injected_failures` vazia (seção 7.2). Roda quantas
vezes for preciso: tudo usa `IF NOT EXISTS`, então uma segunda execução não muda nada. Isso
também significa que uma mudança de colunas de `injected_failures` não é aplicada por aqui.

A `executions` é a exceção (RECON-58): se a tabela já existe sem as colunas que o modelo ganhou
no fim (`attempt` e `duration_ms`), `migration_statement` as acrescenta com `ALTER TABLE`. As
linhas antigas ficam com essas colunas nulas.
"""

from recon.pipeline.executions_model import EXECUTION_COLUMNS, EXECUTIONS_TABLE, missing_columns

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


def migration_statement(catalog: str, existing_columns) -> str | None:
    """O `ALTER TABLE` que traz a `ops.executions` já criada para as colunas do modelo.

    `existing_columns` são as colunas da tabela como ela está. Devolve `None` se nada falta e
    falha se as colunas dela não forem o começo das do modelo (ver `missing_columns`).
    """
    missing = missing_columns(existing_columns)
    if not missing:
        return None
    added = ", ".join(f"{name} {sql_type}" for name, sql_type in missing)
    return f"ALTER TABLE {catalog}.{EXECUTIONS_TABLE} ADD COLUMNS ({added})"


def run(spark, context) -> None:
    for statement in build_statements(context.catalog):
        print(statement)
        spark.sql(statement)

    existing = spark.table(f"{context.catalog}.{EXECUTIONS_TABLE}").columns
    migration = migration_statement(context.catalog, existing)
    if migration is not None:
        print(migration)
        spark.sql(migration)
