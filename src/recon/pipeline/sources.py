"""Contrato mínimo das fontes do S4 que a Bronze e a Silver compartilham (RECON-36).

Cada entidade do S4 tem um arquivo CSV, colunas, grão e conteúdo (modelo de dados, seções 4 e
5.2). Os contratos de dados (G1, RECON-53) vão formalizar o layout; até lá, este módulo é a
única definição usada pelo DDL e pela ingestão. Não importa pyspark: o DDL e os testes de
forma rodam em qualquer máquina.

O layout é o mesmo do notebook `notebooks/silver/s4_silver.ipynb`, onde foi validado no
Databricks; os tipos aqui estão em maiúsculas por serem usados no DDL.
"""

from dataclasses import dataclass

SEPARATOR = ";"

# Colunas comuns a todas as tabelas da Bronze (modelo de dados, seção 4).
BRONZE_COLUMNS = (
    ("source_record_id", "STRING"),
    ("source_file", "STRING"),
    ("source_file_modified_at", "TIMESTAMP"),
    ("raw_line", "STRING"),
    ("raw_record_hash", "STRING"),
    ("occurrence_no", "INT"),
    ("ingested_at", "TIMESTAMP"),
    ("ingest_run_id", "STRING"),
)

# Colunas de controle de toda tabela de negócio da Silver (modelo de dados, seção 5.1).
SILVER_CONTROL_COLUMNS = (
    ("source_record_id", "STRING"),
    ("record_rev", "INT"),
    ("business_key", "STRING"),
    ("reference_date", "DATE"),
    ("file_sequence", "INT"),
    ("source_file", "STRING"),
    ("occurrence_no", "INT"),
    ("content_hash", "STRING"),
    ("record_role", "STRING"),
    ("duplicate_kind", "STRING"),
    ("key_version_no", "INT"),
    ("related_source_record_id", "STRING"),
    ("version_effective_at", "TIMESTAMP"),
    ("silver_run_id", "STRING"),
)


# Formato aceito para cada tipo não textual. O cast do Spark é permissivo (por exemplo, aceita
# "2026-12" como data), então a Silver confere o formato à parte. O tipo STRING não tem formato.
TYPE_FORMATS = {
    "INT": r"^-?\d+$",
    "DECIMAL(9,6)": r"^\d+(\.\d{1,6})?$",
    "DATE": r"^\d{4}-\d{2}-\d{2}$",
    "BOOLEAN": r"^(true|false)$",
}


@dataclass(frozen=True)
class Column:
    name: str
    sql_type: str
    required: bool = True
    domain: tuple[str, ...] = ()


@dataclass(frozen=True)
class Source:
    """Uma entidade do S4: `entity` vira o nome do arquivo e das tabelas."""

    entity: str
    columns: tuple[Column, ...]
    grain: tuple[str, ...]
    content: tuple[str, ...]
    volume: str = "s4_cadastros"

    def __post_init__(self):
        names = {column.name for column in self.columns}
        for group_name, group in (("grain", self.grain), ("content", self.content)):
            unknown = set(group) - names
            if unknown:
                raise ValueError(f"{self.entity}: {group_name} com colunas inexistentes: {unknown}")
        if set(self.grain) & set(self.content):
            raise ValueError(f"{self.entity}: grão e conteúdo não podem repetir colunas")

    @property
    def file_prefix(self) -> str:
        return f"s4_{self.entity}"

    @property
    def bronze_table(self) -> str:
        return f"bronze.{self.file_prefix}"

    @property
    def silver_table(self) -> str:
        return f"silver.{self.file_prefix}"

    @property
    def header(self) -> str:
        """Linha de nomes de colunas esperada no começo de cada arquivo."""
        return SEPARATOR.join(column.name for column in self.columns)

    @property
    def silver_columns(self) -> tuple[tuple[str, str], ...]:
        business = tuple((column.name, column.sql_type) for column in self.columns)
        return business + SILVER_CONTROL_COLUMNS


MERCHANTS = Source(
    entity="merchants",
    columns=(
        Column("merchant_id", "STRING"),
        Column("merchant_name", "STRING"),
        Column("status", "STRING", domain=("ACTIVE", "INACTIVE")),
        Column("effective_from", "DATE"),
    ),
    grain=("merchant_id", "effective_from"),
    content=("merchant_name", "status"),
)

CONTRACTS = Source(
    entity="contracts",
    columns=(
        Column("merchant_id", "STRING"),
        Column("product", "STRING", domain=("DEBIT", "CREDIT_CASH", "CREDIT_INSTALLMENT")),
        Column("brand", "STRING"),
        Column("installments_from", "INT"),
        Column("installments_to", "INT"),
        Column("mdr_rate", "DECIMAL(9,6)"),
        Column("first_settlement_days", "INT"),
        Column("installment_interval_days", "INT", required=False),
        Column("day_count", "STRING", domain=("BUSINESS", "CALENDAR")),
        Column("effective_from", "DATE"),
    ),
    grain=("merchant_id", "product", "brand", "installments_from", "effective_from"),
    content=(
        "installments_to",
        "mdr_rate",
        "first_settlement_days",
        "installment_interval_days",
        "day_count",
    ),
)

CALENDAR = Source(
    entity="calendar",
    columns=(
        Column("calendar_date", "DATE"),
        Column("is_business_day", "BOOLEAN"),
        Column("holiday_name", "STRING", required=False),
    ),
    grain=("calendar_date",),
    content=("is_business_day", "holiday_name"),
)

S4_SOURCES = (MERCHANTS, CONTRACTS, CALENDAR)


def volume_path(catalog: str, volume: str) -> str:
    """Caminho do Volume de uma fonte no catálogo (criado pela `init_landing`)."""
    return f"/Volumes/{catalog}/landing/{volume}"
