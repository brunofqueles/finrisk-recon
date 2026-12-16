"""DDL idempotente da Bronze e da Silver do S4, do S2, do S3 e do S1 e da Gold (RECON-36 a 39).

Tudo usa `IF NOT EXISTS` ou `CREATE OR REPLACE VIEW`, então rodar de novo não muda nada. Como
em `init_landing`, uma mudança de colunas de uma tabela já criada não é aplicada por aqui.

As views seguem o modelo de dados: `_current` devolve a versão atual de cada grão (seção 5.1) e
`s4_contracts_effective` acrescenta o fim da vigência, derivado da linha seguinte (decisão
1.9). O texto das consultas (com `QUALIFY`) é o do notebook da Silver, onde foi validado no
Databricks. O modelo de dados não diz se `effective_to` é inclusivo ou exclusivo: aqui ele é o
`effective_from` da vigência seguinte, ou seja, o fim exclusivo.
"""

from recon.pipeline.gold_model import ITEM_COLUMNS, ITEM_TABLE, PAYMENT_COLUMNS, PAYMENT_TABLE
from recon.pipeline.sources import (
    BRONZE_COLUMNS,
    CONTRACTS,
    S1_SOURCES,
    S2_S3_SOURCES,
    S4_SOURCES,
    Source,
)


def _one_line(sql: str) -> str:
    return " ".join(sql.split())


def _create_table(full_name: str, columns) -> str:
    body = ", ".join(f"{name} {sql_type}" for name, sql_type in columns)
    return f"CREATE TABLE IF NOT EXISTS {full_name} ({body})"


def current_view_name(source: Source) -> str:
    return f"{source.silver_table}_current"


def current_query(table: str) -> str:
    """Última revisão de cada registro; só ORIGINAL e CORRECTION; maior versão de cada grão."""
    return _one_line(
        f"""
        WITH latest AS (
            SELECT * FROM {table}
            QUALIFY ROW_NUMBER() OVER (PARTITION BY source_record_id ORDER BY record_rev DESC) = 1
        )
        SELECT * FROM latest
        WHERE record_role IN ('ORIGINAL', 'CORRECTION')
        QUALIFY ROW_NUMBER() OVER (PARTITION BY business_key ORDER BY key_version_no DESC) = 1
        """
    )


def effective_query(source: str) -> str:
    """Acrescenta `effective_to`: o `effective_from` da vigência seguinte do mesmo contrato."""
    return _one_line(
        f"""
        SELECT *,
            LEAD(effective_from) OVER (
                PARTITION BY merchant_id, product, brand, installments_from
                ORDER BY effective_from
            ) AS effective_to
        FROM {source}
        """
    )


def _statements(catalog: str, sources: tuple[Source, ...]) -> list[str]:
    """Schemas, tabelas da Bronze e da Silver e views `_current` das fontes dadas, nessa ordem."""
    current_views = [
        f"CREATE OR REPLACE VIEW {catalog}.{current_view_name(source)} AS "
        f"{current_query(f'{catalog}.{source.silver_table}')}"
        for source in sources
    ]
    return [
        f"CREATE SCHEMA IF NOT EXISTS {catalog}.bronze",
        f"CREATE SCHEMA IF NOT EXISTS {catalog}.silver",
        *(_create_table(f"{catalog}.{source.bronze_table}", BRONZE_COLUMNS) for source in sources),
        *(
            _create_table(f"{catalog}.{source.silver_table}", source.silver_columns)
            for source in sources
        ),
        *current_views,
    ]


def build_statements(catalog: str) -> list[str]:
    """DDL do S4 na ordem de execução: schemas, tabelas e, por último, as views."""
    effective_view = (
        f"CREATE OR REPLACE VIEW {catalog}.silver.s4_contracts_effective AS "
        f"{effective_query(f'{catalog}.{current_view_name(CONTRACTS)}')}"
    )
    return [*_statements(catalog, S4_SOURCES), effective_view]


def build_settlement_statements(catalog: str) -> list[str]:
    """DDL do S2 e do S3 na ordem de execução: schemas, tabelas e, por último, as views."""
    return _statements(catalog, S2_S3_SOURCES)


def build_gateway_statements(catalog: str) -> list[str]:
    """DDL do S1 na ordem de execução: schemas, tabelas e, por último, a view `_current`.

    O Volume de checkpoints do streaming da Bronze é criado pela `init_landing`.
    """
    return _statements(catalog, S1_SOURCES)


def build_gold_statements(catalog: str) -> list[str]:
    """DDL da Gold na ordem de execução: o schema e as duas tabelas (modelo, seção 6).

    As tabelas são Delta gerenciadas, porque a Gold é gravada por `MERGE` (ADR-0003). As views
    `_current` da Silver que a Gold lê são criadas pelas tarefas de ingestão.
    """
    return [
        f"CREATE SCHEMA IF NOT EXISTS {catalog}.gold",
        _create_table(f"{catalog}.gold.{ITEM_TABLE}", ITEM_COLUMNS),
        _create_table(f"{catalog}.gold.{PAYMENT_TABLE}", PAYMENT_COLUMNS),
    ]
