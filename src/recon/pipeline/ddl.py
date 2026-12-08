"""DDL idempotente da Bronze e da Silver do S4 (RECON-36).

Tudo usa `IF NOT EXISTS` ou `CREATE OR REPLACE VIEW`, então rodar de novo não muda nada. Como
em `init_landing`, uma mudança de colunas de uma tabela já criada não é aplicada por aqui.

As views seguem o modelo de dados: `_current` devolve a versão atual de cada grão (seção 5.1) e
`s4_contracts_effective` acrescenta o fim da vigência, derivado da linha seguinte (decisão
1.9). O texto das consultas (com `QUALIFY`) é o do notebook da Silver, onde foi validado no
Databricks. O modelo de dados não diz se `effective_to` é inclusivo ou exclusivo: aqui ele é o
`effective_from` da vigência seguinte, ou seja, o fim exclusivo.
"""

from recon.pipeline.sources import BRONZE_COLUMNS, CONTRACTS, S4_SOURCES, Source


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


def build_statements(catalog: str) -> list[str]:
    """Devolve o DDL na ordem de execução: schemas, tabelas e, por último, as views."""
    current_views = [
        f"CREATE OR REPLACE VIEW {catalog}.{current_view_name(source)} AS "
        f"{current_query(f'{catalog}.{source.silver_table}')}"
        for source in S4_SOURCES
    ]
    effective_view = (
        f"CREATE OR REPLACE VIEW {catalog}.silver.s4_contracts_effective AS "
        f"{effective_query(f'{catalog}.{current_view_name(CONTRACTS)}')}"
    )
    return [
        f"CREATE SCHEMA IF NOT EXISTS {catalog}.bronze",
        f"CREATE SCHEMA IF NOT EXISTS {catalog}.silver",
        *(
            _create_table(f"{catalog}.{source.bronze_table}", BRONZE_COLUMNS)
            for source in S4_SOURCES
        ),
        *(
            _create_table(f"{catalog}.{source.silver_table}", source.silver_columns)
            for source in S4_SOURCES
        ),
        *current_views,
        effective_view,
    ]
