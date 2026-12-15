"""Bronze do S4, do S2, do S3 e do S1: texto cru, só o que ainda não entrou (RECON-36, 37, 38).

A Bronze é append-only e não interpreta nada (RN-09, ADR-0002): toda linha do arquivo entra,
inclusive a linha de nomes de colunas. A identidade do registro é por localização (modelo de
dados, decisão 1.3): sha2 de (caminho relativo, hash da linha, ordem entre linhas idênticas do
mesmo arquivo), sem a hora da ingestão nem o identificador da execução (ADR-0003, regra 2).

As fontes CSV (S4, S2 e S3) releem a pasta inteira a cada execução e se protegem pelo
`source_record_id` (RN-11). O S1 tem muitos arquivos por dia e chegada contínua; por isso lê em
streaming com `Trigger.AvailableNow` e checkpoint (ADR-0005): só os arquivos novos são lidos, e
o mesmo `source_record_id` continua barrando o que já entrou se o checkpoint for perdido.

A lógica é a dos notebooks `notebooks/bronze/s4_bronze.ipynb` e `s1_bronze.ipynb`, validados
no Databricks.
"""

import sys

from pyspark import cloudpickle
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from recon.pipeline import sources
from recon.pipeline.sources import BRONZE_COLUMNS, Source


def _raw_columns(frame: DataFrame) -> DataFrame:
    """Do leitor de texto: caminho, data de modificação do arquivo e a linha."""
    return frame.select(
        F.col("_metadata.file_path").alias("file_path"),
        F.col("_metadata.file_modification_time").alias("file_modified_at"),
        F.col("value").alias("raw_line"),
    )


def _file_pattern(source: Source) -> str:
    return f"{source.file_prefix}_*.{source.file_format}"


def read_raw_lines(spark: SparkSession, directory: str, source: Source) -> DataFrame:
    """Lê os arquivos `<prefixo>_*.<formato>` da pasta como texto, uma linha por registro."""
    reader = spark.read.format("text").option("pathGlobFilter", _file_pattern(source))
    return _raw_columns(reader.load(directory))


def read_raw_lines_stream(spark: SparkSession, directory: str, source: Source) -> DataFrame:
    """Como `read_raw_lines`, mas em streaming: a cada execução só chegam os arquivos novos."""
    reader = spark.readStream.format("text").option("pathGlobFilter", _file_pattern(source))
    return _raw_columns(reader.load(directory))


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


def make_batch_processor(source: Source, target: str, run_id: str):
    """Devolve a função que o stream chama a cada micro-lote com as linhas dos arquivos novos.

    A identidade usa uma janela (a ocorrência entre linhas iguais do mesmo arquivo), que um stream
    não aceita: por isso ela é calculada aqui, dentro do `foreachBatch`, onde o lote é um
    DataFrame comum. Todas as linhas de um arquivo chegam no mesmo micro-lote.
    """

    def process_batch(batch_df: DataFrame, batch_id: int) -> None:
        rows = add_control_columns(add_identity(batch_df, source), run_id)
        append_new_rows(batch_df.sparkSession, rows, target)

    return process_batch


def _ship_code_with_the_callback() -> None:
    """Faz o `foreachBatch` levar junto o código deste módulo e o de `sources`.

    No Spark Connect a função do `foreachBatch` roda num processo Python do servidor, que não tem
    a pasta `src` (o `run_task.py` a acrescenta ao `sys.path` só no cliente). Sem isto, o
    servidor tentaria importar `recon` e falharia com `ModuleNotFoundError`. Registrar os módulos
    faz o cloudpickle gravá-los por valor, dentro da função serializada.
    """
    for module in (sys.modules[__name__], sources):
        cloudpickle.register_pickle_by_value(module)


def ingest_stream(
    spark: SparkSession, directory: str, source: Source, target: str, checkpoint: str, run_id: str
) -> int:
    """Grava na Bronze as linhas dos arquivos novos da pasta e devolve quantas entraram.

    `Trigger.AvailableNow` processa o que há e para. O total vem da própria tabela (linhas com o
    `run_id` desta execução): no Spark Connect o `foreachBatch` pode rodar fora do processo que
    chama esta função, e então um contador em memória não chegaria até aqui. O `refreshTable`
    faz esta sessão enxergar o que o stream gravou na sessão dele: com Delta não muda nada, mas
    numa tabela sem log de transações (o Parquet dos testes locais) a lista de arquivos em cache
    ficaria velha.
    """
    _ship_code_with_the_callback()
    query = (
        read_raw_lines_stream(spark, directory, source)
        .writeStream.foreachBatch(make_batch_processor(source, target, run_id))
        .option("checkpointLocation", checkpoint)
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()
    spark.catalog.refreshTable(target)
    return spark.table(target).filter(F.col("ingest_run_id") == run_id).count()
