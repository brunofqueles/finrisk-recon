"""Fixtures compartilhadas dos testes. Hoje: a sessão Spark local da Bronze e da Silver (RECON-36).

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
