"""Contrato mínimo das fontes que a Bronze e a Silver compartilham (RECON-36, 37 e 38).

Cada fonte de arquivos tem colunas, grão e conteúdo (modelo de dados, seções 4 e 5.2): as
entidades do S4 (um arquivo CSV por entidade), o detalhe do S2 e do S3 (um arquivo CSV por dia,
com cabeçalho `H`, registros e rodapé `T`) e os eventos do S1 (arquivos JSON Lines, 24 por dia,
sem cabeçalho nem rodapé). Os contratos de dados (G1, RECON-53) vão formalizar o layout; até
lá, este módulo é a única definição usada pelo DDL e pela ingestão. Não importa pyspark: o DDL e
os testes de forma rodam em qualquer máquina.

O layout é o dos notebooks `notebooks/silver/s4_silver.ipynb`, `s2_s3_silver.ipynb` e
`s1_silver.ipynb`, onde foi validado no Databricks; os tipos aqui estão em maiúsculas por
serem usados no DDL.
"""

from dataclasses import dataclass

SEPARATOR = ";"

# Tipos de registro que não são dados no S2 e no S3: cabeçalho (`H`) e rodapé (`T`).
CONTROL_TYPES = ("H", "T")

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
    "DECIMAL(18,2)": r"^-?\d+(\.\d{1,2})?$",
    "DATE": r"^\d{4}-\d{2}-\d{2}$",
    "TIMESTAMP": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$",
    "BOOLEAN": r"^(true|false)$",
}


@dataclass(frozen=True)
class Column:
    name: str
    sql_type: str
    required: bool = True
    domain: tuple[str, ...] = ()
    # S2: se preenchido (com `required=False`), o campo só é obrigatório nesses tipos de
    # registro, que vêm no primeiro campo da linha.
    required_in: tuple[str, ...] = ()


@dataclass(frozen=True)
class NetCheck:
    """RN-10 (S2): nos registros do tipo dado, o valor líquido é o bruto menos a taxa."""

    record_type: str
    gross: str
    fee: str
    net: str


@dataclass(frozen=True)
class Source:
    """Uma fonte de arquivos: uma entidade do S4, o detalhe do S2 ou do S3, ou os eventos do S1.

    `entity` e `code` formam o nome das tabelas (`<code>_<entity>`). No S4 o arquivo tem o nome da
    tabela; no S2, no S3 e no S1, `file_stem` dá o prefixo do arquivo
    (`s2_AAAAMMDD_NNNNNN.csv`, `s1_AAAAMMDD_NNNNNN.json`).

    Os campos depois de `volume` só o S2 e o S3 usam:
    - `record_types`: tipos de registro de detalhe (primeiro campo da linha, coluna
      `record_type`); as linhas `H` e `T` ficam só na Bronze.
    - `unstored`: colunas lidas e validadas, mas que não vão para a Silver.
    - `transaction_key_from`: componentes da `transaction_key` (RN-01), derivada na Silver e
      guardada logo depois do último componente.
    - `origin_fallback`: coluna usada no grão (`PAYMENT:<valor>`) quando não há transação de
      origem, e então a `transaction_key` é nula.
    - `net_check`: a regra RN-10.

    Os dois últimos campos são do S1:
    - `file_format`: `csv` (padrão) ou `json`; é também a extensão dos arquivos. No `json` cada
      linha é um objeto com os campos de `columns` e não há cabeçalho, rodapé nem tipo de registro.
    - `bronze_name`: nome da tabela da Bronze quando difere de `<code>_<entity>` (o modelo chama a
      Bronze do S1 de `s1_gateway_events` e a Silver de `s1_events`).
    """

    entity: str
    columns: tuple[Column, ...]
    grain: tuple[str, ...]
    content: tuple[str, ...]
    volume: str = "s4_cadastros"
    code: str = "s4"
    file_stem: str = ""
    record_types: tuple[str, ...] = ()
    unstored: tuple[str, ...] = ()
    transaction_key_from: tuple[str, ...] = ()
    origin_fallback: str = ""
    net_check: NetCheck | None = None
    file_format: str = "csv"
    bronze_name: str = ""

    def __post_init__(self):
        if self.file_format not in ("csv", "json"):
            raise ValueError(f"{self.entity}: file_format deve ser csv ou json")
        names = {column.name for column in self.columns}
        derived = {"transaction_key", "origin_key"} if self.transaction_key_from else set()
        for group_name, group in (("grain", self.grain), ("content", self.content)):
            unknown = set(group) - names - derived
            if unknown:
                raise ValueError(f"{self.entity}: {group_name} com colunas inexistentes: {unknown}")
        if set(self.grain) & set(self.content):
            raise ValueError(f"{self.entity}: grão e conteúdo não podem repetir colunas")
        for group_name, group in (
            ("unstored", self.unstored),
            ("transaction_key_from", self.transaction_key_from),
        ):
            unknown = set(group) - names
            if unknown:
                raise ValueError(f"{self.entity}: {group_name} com colunas inexistentes: {unknown}")
        if self.record_types and self.columns[0].name != "record_type":
            raise ValueError(f"{self.entity}: com record_types, o primeiro campo é record_type")
        if self.origin_fallback and self.origin_fallback not in names:
            raise ValueError(f"{self.entity}: origin_fallback precisa ser uma coluna da fonte")
        if "origin_key" in self.grain and not self.origin_fallback:
            raise ValueError(f"{self.entity}: origin_key no grão exige origin_fallback")

    @property
    def file_prefix(self) -> str:
        return self.file_stem or f"s4_{self.entity}"

    @property
    def table_name(self) -> str:
        return f"{self.code}_{self.entity}"

    @property
    def bronze_table(self) -> str:
        return f"bronze.{self.bronze_name or self.table_name}"

    @property
    def silver_table(self) -> str:
        return f"silver.{self.table_name}"

    @property
    def checkpoint_name(self) -> str:
        """Nome da pasta de checkpoint da Bronze em streaming (hoje só o S1)."""
        return f"{self.code}_bronze"

    @property
    def timestamp_columns(self) -> tuple[str, ...]:
        """Colunas de data e hora: entram nos hashes como segundos UTC, não como texto."""
        return tuple(c.name for c in self.columns if c.sql_type == "TIMESTAMP")

    @property
    def header(self) -> str:
        """Linha de nomes de colunas esperada no começo de cada arquivo (só o S4 tem)."""
        return SEPARATOR.join(column.name for column in self.columns)

    @property
    def business_columns(self) -> tuple[tuple[str, str], ...]:
        """Colunas de negócio da Silver, na ordem da tabela (sem as de controle)."""
        columns = []
        last_component = self.transaction_key_from[-1] if self.transaction_key_from else None
        for column in self.columns:
            if column.name in self.unstored:
                continue
            columns.append((column.name, column.sql_type))
            if column.name == last_component:
                columns.append(("transaction_key", "STRING"))
        return tuple(columns)

    @property
    def silver_columns(self) -> tuple[tuple[str, str], ...]:
        return self.business_columns + SILVER_CONTROL_COLUMNS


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

# S2: itens (`I`) e ajustes (`A`) da liquidação (modelo de dados, seção 5.2). O gerador só produz
# itens; o ajuste vale pelo modelo e é testado com linhas de teste. O `resend_flag` é lido como
# `true` ou `false`, que é o que o gerador escreve (o modelo cita `S`); ele não faz parte do
# conteúdo e, até a RECON-73, não muda a classificação.
S2_SETTLEMENT_LINES = Source(
    entity="settlement_lines",
    code="s2",
    volume="s2_liquidacao",
    file_stem="s2",
    record_types=("I", "A"),
    columns=(
        Column("record_type", "STRING", domain=("I", "A")),
        Column("payment_id", "STRING"),
        Column("merchant_id", "STRING", required=False, required_in=("I",)),
        Column("nsu", "STRING", required=False, required_in=("I",)),
        Column("authorization_code", "STRING", required=False, required_in=("I",)),
        Column("installment_number", "INT", required=False, required_in=("I",)),
        Column(
            "adjustment_type",
            "STRING",
            required=False,
            required_in=("A",),
            domain=("CANCELLATION", "DEBIT_COMPENSATION"),
        ),
        Column("adjustment_seq", "INT", required=False, required_in=("A",)),
        Column("gross_amount", "DECIMAL(18,2)", required=False, required_in=("I",)),
        Column("fee_amount", "DECIMAL(18,2)", required=False, required_in=("I",)),
        Column("net_amount", "DECIMAL(18,2)"),
        Column("payment_date", "DATE"),
        Column("payment_status", "STRING", domain=("SCHEDULED", "PAID", "POSTPONED")),
        Column("resend_flag", "BOOLEAN"),
    ),
    grain=("origin_key", "installment_number", "record_type", "adjustment_type", "adjustment_seq"),
    content=(
        "payment_id",
        "gross_amount",
        "fee_amount",
        "net_amount",
        "payment_date",
        "payment_status",
    ),
    transaction_key_from=("merchant_id", "nsu", "authorization_code"),
    origin_fallback="payment_id",
    net_check=NetCheck("I", "gross_amount", "fee_amount", "net_amount"),
)

# S3: lançamentos (`E`) do extrato bancário. O modelo não guarda o tipo de registro na Silver.
S3_BANK_ENTRIES = Source(
    entity="bank_entries",
    code="s3",
    volume="s3_extrato",
    file_stem="s3",
    record_types=("E",),
    unstored=("record_type",),
    columns=(
        Column("record_type", "STRING", domain=("E",)),
        Column("bank_entry_id", "STRING"),
        Column("entry_date", "DATE"),
        Column("amount", "DECIMAL(18,2)"),
        Column("payment_reference", "STRING"),
        Column("description", "STRING", required=False),
    ),
    grain=("bank_entry_id",),
    content=("entry_date", "amount", "payment_reference", "description"),
)

S2_S3_SOURCES = (S2_SETTLEMENT_LINES, S3_BANK_ENTRIES)

# S1: eventos do gateway, uma linha JSON por evento (modelo de dados, seção 5.2). O `event_id` é
# identificador técnico: fica na Silver, mas fora do grão e do conteúdo. Todos os campos são
# obrigatórios. A Bronze tem o nome do gateway e a Silver o do evento, como no modelo.
S1_GATEWAY_EVENTS = Source(
    entity="events",
    code="s1",
    volume="s1_gateway",
    file_stem="s1",
    file_format="json",
    bronze_name="s1_gateway_events",
    columns=(
        Column("event_id", "STRING"),
        Column("merchant_id", "STRING"),
        Column("nsu", "STRING"),
        Column("authorization_code", "STRING"),
        Column("event_type", "STRING", domain=("AUTHORIZED", "CAPTURED", "CANCELLED", "REFUNDED")),
        Column("event_seq", "INT"),
        Column("event_time", "TIMESTAMP"),
        Column("amount", "DECIMAL(18,2)"),
        Column("product", "STRING", domain=("DEBIT", "CREDIT_CASH", "CREDIT_INSTALLMENT")),
        Column("brand", "STRING"),
        Column("installments", "INT"),
    ),
    grain=("transaction_key", "event_type", "event_seq"),
    content=("amount", "event_time", "product", "brand", "installments"),
    transaction_key_from=("merchant_id", "nsu", "authorization_code"),
)

S1_SOURCES = (S1_GATEWAY_EVENTS,)


def volume_path(catalog: str, volume: str) -> str:
    """Caminho do Volume de uma fonte no catálogo (criado pela `init_landing`)."""
    return f"/Volumes/{catalog}/landing/{volume}"


def checkpoint_path(catalog: str, name: str) -> str:
    """Pasta de checkpoint de uma ingestão em streaming, no Volume `ops.checkpoints`."""
    return f"/Volumes/{catalog}/ops/checkpoints/{name}"
