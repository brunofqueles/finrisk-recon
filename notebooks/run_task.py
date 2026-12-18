# Databricks notebook source
# Único notebook do projeto (ADR-0008). Não tem lógica de negócio: lê os parâmetros da
# tarefa, acrescenta o código do projeto ao sys.path e entrega para `recon.runner`.
import sys

# COMMAND ----------

dbutils.widgets.text("task_name", "")
dbutils.widgets.text("catalog", "")
dbutils.widgets.text("code_path", "")
dbutils.widgets.text("reference_date", "")
dbutils.widgets.text("seed", "")
dbutils.widgets.text("transactions_per_day", "")
dbutils.widgets.text("history_start", "")
dbutils.widgets.text("job_id", "")
dbutils.widgets.text("job_run_id", "")

task_name = dbutils.widgets.get("task_name")
catalog = dbutils.widgets.get("catalog")
code_path = dbutils.widgets.get("code_path")
reference_date = dbutils.widgets.get("reference_date")
seed = dbutils.widgets.get("seed")
transactions_per_day = dbutils.widgets.get("transactions_per_day")
history_start = dbutils.widgets.get("history_start")
job_id = dbutils.widgets.get("job_id")
job_run_id = dbutils.widgets.get("job_run_id")

# COMMAND ----------

assert code_path, "parâmetro 'code_path' não informado"
if code_path not in sys.path:
    sys.path.insert(0, code_path)

from recon.runner import run_task

# COMMAND ----------

run_task(
    spark,
    task_name=task_name,
    catalog=catalog,
    reference_date=reference_date,
    seed=seed,
    transactions_per_day=transactions_per_day,
    history_start=history_start,
    job_id=job_id,
    job_run_id=job_run_id,
)
