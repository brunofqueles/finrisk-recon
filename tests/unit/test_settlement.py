"""Testes dos itens do S2 e dos créditos do S3: arredondamento, agrupamento e janela de capturas."""

from datetime import date
from decimal import Decimal

from recon.generator.merchants import make_contracts, make_merchants
from recon.generator.settlement import build_credits, build_items, fee_amount, payment_id

START = date(2026, 12, 1)
MERCHANTS = make_merchants(42, 50, START)
CONTRACTS = make_contracts(42, MERCHANTS)


def items_for(day, per_day=400):
    return build_items(42, day, START, per_day, MERCHANTS, CONTRACTS)


def test_fee_rounds_half_up_at_the_half_cent_tie():
    # 12,50 x 1,00% = 0,125: half-up dá 0,13 (o round() do Python, half-even, daria 0,12)
    assert fee_amount(Decimal("12.50"), Decimal("0.010000")) == Decimal("0.13")
    assert fee_amount(Decimal("12.49"), Decimal("0.010000")) == Decimal("0.12")
    assert fee_amount(Decimal("5.00"), Decimal("0.019900")) == Decimal("0.10")


def test_payment_id_has_the_payment_date_and_the_merchant():
    assert payment_id(date(2026, 12, 2), "M000007") == "PAY-20261202-M000007"


def test_first_day_of_history_has_no_items():
    assert items_for(START) == []
    assert build_credits(START, []) == []


def test_monday_settles_the_friday_saturday_and_sunday_captures():
    # sexta 04/12, sábado 05/12 e domingo 06/12 liquidam na segunda 07/12
    monday = items_for(date(2026, 12, 7))
    nsu_days = {item.nsu[:6] for item in monday}

    assert nsu_days == {"261204", "261205", "261206"}


def test_a_regular_day_settles_only_the_previous_day():
    assert {item.nsu[:6] for item in items_for(date(2026, 12, 3))} == {"261202"}


def test_one_payment_per_merchant_with_all_its_items():
    items = items_for(date(2026, 12, 7))
    credits = build_credits(date(2026, 12, 7), items)

    assert {i.payment_id for i in items} == {c.payment_reference for c in credits}
    assert len({c.bank_entry_id for c in credits}) == len(credits)
    assert all(i.payment_id == f"PAY-20261207-{i.merchant_id}" for i in items)
    assert [c.bank_entry_id for c in credits][:2] == ["BE-20261207-000001", "BE-20261207-000002"]


def test_net_is_gross_minus_fee_with_two_decimals():
    for item in items_for(date(2026, 12, 3)):
        assert item.net_amount == item.gross_amount - item.fee_amount
        assert item.net_amount.as_tuple().exponent == -2
