"""Bronze do S4: lê os arquivos como texto cru e grava só o que ainda não entrou (RECON-36).

A Bronze é append-only e não interpreta nada (RN-09, ADR-0002): toda linha do arquivo entra,
inclusive a linha de nomes de colunas. A identidade do registro é por localização (modelo de
dados, decisão 1.3): sha2 de (caminho relativo, hash da linha, ordem entre linhas idênticas do
mesmo arquivo), sem a hora da ingestão nem o identificador da execução (ADR-0003, regra 2).

A lógica é a do notebook `notebooks/bronze/s4_bronze.ipynb`, validado no Databricks.
"""

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from recon.pipeline.sources import BRONZE_COLUMNS, Source


def read_raw_lines(spark: SparkSession, directory: str, source: Source) -> DataFrame:
    """Lê os arquivos `<prefixo>_*.csv` da pasta como texto, uma linha por registro."""
    return (
        spark.read.format("text")
        .option("pathGlobFilter", f"{source.file_prefix}_*.csv")
        .load(directory)
        .select(
            F.col("_metadata.file_path").alias("file_path"),
            F.col("_metadata.file_modification_time").alias("file_modified_at"),
            F.col("value").alias("raw_line"),
        )
    )


def add_identity(lines: DataFrame, source: Source) -> DataFrame:
    """Acrescenta o caminho relativo ao Volume, o hash da linha, a ocorrência e o identificador."""
    same_line_in_file = Window.partitionBy("source_file", "raw_record_hash").orderBy(
        "raw_record_hash"
    )
    identity_parts = ["source_file", "raw_record_hash", F.col("occurrence_no").cast("string")]
    return (
        lines.withColumn("source_file", F.regexp_extract("file_path", f"/{source.volume}/(.+)$", 1))
        .withColumn("raw_record_hash", F.sha2("raw_line", 256))
        .withColumn("occurrence_no", F.row_number().over(same_line_in_file))
        .withColumn("source_record_id", F.sha2(F.concat_ws("|", *identity_parts), 256))
    )


def add_control_columns(rows: DataFrame, run_id: str) -> DataFrame:
    """Acrescenta a hora e o código da execução e deixa as 8 colunas na ordem da tabela."""
    return (
        rows.withColumn("ingested_at", F.current_timestamp())
        .withColumn("ingest_run_id", F.lit(run_id))
        .withColumnRenamed("file_modified_at", "source_file_modified_at")
        .select(*[name for name, _ in BRONZE_COLUMNS])
    )


def append_new_rows(spark: SparkSession, rows: DataFrame, target: str) -> int:
    """Grava em `target` só as linhas cujo `source_record_id` ainda não está na tabela.

    Rodar de novo com os mesmos arquivos não grava nada (RN-11). Devolve quantas linhas entraram.
    """
    known_ids = spark.table(target).select("source_record_id")
    new_rows = rows.join(known_ids, on="source_record_id", how="left_anti")
    written = new_rows.count()
    if written:
        new_rows.write.mode("append").insertInto(target)
    return written
