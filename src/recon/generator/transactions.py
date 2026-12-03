"""Transações de débito de um dia, função pura de (semente, data) [PREMISSA].

Cada transação é autorizada num instante do dia e capturada de 1 a 10 segundos depois. O instante
de autorização vai de 00:00:00 a 23:59:49 UTC, então a captura nunca passa para o dia seguinte.
Os parâmetros da distribuição de valores são escolha do laboratório, sem fonte externa.
"""

import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from recon.generator.merchants import BRAND_WEIGHTS, BRANDS, Merchant

MAX_AUTHORIZATION_SECOND = 86389
CAPTURE_DELAY_SECONDS = (1, 10)

# Valor lognormal (mediana de R$ 60, ln 60 = 4,09), limitado a R$ 5,00 e R$ 5.000,00, em centavos.
_AMOUNT_MU = 4.1
_AMOUNT_SIGMA = 1.1
_MIN_CENTS = 500
_MAX_CENTS = 500_000


@dataclass(frozen=True)
class Transaction:
    merchant_id: str
    nsu: str
    authorization_code: str
    brand: str
    amount: Decimal
    authorized_at: datetime
    captured_at: datetime


def _amount(rng: random.Random) -> Decimal:
    cents = round(rng.lognormvariate(_AMOUNT_MU, _AMOUNT_SIGMA) * 100)
    return Decimal(min(max(cents, _MIN_CENTS), _MAX_CENTS)).scaleb(-2)


def make_transactions(
    seed: int, day: date, merchants: list[Merchant], count: int
) -> list[Transaction]:
    """`count` transações do dia `day`, em ordem de autorização.

    O NSU tem 12 dígitos, `AAMMDD` e um contador de 6 dígitos por lojista e dia, na ordem de
    autorização, então é único por lojista (o ano tem 2 dígitos: vale para 2026 e 2027).
    """
    rng = random.Random(f"{seed}:transactions:{day.isoformat()}")
    midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)
    drafts = []
    for index in range(count):
        second = rng.randint(0, MAX_AUTHORIZATION_SECOND)
        merchant = merchants[rng.randrange(len(merchants))]
        brand = rng.choices(BRANDS, weights=BRAND_WEIGHTS)[0]
        amount = _amount(rng)
        authorization_code = f"{rng.randint(0, 999_999):06d}"
        delay = rng.randint(*CAPTURE_DELAY_SECONDS)
        drafts.append(
            (second, index, merchant.merchant_id, brand, amount, authorization_code, delay)
        )
    drafts.sort()

    counters: dict[str, int] = {}
    transactions = []
    for second, _, merchant_id, brand, amount, authorization_code, delay in drafts:
        counters[merchant_id] = counters.get(merchant_id, 0) + 1
        authorized_at = midnight + timedelta(seconds=second)
        transactions.append(
            Transaction(
                merchant_id=merchant_id,
                nsu=f"{day:%y%m%d}{counters[merchant_id]:06d}",
                authorization_code=authorization_code,
                brand=brand,
                amount=amount,
                authorized_at=authorized_at,
                captured_at=authorized_at + timedelta(seconds=delay),
            )
        )
    return transactions
