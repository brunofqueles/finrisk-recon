"""Silver do S4, do S2, do S3 e do S1: tipos, validação e versões que só acrescentam.

(RECON-36, 37 e 38.)

A Silver interpreta a linha crua da Bronze, converte os tipos e classifica cada registro dentro
do seu grão (modelo de dados, seção 5.1 e decisão 1.2). Nada é atualizado no lugar (RN-09): se a
classificação de um registro muda, entra uma linha nova com `record_rev` maior.

A lógica é a dos notebooks `notebooks/silver/s4_silver.ipynb`, `s2_s3_silver.ipynb` e
`s1_silver.ipynb`, validados no Databricks.

Limites desta versão:
- Linha ou arquivo inválido interrompe a tarefa com `ValueError`. A quarentena (RN-10) é da C2
  (RECON-44).
- Nenhuma fonte usa o marcador de correção ainda, então só valem as linhas 0, 1 e 4 da decisão
  1.2: `ORIGINAL`, `DUPLICATE` de subtipo `REPETICAO` e `DUPLICATE` de subtipo `CONFLITO`. O
  `resend_flag` do S2 é lido, mas não muda a classificação (RECON-73). `ARQUIVO_REPETIDO` e
  `REENTREGA` dependem da `silver.file_registry` e ficam para a C1.
- No S2 e no S3 o cabeçalho (`H`) e o rodapé (`T`) ficam só na Bronze: a `silver.file_registry`,
  que os usaria, não faz parte da RECON-37. O S1 não tem cabeçalho nem rodapé.
- No S1 toda duplicata de conteúdo igual sai como `REPETICAO`, mesmo quando repete o `event_id`
  (o modelo chamaria de `REENTREGA`): a distinção é da RECON-49.
- Na ordem de entrega (decisão 1.4) duas linhas de conteúdos diferentes do mesmo arquivo e do
  mesmo grão empatam, porque a Bronze não guarda a posição da linha no arquivo. O desempate é o
  `source_record_id`: estável, mas arbitrário.
"""

from typing import NamedTuple

from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from recon.pipeline.sources import (
    CONTROL_TYPES,
    SEPARATOR,
    SILVER_CONTROL_COLUMNS,
    TYPE_FORMATS,
    Source,
)

ORIGINAL = "ORIGINAL"
DUPLICATE = "DUPLICATE"

DELIVERY_ORDER = [
    "reference_date",
    "file_sequence",
    "source_file",
    "occurrence_no",
    "source_record_id",
]


def read_bronze(spark: SparkSession, table: str) -> DataFrame:
    """As linhas cruas de uma entidade na Bronze."""
    return spark.table(table).select("source_record_id", "source_file", "occurrence_no", "raw_line")


def split_fields(lines: DataFrame, source: Source) -> DataFrame:
    """Separa a linha crua em campos de texto, sem as linhas que não são registros.

    No S4 a linha descartada é a de nomes de colunas; no S2 e no S3, as de cabeçalho (`H`) e de
    rodapé (`T`). No S1 (JSON) toda linha é um registro e cada campo vem do objeto. Qualquer outra
    linha segue adiante e é conferida na validação: um texto que não é JSON, por exemplo, deixa
    todos os campos nulos e cai em `ausente (obrigatório)`.
    """
    if source.file_format == "json":
        return _open_json(lines, source)
    parts = F.split("raw_line", SEPARATOR, -1)
    texts = []
    for position, column in enumerate(source.columns, start=1):
        field = F.try_element_at(parts, F.lit(position))
        texts.append(F.nullif(F.trim(field), F.lit("")).alias(column.name))
    if source.record_types:
        first_field = F.trim(F.try_element_at(parts, F.lit(1)))
        is_control = F.coalesce(first_field.isin(*CONTROL_TYPES), F.lit(False))
        records = lines.filter(~is_control)
    else:
        records = lines.filter(F.col("raw_line") != source.header)
    return records.select(
        "source_record_id",
        "source_file",
        "occurrence_no",
        "raw_line",
        F.size(parts).alias("field_count"),
        *texts,
    )


def _open_json(lines: DataFrame, source: Source) -> DataFrame:
    """Cada campo do objeto JSON como texto; ausente, vazio ou `null` viram nulo."""
    texts = []
    for column in source.columns:
        field = F.get_json_object("raw_line", f"$.{column.name}")
        texts.append(F.nullif(F.trim(field), F.lit("")).alias(column.name))
    return lines.select("source_record_id", "source_file", "occurrence_no", "raw_line", *texts)


def convert_types(fields: DataFrame, source: Source) -> DataFrame:
    """Converte os campos para os tipos e lista, por linha, o que está errado (`problems`)."""
    problems = []
    if source.file_format == "csv":
        count_message = F.concat(
            F.lit("número de campos = "),
            F.col("field_count").cast("string"),
            F.lit(f", esperado {len(source.columns)}"),
        )
        problems.append(F.when(F.col("field_count") != len(source.columns), count_message))
    typed = []
    for column in source.columns:
        text = F.col(column.name)
        value = text.try_cast(column.sql_type)
        shown = F.concat(F.lit(f"{column.name} = '"), text, F.lit("'"))
        if column.required:
            problems.append(F.when(text.isNull(), F.lit(f"{column.name} ausente (obrigatório)")))
        elif column.required_in:
            missing = text.isNull() & F.col("record_type").isin(*column.required_in)
            where = ", ".join(column.required_in)
            message = f"{column.name} ausente (obrigatório em {where})"
            problems.append(F.when(missing, F.lit(message)))
        bad_format = value.isNull()
        if column.sql_type in TYPE_FORMATS:
            bad_format = bad_format | ~text.rlike(TYPE_FORMATS[column.sql_type])
        problems.append(
            F.when(
                text.isNotNull() & bad_format,
                F.concat(shown, F.lit(f" não é {column.sql_type.lower()}")),
            )
        )
        if column.domain:
            outside = value.isNotNull() & ~value.isin(*column.domain)
            problems.append(F.when(outside, F.concat(shown, F.lit(" fora do domínio"))))
        typed.append(value.alias(column.name))
    return fields.select(
        "source_record_id",
        "source_file",
        "occurrence_no",
        "raw_line",
        *typed,
        F.array_compact(F.array(*problems)).alias("problems"),
    )


def add_file_info(typed: DataFrame, source: Source) -> DataFrame:
    """Lê a data de referência e a sequência do nome do arquivo (último trecho do caminho)."""
    file_name = F.element_at(F.split("source_file", "/"), -1)
    extension = source.file_format
    pattern = rf"^{source.file_prefix}_(\d{{4}})(\d{{2}})(\d{{2}})_(\d{{6}})\.{extension}$"

    def name_part(group: int):
        return F.regexp_extract(file_name, pattern, group)

    reference_date = F.concat_ws("-", name_part(1), name_part(2), name_part(3)).try_cast("date")
    file_sequence = name_part(4).try_cast("int")
    wrong_name = reference_date.isNull() | file_sequence.isNull()
    name_problem = F.when(
        wrong_name,
        F.lit(f"nome de arquivo fora do padrão {source.file_prefix}_AAAAMMDD_NNNNNN.{extension}"),
    )
    return (
        typed.withColumn("reference_date", reference_date)
        .withColumn("file_sequence", file_sequence)
        .withColumn("problems", F.concat("problems", F.array_compact(F.array(name_problem))))
    )


def validate_rows(typed: DataFrame, source: Source, examples: int = 5) -> DataFrame:
    """Para com `ValueError` se houver linha inválida; senão devolve as linhas sem `problems`."""
    invalid = typed.filter(F.size("problems") > 0)
    rows = invalid.select("source_file", "raw_line", "problems").limit(examples).collect()
    if rows:
        details = "; ".join(
            f"{row['source_file']}: {row['raw_line']!r} -> {row['problems']}" for row in rows
        )
        name = f"{source.code.upper()} {source.entity}"
        raise ValueError(f"{name}: {invalid.count()} linha(s) inválida(s). Exemplos: {details}")
    return typed.drop("problems")


def hash_columns(names, timestamps=()) -> Column:
    """sha2 dos valores unidos por `|`, com nulo como texto vazio (modelo de dados, seção 3).

    As colunas em `timestamps` entram como segundos UTC desde 1970, não como texto, porque o texto
    de um timestamp depende do fuso da sessão do Spark e o hash não pode depender dele.
    """
    values = []
    for name in names:
        value = F.col(name)
        if name in timestamps:
            value = value.cast("long")
        values.append(F.coalesce(value.cast("string"), F.lit("")))
    return F.sha2(F.concat_ws("|", *values), 256)


def add_transaction_key(rows: DataFrame, source: Source) -> DataFrame:
    """Deriva a `transaction_key` (RN-01) e, se a fonte tem `origin_fallback`, a chave de origem.

    Um ajuste do S2 sem transação de origem não tem `transaction_key`: o grão usa `PAYMENT:` mais
    o pagamento (modelo de dados, seção 5.2). No S1 os componentes são obrigatórios, então a
    chave sempre existe e não há chave de origem.
    """
    has_transaction = F.lit(True)
    for name in source.transaction_key_from:
        has_transaction = has_transaction & F.col(name).isNotNull()
    keyed = rows.withColumn(
        "transaction_key", F.when(has_transaction, hash_columns(source.transaction_key_from))
    )
    if not source.origin_fallback:
        return keyed
    fallback = F.concat(F.lit("PAYMENT:"), F.col(source.origin_fallback))
    return keyed.withColumn("origin_key", F.coalesce("transaction_key", fallback))


def add_hashes(rows: DataFrame, source: Source) -> DataFrame:
    """Calcula a chave do registro (grão) e o hash do conteúdo."""
    if source.transaction_key_from:
        rows = add_transaction_key(rows, source)
    timestamps = source.timestamp_columns
    return (
        rows.withColumn("business_key", hash_columns(source.grain, timestamps))
        .withColumn("content_hash", hash_columns(source.content, timestamps))
        .drop("origin_key")
    )


def check_consistency(typed: DataFrame, source: Source) -> DataFrame:
    """Regra de qualidade RN-10 (S2): no item, o líquido é o bruto menos a taxa."""
    check = source.net_check
    if check is None:
        return typed
    expected = F.col(check.gross) - F.col(check.fee)
    inconsistent = (F.col("record_type") == check.record_type) & (F.col(check.net) != expected)
    message = F.concat(
        F.lit(f"{check.net} = "),
        F.col(check.net).cast("string"),
        F.lit(f", esperado {check.gross} - {check.fee} = "),
        expected.cast("string"),
    )
    problem = F.array_compact(F.array(F.when(inconsistent, message)))
    return typed.withColumn("problems", F.concat("problems", problem))


def prepare_rows(lines: DataFrame, source: Source) -> DataFrame:
    """Linhas cruas da Bronze -> linhas válidas, tipadas e com chave e hash (sem `raw_line`)."""
    typed = convert_types(split_fields(lines, source), source)
    checked = add_file_info(check_consistency(typed, source), source)
    return add_hashes(validate_rows(checked, source), source).drop("raw_line")


def classify(rows: DataFrame) -> DataFrame:
    """Classifica cada registro dentro do seu grão pela ordem de entrega (decisão 1.2)."""
    group = Window.partitionBy("business_key").orderBy(*DELIVERY_ORDER)
    ranked = (
        rows.withColumn("rank_in_group", F.row_number().over(group))
        .withColumn("first_id", F.first("source_record_id").over(group))
        .withColumn("first_hash", F.first("content_hash").over(group))
    )
    is_first = F.col("rank_in_group") == 1
    same_content = F.col("content_hash") == F.col("first_hash")
    no_text = F.lit(None).cast("string")
    return (
        ranked.withColumn("record_role", F.when(is_first, ORIGINAL).otherwise(DUPLICATE))
        .withColumn(
            "duplicate_kind",
            F.when(is_first, no_text).when(same_content, "REPETICAO").otherwise("CONFLITO"),
        )
        .withColumn("key_version_no", F.lit(1))
        .withColumn(
            "related_source_record_id", F.when(is_first, no_text).otherwise(F.col("first_id"))
        )
        .drop("rank_in_group", "first_id", "first_hash")
    )


def latest_revisions(existing: DataFrame) -> DataFrame:
    """A revisão mais nova de cada registro que já está na Silver."""
    newest_first = Window.partitionBy("source_record_id").orderBy(F.col("record_rev").desc())
    ranked = existing.withColumn("rev_rank", F.row_number().over(newest_first))
    return ranked.filter(F.col("rev_rank") == 1).drop("rev_rank")


def select_new_rows(rows: DataFrame, existing: DataFrame) -> DataFrame:
    """Só as linhas cujo `source_record_id` ainda não tem nenhuma revisão na Silver."""
    known_ids = existing.select("source_record_id").distinct()
    return rows.join(known_ids, on="source_record_id", how="left_anti")


def plan_rows(new_rows: DataFrame, existing: DataFrame, source: Source, run_id: str) -> DataFrame:
    """As linhas que entram na Silver: os registros novos e os que mudaram de classificação."""
    business = [name for name, _ in source.business_columns]
    shared = [
        "source_record_id",
        "business_key",
        "reference_date",
        "file_sequence",
        "source_file",
        "occurrence_no",
        "content_hash",
        *business,
    ]

    # 1. Os grupos (business_key) tocados pelos registros novos: só eles precisam ser reavaliados.
    latest = latest_revisions(existing)
    touched = new_rows.select("business_key").distinct()

    # 2. Cada grupo reúne o que já estava na Silver (revisão mais nova) e o que chegou agora.
    old_rows = latest.join(touched, on="business_key", how="left_semi").select(*shared)
    group = old_rows.unionByName(new_rows.select(*shared))

    # 3. Classifica o grupo inteiro de novo, pela ordem de entrega.
    classified = classify(group)

    # 4. Compara com a classificação que cada registro já tinha na Silver.
    previous = latest.select(
        "source_record_id",
        F.col("record_rev").alias("prev_rev"),
        F.col("record_role").alias("prev_role"),
        F.col("duplicate_kind").alias("prev_kind"),
        F.col("key_version_no").alias("prev_version"),
        F.col("related_source_record_id").alias("prev_related"),
    )
    unchanged = (
        F.col("record_role").eqNullSafe(F.col("prev_role"))
        & F.col("duplicate_kind").eqNullSafe(F.col("prev_kind"))
        & F.col("key_version_no").eqNullSafe(F.col("prev_version"))
        & F.col("related_source_record_id").eqNullSafe(F.col("prev_related"))
    )

    # 5. Entram os registros novos e os que mudaram de classificação, com a revisão seguinte.
    control = [name for name, _ in SILVER_CONTROL_COLUMNS]
    return (
        classified.join(previous, on="source_record_id", how="left")
        .filter(F.col("prev_rev").isNull() | ~unchanged)
        .withColumn("record_rev", F.coalesce(F.col("prev_rev"), F.lit(0)) + 1)
        .withColumn("version_effective_at", F.current_timestamp())
        .withColumn("silver_run_id", F.lit(run_id))
        .select(*business, *control)
    )


class LoadResult(NamedTuple):
    """O que uma carga da Silver mediu (RECON-58)."""

    read: int  # registros de dados da Bronze que ainda não estavam na Silver
    written: int  # linhas que entraram na Silver, incluindo as reclassificadas
    duplicates: int  # das que entraram, as classificadas como `DUPLICATE`


def append_rows_counted(plan: DataFrame, target: str) -> tuple[int, int]:
    """Acrescenta o plano à tabela da Silver. Devolve (linhas que entraram, quantas `DUPLICATE`)."""
    by_role = {
        row["record_role"]: row["count"] for row in plan.groupBy("record_role").count().collect()
    }
    written = sum(by_role.values())
    if written:
        plan.write.mode("append").insertInto(target)
    return written, by_role.get(DUPLICATE, 0)


def append_rows(plan: DataFrame, target: str) -> int:
    """Acrescenta o plano à tabela da Silver. Devolve quantas linhas entraram."""
    return append_rows_counted(plan, target)[0]


def load_entity(
    spark: SparkSession, source: Source, bronze_table: str, silver_table: str, run_id: str
) -> LoadResult:
    """Da Bronze à Silver de uma entidade: só o que ainda não está na Silver é interpretado."""
    existing = spark.table(silver_table)
    pending = select_new_rows(read_bronze(spark, bronze_table), existing)
    prepared = prepare_rows(pending, source)
    read = prepared.count()
    plan = plan_rows(prepared, existing, source, run_id)
    written, duplicates = append_rows_counted(plan, silver_table)
    return LoadResult(read, written, duplicates)
