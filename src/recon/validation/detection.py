"""Recall e precisão da detecção, por tipo de falha, contra a `ground_truth` (RECON-42).

O motor de conciliação nunca lê a `ground_truth` (Charter, seção 8); só esta validação a usa, para
medir o critério de aceite 2: o motor detecta ao menos 99% das falhas injetadas de cada tipo. O
módulo é Python puro (sem Spark): recebe linhas como dicionários e devolve o relatório, então os
mesmos números saem no CI, com falhas de mentira, e no `dev`, com a tabela real (`load_inputs`).

Como uma falha é achada na Gold (o nível vem das chaves da `injected_failures`):

- com `transaction_key` e `installment_number`, o alvo é o item: vale se a linha da
  `item_reconciliation` tem o `status` e o `break_point` esperados (nulo vale como nulo);
- só com `payment_id`, o alvo é o pagamento: vale se a linha da `payment_reconciliation` tem o
  `status` esperado. A tabela não tem `break_point`: o do pagamento é sempre `S3_PAYMENT`;
- falha com alvo que a Gold não consegue representar (sem chave, item sem parcela, item com
  ponto de quebra `S3_PAYMENT`, pagamento com outro ponto) é inválida e conta como não detectada,
  com o motivo listado, para o gabarito não esconder erro de quem o preenche.

Recall do tipo: falhas detectadas sobre falhas injetadas do tipo. Precisão do tipo: entre as
linhas da Gold sinalizadas (status fora de `CONCILIADO` e `PENDENTE_LIQUIDACAO`) com o formato de
status do tipo, a parte que corresponde a uma falha injetada. Uma linha sinalizada sem falha que
a explique é falso positivo de todos os tipos que têm aquele formato; se nenhum tipo tem aquele
formato, ela fica em `unattributed_flags`. Itens com ponto de quebra `S3_PAYMENT` não entram na
precisão: herdam o resultado do pagamento (decisão 1.5 do modelo), que é a unidade ali.

Limites: o limite de 99% vale para o recall (critério 2); a precisão só reprova se
`precision_limit` for informado. Nenhuma falha injetada dá `SEM_DADOS`, nunca `APROVADO`. A
diferença de valor (`expected_difference_amount`) não é conferida: o sinal e o nível em que ela
fica registrada na Gold ainda não foram definidos para cada cenário.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, NamedTuple

from recon.pipeline.gold_model import CONCILIADO, ITEM_TABLE, PAYMENT_TABLE, PENDENTE_LIQUIDACAO

Row = Mapping[str, Any]

# Critério de aceite 2 do Charter: ao menos 99% das falhas injetadas de cada tipo.
DEFAULT_RECALL_LIMIT = Decimal("0.99")

# Status sem divergência: uma linha da Gold com um deles não conta como "sinalizada".
UNFLAGGED_STATUSES = (CONCILIADO, PENDENTE_LIQUIDACAO)

# Único ponto de quebra que a tabela de pagamentos representa (modelo de dados, seção 6.3).
S3_PAYMENT = "S3_PAYMENT"

ITEM = "ITEM"
PAYMENT = "PAYMENT"

APPROVED = "APROVADO"
FAILED = "REPROVADO"
NO_DATA = "SEM_DADOS"

# Tipo atribuído à falha cujo `failure_type` veio nulo ou vazio.
UNTYPED = "(SEM_TIPO)"

# Motivos de falha inválida (o alvo não pode ser achado na Gold).
NO_TARGET = "SEM_ALVO"
ITEM_WITHOUT_INSTALLMENT = "ITEM_SEM_PARCELA"
ITEM_WITH_S3_BREAK = "ITEM_COM_PONTO_S3_PAYMENT"
PAYMENT_WITHOUT_S3_BREAK = "PAGAMENTO_SEM_PONTO_S3_PAYMENT"

INVALID_DESCRIPTIONS = {
    NO_TARGET: "sem `transaction_key` e sem `payment_id`",
    ITEM_WITHOUT_INSTALLMENT: "tem `transaction_key` mas não tem `installment_number`",
    ITEM_WITH_S3_BREAK: "alvo é um item com ponto de quebra S3_PAYMENT (use o `payment_id`)",
    PAYMENT_WITHOUT_S3_BREAK: "alvo é um pagamento com ponto de quebra diferente de S3_PAYMENT",
}

FAILURE_COLUMNS = (
    "failure_id",
    "failure_type",
    "transaction_key",
    "installment_number",
    "payment_id",
    "expected_status",
    "expected_break_point",
)
ITEM_READ_COLUMNS = ("transaction_key", "installment_number", "status", "break_point")
PAYMENT_READ_COLUMNS = ("payment_id", "status")


@dataclass(frozen=True)
class InvalidFailure:
    """Uma falha do gabarito cujo alvo a Gold não consegue representar."""

    failure_id: Any
    failure_type: str
    reason: str


@dataclass(frozen=True)
class TypeResult:
    """Recall e precisão de um tipo de falha.

    As falhas injetadas se dividem em quatro partes que somam `injected`: `detected`,
    `wrong_classification` (a linha existe, com outro status ou ponto de quebra),
    `missing_in_gold` (não há linha para o alvo) e `invalid` (alvo que a Gold não representa).
    """

    failure_type: str
    injected: int
    detected: int
    wrong_classification: int
    missing_in_gold: int
    invalid: int
    recall: Decimal | None
    flagged_correct: int
    flagged_spurious: int
    precision: Decimal | None
    verdict: str


@dataclass(frozen=True)
class DetectionReport:
    """O resultado da validação: um `TypeResult` por tipo e o veredito geral."""

    types: tuple[TypeResult, ...]
    total_injected: int
    invalid: tuple[InvalidFailure, ...]
    unattributed_flags: int
    recall_limit: Decimal
    precision_limit: Decimal | None
    verdict: str


class DetectionInputs(NamedTuple):
    """As três leituras que a validação precisa, já como linhas de dicionário."""

    failures: list[dict[str, Any]]
    items: list[dict[str, Any]]
    payments: list[dict[str, Any]]


@dataclass
class _Tally:
    injected: int = 0
    detected: int = 0
    wrong: int = 0
    missing: int = 0
    invalid: int = 0
    flagged_correct: int = 0
    flagged_spurious: int = 0


def _check_limit(name: str, value: Decimal) -> None:
    if not Decimal(0) < value <= Decimal(1):
        raise ValueError(f"{name} deve estar entre 0 (exclusive) e 1 (inclusive), veio {value}")


def _index(rows: Iterable[Row], key_columns: tuple[str, ...], name: str) -> dict[Any, Row]:
    """Uma linha por chave: a Gold garante isso (ADR-0003), e repetida a conta ficaria errada."""
    indexed: dict[Any, Row] = {}
    for row in rows:
        key = tuple(row.get(column) for column in key_columns)
        key = key[0] if len(key) == 1 else key
        if key in indexed:
            raise ValueError(f"{name}: a chave {key!r} aparece em mais de uma linha")
        indexed[key] = row
    return indexed


def _locate(failure: Row) -> tuple[tuple[str, Any] | None, str | None]:
    """Devolve (nível, chave) do alvo da falha, ou o motivo de ela ser inválida."""
    transaction_key = failure.get("transaction_key")
    installment = failure.get("installment_number")
    payment_id = failure.get("payment_id")
    break_point = failure.get("expected_break_point")
    if transaction_key is not None:
        if installment is None:
            return None, ITEM_WITHOUT_INSTALLMENT
        if break_point == S3_PAYMENT:
            return None, ITEM_WITH_S3_BREAK
        return (ITEM, (transaction_key, installment)), None
    if payment_id is not None:
        if break_point != S3_PAYMENT:
            return None, PAYMENT_WITHOUT_S3_BREAK
        return (PAYMENT, payment_id), None
    return None, NO_TARGET


def _is_flagged(status: Any) -> bool:
    return status is not None and status not in UNFLAGGED_STATUSES


def _ratio(part: int, whole: int) -> Decimal | None:
    return Decimal(part) / Decimal(whole) if whole else None


def _type_verdict(tally: _Tally, recall_limit: Decimal, precision_limit: Decimal | None) -> str:
    if not tally.injected:
        return NO_DATA
    if Decimal(tally.detected) < recall_limit * tally.injected:
        return FAILED
    flagged = tally.flagged_correct + tally.flagged_spurious
    if precision_limit is not None and flagged:
        if Decimal(tally.flagged_correct) < precision_limit * flagged:
            return FAILED
    return APPROVED


def validate_detection(
    failures: Iterable[Row],
    items: Iterable[Row],
    payments: Iterable[Row],
    *,
    recall_limit: Decimal = DEFAULT_RECALL_LIMIT,
    precision_limit: Decimal | None = None,
) -> DetectionReport:
    """Mede recall e precisão por tipo de falha e dá o veredito contra os limites.

    `failures` são as linhas da `ground_truth.injected_failures`; `items` e `payments`, as da Gold
    (só as colunas de `FAILURE_COLUMNS`, `ITEM_READ_COLUMNS` e `PAYMENT_READ_COLUMNS` são lidas).
    O veredito geral é `SEM_DADOS` sem nenhuma falha injetada, `REPROVADO` se algum tipo
    reprova e `APROVADO` caso contrário.
    """
    _check_limit("recall_limit", recall_limit)
    if precision_limit is not None:
        _check_limit("precision_limit", precision_limit)

    items_by_key = _index(items, ("transaction_key", "installment_number"), "item_reconciliation")
    payments_by_id = _index(payments, ("payment_id",), "payment_reconciliation")

    tallies: dict[str, _Tally] = {}
    invalid: list[InvalidFailure] = []
    # Quais tipos têm falha válida em cada formato (nível, status, ponto de quebra) e quais
    # unidades da Gold foram achadas por falha de qual tipo.
    types_by_shape: dict[tuple[str, Any, Any], set[str]] = {}
    explained: dict[tuple[str, Any], set[str]] = {}

    for failure in failures:
        failure_type = failure.get("failure_type") or UNTYPED
        tally = tallies.setdefault(failure_type, _Tally())
        tally.injected += 1
        target, reason = _locate(failure)
        if target is None:
            tally.invalid += 1
            invalid.append(InvalidFailure(failure.get("failure_id"), failure_type, reason))
            continue
        level, key = target
        status = failure.get("expected_status")
        break_point = failure.get("expected_break_point")
        types_by_shape.setdefault((level, status, break_point), set()).add(failure_type)
        if level == ITEM:
            row = items_by_key.get(key)
            found = row is not None and (row.get("status"), row.get("break_point")) == (
                status,
                break_point,
            )
        else:
            row = payments_by_id.get(key)
            found = row is not None and row.get("status") == status
        if row is None:
            tally.missing += 1
        elif found:
            tally.detected += 1
            explained.setdefault(target, set()).add(failure_type)
        else:
            tally.wrong += 1

    unattributed = 0
    flagged_units = [
        ((ITEM, key), (ITEM, row.get("status"), row.get("break_point")))
        for key, row in items_by_key.items()
        if _is_flagged(row.get("status")) and row.get("break_point") != S3_PAYMENT
    ] + [
        ((PAYMENT, key), (PAYMENT, row.get("status"), S3_PAYMENT))
        for key, row in payments_by_id.items()
        if _is_flagged(row.get("status"))
    ]
    for unit, shape in flagged_units:
        if unit in explained:
            for failure_type in explained[unit]:
                tallies[failure_type].flagged_correct += 1
        elif shape in types_by_shape:
            for failure_type in types_by_shape[shape]:
                tallies[failure_type].flagged_spurious += 1
        else:
            unattributed += 1

    results = tuple(
        TypeResult(
            failure_type=failure_type,
            injected=tally.injected,
            detected=tally.detected,
            wrong_classification=tally.wrong,
            missing_in_gold=tally.missing,
            invalid=tally.invalid,
            recall=_ratio(tally.detected, tally.injected),
            flagged_correct=tally.flagged_correct,
            flagged_spurious=tally.flagged_spurious,
            precision=_ratio(tally.flagged_correct, tally.flagged_correct + tally.flagged_spurious),
            verdict=_type_verdict(tally, recall_limit, precision_limit),
        )
        for failure_type, tally in sorted(tallies.items())
    )
    verdicts = {result.verdict for result in results}
    overall = NO_DATA if not results else FAILED if FAILED in verdicts else APPROVED
    return DetectionReport(
        types=results,
        total_injected=sum(result.injected for result in results),
        invalid=tuple(invalid),
        unattributed_flags=unattributed,
        recall_limit=recall_limit,
        precision_limit=precision_limit,
        verdict=overall,
    )


def _percent(value: Decimal | None) -> str:
    return "-" if value is None else f"{value * 100:.2f}%".replace(".", ",")


def format_report(report: DetectionReport) -> str:
    """O relatório em texto, uma linha por tipo, para o notebook e para a mensagem do teste."""
    limit = f"limite de recall {_percent(report.recall_limit)}"
    if report.precision_limit is not None:
        limit += f", limite de precisão {_percent(report.precision_limit)}"
    lines = [f"Validação da detecção ({limit})", f"Falhas injetadas: {report.total_injected}"]
    if not report.types:
        lines.append("Nenhuma falha injetada na ground_truth: não há o que medir (SEM_DADOS).")
    for result in report.types:
        lines.append(
            f"- {result.failure_type}: injetadas {result.injected}, detectadas {result.detected}, "
            f"recall {_percent(result.recall)}, precisão {_percent(result.precision)} "
            f"({result.flagged_correct} certas, {result.flagged_spurious} sem falha), "
            f"classificação errada {result.wrong_classification}, "
            f"sem linha na Gold {result.missing_in_gold}, inválidas {result.invalid} "
            f"=> {result.verdict}"
        )
    for item in report.invalid:
        lines.append(
            f"  inválida: {item.failure_id} ({item.failure_type}): "
            f"{INVALID_DESCRIPTIONS.get(item.reason, item.reason)}"
        )
    if report.unattributed_flags:
        lines.append(
            f"Linhas sinalizadas na Gold sem tipo no gabarito: {report.unattributed_flags}"
        )
    lines.append(f"Veredito: {report.verdict}")
    return "\n".join(lines)


def load_inputs(spark: Any, catalog: str) -> DetectionInputs:
    """Lê o gabarito e as duas tabelas da Gold do catálogo, só as colunas que a validação usa.

    Traz as linhas para o driver: serve ao volume do `dev` (dezenas de milhares de itens). Para
    volume maior a contagem teria de ir para o Spark.
    """

    def read(table: str, columns: tuple[str, ...]) -> list[dict[str, Any]]:
        return [row.asDict() for row in spark.table(table).select(*columns).collect()]

    return DetectionInputs(
        failures=read(f"{catalog}.ground_truth.injected_failures", FAILURE_COLUMNS),
        items=read(f"{catalog}.gold.{ITEM_TABLE}", ITEM_READ_COLUMNS),
        payments=read(f"{catalog}.gold.{PAYMENT_TABLE}", PAYMENT_READ_COLUMNS),
    )
