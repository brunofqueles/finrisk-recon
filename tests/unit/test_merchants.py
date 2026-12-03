"""Testes dos lojistas e contratos do S4: determinismo, formato e faixas."""

from datetime import date
from decimal import Decimal

from recon.generator.merchants import BRANDS, make_contracts, make_merchants

START = date(2026, 12, 1)


def test_merchants_are_deterministic_for_the_same_seed():
    assert make_merchants(42, 50, START) == make_merchants(42, 50, START)


def test_a_different_seed_changes_the_merchants():
    assert make_merchants(42, 50, START) != make_merchants(43, 50, START)


def test_merchant_ids_are_unique_and_sequential():
    merchants = make_merchants(42, 200, START)

    assert [m.merchant_id for m in merchants][:2] == ["M000001", "M000002"]
    assert len({m.merchant_id for m in merchants}) == 200
    assert {m.status for m in merchants} == {"ACTIVE"}
    assert all(m.effective_from == START for m in merchants)


def test_one_debit_contract_per_merchant_and_brand():
    merchants = make_merchants(42, 20, START)

    contracts = make_contracts(42, merchants)

    assert len(contracts) == 20 * len(BRANDS)
    assert {(c.merchant_id, c.brand) for c in contracts} == {
        (m.merchant_id, brand) for m in merchants for brand in BRANDS
    }
    for c in contracts:
        assert c.product == "DEBIT"
        assert (c.installments_from, c.installments_to) == (1, 1)
        assert (c.first_settlement_days, c.installment_interval_days) == (1, None)
        assert c.day_count == "BUSINESS"
        assert c.effective_from == START


def test_mdr_is_inside_the_range_with_six_decimals():
    contracts = make_contracts(42, make_merchants(42, 200, START))

    for c in contracts:
        assert Decimal("0.0079") <= c.mdr_rate <= Decimal("0.0199")
        assert c.mdr_rate.as_tuple().exponent == -6
    assert make_contracts(42, make_merchants(42, 200, START)) == contracts
