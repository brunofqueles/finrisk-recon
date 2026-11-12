# Databricks notebook source
from pyspark.sql import functions as F

# COMMAND ----------

dbutils.widgets.text("catalog", "")
catalog = dbutils.widgets.get("catalog")
assert catalog, "parâmetro 'catalog' não informado"

# COMMAND ----------

spark.sql(f"CREATE CATALOG IF NOT EXISTS {catalog}")
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {catalog}.v01")

df = (
    spark.range(3)
    .withColumn("catalog", F.lit(catalog))
    .withColumn("executado_em", F.current_timestamp())
)
df.write.mode("overwrite").saveAsTable(f"{catalog}.v01.hello_recon")
print(f"Tabela gravada em {catalog}.v01.hello_recon")