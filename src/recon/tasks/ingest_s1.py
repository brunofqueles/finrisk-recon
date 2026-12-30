"""Ingere o S1 (eventos do gateway) do Volume até a Silver (RECON-38).

Mesmo caminho da `ingest_s4` e da `ingest_s2_s3`, com uma diferença na Bronze: cria o DDL se
faltar; lê em streaming, com `Trigger.AvailableNow` e checkpoint, só os arquivos `s1_*.json` que
ainda não foram lidos (ADR-0005) e grava as linhas novas na Bronze; depois acrescenta à Silver os
registros novos ou que mudaram de classificação. Rodar de novo com os mesmos arquivos não grava
nada (RN-11), mesmo se o checkpoint for apagado: o `source_record_id` barra o que já entrou.

A Bronze é gravada antes da Silver: uma linha inválida interrompe a Silver (decisão 9; a
quarentena é da C2, RECON-44), mas não impede que o texto cru fique guardado.

Não usa `reference_date`: a data do arquivo vem do nome dele (`s1_AAAAMMDD_NNNNNN.json`), e a
`generate_debit` é quem cria os arquivos do dia.

Devolve o que mediu de cada tabela (`TableMeasure`, RECON-58). Na Bronze o `rows_read` fica nulo: o
stream não devolve quantas linhas leu, só a tabela mostra quantas entraram.
"""

import time
import uuid

from recon.pipeline import bronze, ddl, silver
from recon.pipeline.executions_model import TableMeasure, elapsed_ms
from recon.pipeline.sources import S1_GATEWAY_EVENTS, checkpoint_path, volume_path


def run(spark, context) -> dict[str | None, TableMeasure]:
    catalog = context.catalog
    source = S1_GATEWAY_EVENTS
    for statement in ddl.build_gateway_statements(catalog):
        print(statement)
        spark.sql(statement)

    run_id = uuid.uuid4().hex
    measures = {}

    started = time.monotonic()
    written = bronze.ingest_stream(
        spark,
        volume_path(catalog, source.volume),
        source,
        f"{catalog}.{source.bronze_table}",
        checkpoint_path(catalog, source.checkpoint_name),
        run_id,
    )
    measures[source.bronze_table] = TableMeasure(
        duration_ms=elapsed_ms(started), rows_written=written
    )
    print(f"{source.table_name}: {written} linha(s) nova(s) na Bronze")

    started = time.monotonic()
    result = silver.load_entity(
        spark,
        source,
        f"{catalog}.{source.bronze_table}",
        f"{catalog}.{source.silver_table}",
        run_id,
    )
    measures[source.silver_table] = TableMeasure(
        duration_ms=elapsed_ms(started),
        rows_read=result.read,
        rows_written=result.written,
        rows_duplicate=result.duplicates,
    )
    print(f"{source.table_name}: {result.written} linha(s) gravada(s) na Silver")

    return measures
