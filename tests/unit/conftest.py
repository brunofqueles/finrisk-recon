"""Fixtures compartilhadas dos testes: a sessão Spark local (RECON-36) e a `ops.executions` (RECON-40).

O Spark 4 precisa de Java 17 ou mais. No CI isso é obrigatório: se a sessão não sobe, o teste
falha. Em uma máquina sem Java compatível o teste é pulado, para não travar quem só mexe nos
testes sem Spark.
"""

import os
import sys

import pytest


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    try:
        from pyspark.sql import SparkSession

        session = (
            SparkSession.builder.master("local[1]")
            .appName("recon-tests")
            .config("spark.ui.enabled", "false")
            .config("spark.driver.bindAddress", "127.0.0.1")
            .config("spark.sql.shuffle.partitions", "2")
            # Sem log de transações (o Parquet dos testes), a sessão principal não enxergaria o que
            # o stream gravou na sessão dele: sem cache de relação cada consulta lista os arquivos.
            .config("spark.sql.filesourceTableRelationCacheSize", "0")
            .config("spark.sql.warehouse.dir", str(tmp_path_factory.mktemp("warehouse")))
            .getOrCreate()
        )
    except Exception as error:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"Spark local indisponível ({type(error).__name__}); roda no CI")
    yield session
    session.stop()


@pytest.fixture
def ops_executions(spark):
    """Schema `ops` do catálogo local com a `executions` vazia, criada pelo DDL da `init_landing`.

    Só a tabela: o Volume `checkpoints` do mesmo DDL não existe no Spark local.
    """
    from recon.tasks import init_landing

    statement = next(
        s for s in init_landing.build_statements("spark_catalog") if ".ops.executions (" in s
    )
    spark.sql("DROP SCHEMA IF EXISTS spark_catalog.ops CASCADE")
    spark.sql("CREATE SCHEMA spark_catalog.ops")
    spark.sql(statement)
    yield
    spark.sql("DROP SCHEMA IF EXISTS spark_catalog.ops CASCADE")
