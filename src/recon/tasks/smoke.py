"""Prova que o código do projeto chegou ao job e que os parâmetros chegaram à tarefa.

Imprime de onde `recon` foi importado e o que o notebook de entrada recebeu. Não grava nada.
Fica no repositório como diagnóstico para os outros ambientes (promoção, P1).
"""

import sys

import recon


def run(spark, context) -> None:
    print(f"recon importado de: {recon.__file__}")
    print(f"python: {sys.version.split()[0]}")
    print(f"spark: {spark.version}")
    print(f"catalog: {context.catalog!r}")
    print(f"reference_date: {context.reference_date!r}")
    print(f"seed: {context.seed!r}")
    print(f"transactions_per_day: {context.transactions_per_day!r}")
    print(f"history_start: {context.history_start!r}")
