"""Dados de teste da Gold mínima, compartilhados por `test_gold.py` e `test_build_gold.py`.

Linhas já no formato das views `_current` da Silver (uma por grão), sem Spark: quem usa monta os
DataFrames. As chaves e os valores seguem o gerador (D+1 útil, MDR de 1%).
"""

import hashlib
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from recon.generator.business_calendar import BUSINESS, calendar_days
from recon.generator.merchants import make_contracts, make_merchants
from recon.generator.settlement import build_credits, build_items
from recon.generator.transactions import make_transactions

EVENT_SCHEMA = (
    "transaction_key string, merchant_id string, event_type string, event_seq int, "
    "event_time timestamp, amount decimal(18,2), product string, brand string, "
    "installments int, reference_date date"
)
CONTRACT_SCHEMA = (
    "merchant_id string, product string, brand string, installments_from int, "
    "installments_to int, mdr_rate decimal(9,6), first_settlement_days int, day_count string, "
    "effective_from date, effective_to date"
)
S2_SCHEMA = (
    "record_type string, transaction_key string, installment_number int, payment_id string, "
    "merchant_id string, gross_amount decimal(18,2), fee_amount decimal(18,2), "
    "net_amount decimal(18,2), payment_date date, payment_status string, reference_date date"
)
S3_SCHEMA = "payment_reference string, amount decimal(18,2), entry_date date, reference_date date"
CALENDAR_SCHEMA = "calendar_date date, is_business_day boolean"


def key_of(nsu: str) -> str:
    return hashlib.sha256(f"M1|{nsu}|AUTH".encode()).hexdigest()


def event(nsu, day, event_type="CAPTURED", amount="100.00", seq=1, product="DEBIT", n=1):
    moment = datetime(day.year, day.month, day.day, 10, 0, tzinfo=UTC)
    return (
        key_of(nsu), "M1", event_type, seq, moment, Decimal(amount), product, "VISA", n, day,
    )  # fmt: skip


def contract(mdr="0.010000", start=date(2026, 1, 1), end=None, days=1, day_count=BUSINESS):
    return ("M1", "DEBIT", "VISA", 1, 1, Decimal(mdr), days, day_count, start, end)


def payment_of(day, merchant="M1"):
    return f"PAY-{day:%Y%m%d}-{merchant}"


def s2_line(nsu, day, gross="100.00", fee="1.00", net="99.00", record_type="I", payment=None):
    payment = payment or payment_of(day)
    key = key_of(nsu) if record_type == "I" else None
    number = 1 if record_type == "I" else None
    return (
        record_type, key, number, payment, "M1", Decimal(gross), Decimal(fee), Decimal(net), day,
        "PAID", day,
    )  # fmt: skip


def s3_entry(payment, amount, day):
    return (payment, Decimal(amount), day, day)


def calendar_rows():
    return [(d.calendar_date, d.is_business_day) for d in calendar_days()]


CAPTURED_ON_TUESDAY = date(2026, 12, 1)
PAID_ON_WEDNESDAY = date(2026, 12, 2)


def silver_tables(events=(), contracts=None, s2=(), s3=()):
    """Nome da tabela na Silver, esquema e linhas, para gravar com `saveAsTable`."""
    return {
        "s1_events_current": (EVENT_SCHEMA, list(events)),
        "s4_contracts_effective": (CONTRACT_SCHEMA, contracts or [contract()]),
        "s4_calendar_current": (CALENDAR_SCHEMA, calendar_rows()),
        "s2_settlement_lines_current": (S2_SCHEMA, list(s2)),
        "s3_bank_entries_current": (S3_SCHEMA, list(s3)),
    }


def generator_rows(capture_days, payment_days, seed=11, merchants=6, per_day=150):
    """Linhas da Silver montadas com o gerador, sem Spark.

    S1: autorização e captura de cada transação; S2 e S3: o que o gerador liquida em cada data de
    pagamento; contratos de 1 parcela, D+1 útil. A chave da transação é a mesma nas três fontes.
    """
    first_day = capture_days[0]
    merchant_list = make_merchants(seed, merchants, first_day - timedelta(days=60))
    contracts = make_contracts(seed, merchant_list)

    def transaction_key(merchant_id, nsu, authorization_code):
        text = f"{merchant_id}|{nsu}|{authorization_code}"
        return hashlib.sha256(text.encode()).hexdigest()

    events = []
    for day in capture_days:
        for tx in make_transactions(seed, day, merchant_list, per_day):
            key = transaction_key(tx.merchant_id, tx.nsu, tx.authorization_code)
            for kind, moment in (("AUTHORIZED", tx.authorized_at), ("CAPTURED", tx.captured_at)):
                events.append(
                    (key, tx.merchant_id, kind, 1, moment, tx.amount, "DEBIT", tx.brand, 1, day)
                )  # fmt: skip
    s2, s3 = [], []
    for day in payment_days:
        items = build_items(seed, day, first_day, per_day, merchant_list, contracts)
        for item in items:
            key = transaction_key(item.merchant_id, item.nsu, item.authorization_code)
            s2.append(
                ("I", key, 1, item.payment_id, item.merchant_id, item.gross_amount, item.fee_amount,
                 item.net_amount, day, "PAID", day)
            )  # fmt: skip
        s3.extend(
            (c.payment_reference, c.amount, c.entry_date, c.entry_date)
            for c in build_credits(day, items)
        )
    contract_rows = [
        (c.merchant_id, c.product, c.brand, c.installments_from, c.installments_to, c.mdr_rate,
         c.first_settlement_days, c.day_count, c.effective_from, None)
        for c in contracts
    ]  # fmt: skip
    return {"events": events, "contracts": contract_rows, "s2": s2, "s3": s3}
