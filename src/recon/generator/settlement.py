"""Pagamentos da adquirente (S2) e créditos do banco (S3) de uma data de pagamento [PREMISSA].

Um item do S2 é uma transação capturada em dia anterior cuja data de liquidação (RN-03, pelo
contrato do lojista) é a data de referência. Os itens de um lojista na mesma data formam um
pagamento (`PAY-AAAAMMDD-<lojista>`), e o banco credita cada pagamento uma vez, no valor líquido.
Agrupar por lojista e data é escolha do laboratório: nenhuma fonte confirma como as adquirentes
agrupam.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from recon.generator.business_calendar import settlement_date
from recon.generator.merchants import PRODUCT_DEBIT, Contract, Merchant
from recon.generator.transactions import make_transactions

PAYMENT_STATUS_PAID = "PAID"
_CENTS = Decimal("0.01")


@dataclass(frozen=True)
class SettlementItem:
    payment_id: str
    merchant_id: str
    nsu: str
    authorization_code: str
    installment_number: int
    gross_amount: Decimal
    fee_amount: Decimal
    net_amount: Decimal
    payment_date: date


@dataclass(frozen=True)
class Credit:
    bank_entry_id: str
    entry_date: date
    amount: Decimal
    payment_reference: str
    description: str


def payment_id(payment_date: date, merchant_id: str) -> str:
    return f"PAY-{payment_date:%Y%m%d}-{merchant_id}"


def fee_amount(gross: Decimal, mdr_rate: Decimal) -> Decimal:
    """Taxa em valor: MDR contratado vezes o bruto, arredondado para o centavo (RN-02)."""
    return (gross * mdr_rate).quantize(_CENTS, rounding=ROUND_HALF_UP)


def _lookback_days(contracts: list[Contract]) -> int:
    """Quantos dias para trás procurar capturas que liquidam na data de referência.

    Dobra o prazo do contrato e soma 10 dias de folga para fins de semana e feriados seguidos.
    """
    return 2 * max(c.first_settlement_days for c in contracts) + 10


def build_items(
    seed: int,
    payment_date: date,
    history_start: date,
    transactions_per_day: int,
    merchants: list[Merchant],
    contracts: list[Contract],
) -> list[SettlementItem]:
    """Itens do S2 da data `payment_date`, em ordem de lojista e NSU.

    Só existem capturas a partir de `history_start`: na primeira data do histórico não há
    captura anterior, e o arquivo sai sem itens.
    """
    contract_by_key = {(c.merchant_id, c.product, c.brand): c for c in contracts}
    first_day = max(history_start, payment_date - timedelta(days=_lookback_days(contracts)))
    items = []
    capture_day = first_day
    while capture_day < payment_date:
        for tx in make_transactions(seed, capture_day, merchants, transactions_per_day):
            contract = contract_by_key[(tx.merchant_id, PRODUCT_DEBIT, tx.brand)]
            settles_on = settlement_date(
                capture_day, contract.first_settlement_days, contract.day_count
            )
            if settles_on != payment_date:
                continue
            fee = fee_amount(tx.amount, contract.mdr_rate)
            items.append(
                SettlementItem(
                    payment_id=payment_id(payment_date, tx.merchant_id),
                    merchant_id=tx.merchant_id,
                    nsu=tx.nsu,
                    authorization_code=tx.authorization_code,
                    installment_number=1,
                    gross_amount=tx.amount,
                    fee_amount=fee,
                    net_amount=tx.amount - fee,
                    payment_date=payment_date,
                )
            )
        capture_day += timedelta(days=1)
    items.sort(key=lambda item: (item.merchant_id, item.nsu, item.authorization_code))
    return items


def build_credits(payment_date: date, items: list[SettlementItem]) -> list[Credit]:
    """Um crédito por pagamento, no valor líquido, em ordem de lojista."""
    totals: dict[str, tuple[str, Decimal]] = {}
    for item in items:
        _, total = totals.get(item.payment_id, (item.merchant_id, Decimal("0.00")))
        totals[item.payment_id] = (item.merchant_id, total + item.net_amount)
    return [
        Credit(
            bank_entry_id=f"BE-{payment_date:%Y%m%d}-{number:06d}",
            entry_date=payment_date,
            amount=total,
            payment_reference=reference,
            description=f"CREDITO ADQUIRENTE {merchant_id}",
        )
        for number, (reference, (merchant_id, total)) in enumerate(totals.items(), start=1)
    ]
