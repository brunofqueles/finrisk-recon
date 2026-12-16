"""Dados de teste da Gold mínima, compartilhados por `test_gold.py` e `test_build_gold.py`.

Linhas já no formato das views `_current` da Silver (uma por grão), sem Spark: quem usa monta os
DataFrames. As chaves e os valores seguem o gerador (D+1 útil, MDR de 1%).
"""

import hashlib
from datetime import UTC, date, datetime
from decimal import Decimal

from recon.generator.business_calendar import BUSINESS, calendar_days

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
