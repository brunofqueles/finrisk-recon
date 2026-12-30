"""Gera a Gold mínima de uma data de referência (RECON-39).

Lê as views `_current` da Silver do S1, do S2, do S3 e do S4, calcula o valor esperado e o status
(`CONCILIADO` ou `PENDENTE_LIQUIDACAO`) de cada item e de cada pagamento e grava as duas tabelas
por `MERGE` (ADR-0003): insere o item novo e só atualiza a linha cujo `result_hash` mudou. Rodar
de novo com os mesmos dados não altera nenhuma linha (RN-11).

Se houver qualquer caso que a F5 não classifica (atraso, divergência, órfão, cancelamento,
crédito), a tarefa para com a lista dos motivos e não grava nada. As datas devem rodar em ordem,
sem pular dia útil: um dia útil sem S2 e S3 faz os itens passarem do prazo.

A data de referência vem do parâmetro do job, nunca de `current_date()` (ADR-0003, regra comum
1). A Gold lê só os registros da Silver com data de referência até ela.

Devolve o que mediu de cada tabela (`TableMeasure`, RECON-58). A avaliação dos itens e dos
pagamentos é uma só e serve às duas tabelas, então o tempo dela entra na duração da primeira
(`item_reconciliation`).
"""

import time
from datetime import date

from recon.pipeline import ddl, gold
from recon.pipeline.executions_model import TableMeasure, elapsed_ms
from recon.pipeline.gold_model import (
    ITEM_COLUMNS,
    ITEM_KEY,
    ITEM_TABLE,
    PAYMENT_COLUMNS,
    PAYMENT_KEY,
    PAYMENT_TABLE,
)


def _parse_reference_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"reference_date inválido (esperado AAAA-MM-DD): {text!r}") from exc


def run(spark, context) -> dict[str | None, TableMeasure]:
    catalog = context.catalog
    reference_date = _parse_reference_date(context.reference_date)
    print(f"Data de referência: {reference_date}")
    for statement in ddl.build_gold_statements(catalog):
        print(statement)
        spark.sql(statement)

    started = time.monotonic()
    evaluation = gold.evaluate(gold.read_inputs(spark, catalog, reference_date), reference_date)
    gold.check_handled(evaluation)

    targets = (
        (ITEM_TABLE, evaluation.items, ITEM_COLUMNS, ITEM_KEY),
        (PAYMENT_TABLE, evaluation.payments, PAYMENT_COLUMNS, PAYMENT_KEY),
    )
    measures = {}
    for name, frame, columns, keys in targets:
        table = f"{catalog}.gold.{name}"
        source = frame.select(*[column for column, _ in columns])
        by_status = gold.status_counts(source)
        result = gold.merge_into(spark, table, source, keys)
        evaluated = sum(by_status.values())
        measures[f"gold.{name}"] = TableMeasure(
            duration_ms=elapsed_ms(started),
            rows_read=evaluated,
            rows_written=result["inserted"] + result["updated"],
        )
        started = time.monotonic()
        print(f"{name}: {evaluated} avaliado(s) {dict(sorted(by_status.items()))}")
        print(f"{name}: {result['inserted']} inserido(s), {result['updated']} atualizado(s)")

    return measures
