# Databricks notebook source
import time
from pyspark.sql import functions as F

# COMMAND ----------

dbutils.widgets.text("etapa", "")
etapa = dbutils.widgets.get("etapa")
assert etapa, "parâmetro 'etapa' não informado"

# COMMAND ----------

time.sleep(60)
df = spark.range(1).select(
    F.lit(etapa).alias("etapa"),
    F.current_timestamp().alias("terminou_em"),
)
df.show(truncate=False)