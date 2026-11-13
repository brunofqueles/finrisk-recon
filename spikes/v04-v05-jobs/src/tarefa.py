# Databricks notebook source
from pyspark.sql import functions as F

# COMMAND ----------

dbutils.widgets.text("etapa", "")
etapa = dbutils.widgets.get("etapa")
assert etapa, "parâmetro 'etapa' não informado"

# COMMAND ----------

df = spark.range(1).select(
    F.lit(etapa).alias("etapa"),
    F.current_timestamp().alias("executado_em"),
)
df.show(truncate=False)