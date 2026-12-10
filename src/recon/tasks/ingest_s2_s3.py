"""Ingere o S2 (liquidação) e o S3 (extrato) do Volume até a Silver (RECON-37).

Mesmo caminho da `ingest_s4`: cria o DDL se faltar; grava na Bronze as linhas dos arquivos que
ainda não entraram (cabeçalho `H`, registros e rodapé `T` ficam como texto cru); depois acrescenta
à Silver os registros novos ou que mudaram de classificação. Rodar de novo com os mesmos arquivos
não grava nada (RN-11).

A Bronze das duas fontes é gravada antes da Silver: uma linha inválida interrompe a Silver
(decisão 9; a quarentena é da C2, RECON-44), mas não impede que o texto cru fique guardado.

Não usa `reference_date`: a data do arquivo vem do nome dele (`s2_AAAAMMDD_NNNNNN.csv`).
"""

import uuid

from recon.pipeline import bronze, ddl, silver
from recon.pipeline.sources import S2_S3_SOURCES, volume_path


def run(spark, context) -> None:
    catalog = context.catalog
    for statement in ddl.build_settlement_statements(catalog):
        print(statement)
        spark.sql(statement)

    run_id = uuid.uuid4().hex

    for source in S2_S3_SOURCES:
        lines = bronze.read_raw_lines(spark, volume_path(catalog, source.volume), source)
        rows = bronze.add_control_columns(bronze.add_identity(lines, source), run_id)
        written = bronze.append_new_rows(spark, rows, f"{catalog}.{source.bronze_table}")
        print(f"{source.table_name}: {written} linha(s) nova(s) na Bronze")

    for source in S2_S3_SOURCES:
        written = silver.load_entity(
            spark,
            source,
            f"{catalog}.{source.bronze_table}",
            f"{catalog}.{source.silver_table}",
            run_id,
        )
        print(f"{source.table_name}: {written} linha(s) gravada(s) na Silver")
