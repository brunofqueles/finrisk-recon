"""Lojistas e contratos comerciais do S4, na carga inicial (RECON-35) [PREMISSA]."""

import random
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from recon.generator.business_calendar import BUSINESS

PRODUCT_DEBIT = "DEBIT"
BRANDS = ("VISA", "MASTERCARD", "ELO")
BRAND_WEIGHTS = (50, 35, 15)

# MDR de débito sorteado entre 0,79% e 1,99%, em pontos-base (1 ponto-base = 0,01%).
_MDR_MIN_BP = 79
_MDR_MAX_BP = 199
_MDR_SCALE = Decimal("0.000001")

_BUSINESS_TYPES = (
    "Padaria",
    "Mercado",
    "Farmácia",
    "Papelaria",
    "Restaurante",
    "Livraria",
    "Pet Shop",
    "Oficina",
    "Loja de Roupas",
    "Cafeteria",
)
_FAMILY_NAMES = (
    "Silva",
    "Souza",
    "Oliveira",
    "Santos",
    "Lima",
    "Pereira",
    "Costa",
    "Ribeiro",
    "Almeida",
    "Carvalho",
)


@dataclass(frozen=True)
class Merchant:
    merchant_id: str
    merchant_name: str
    status: str
    effective_from: date


@dataclass(frozen=True)
class Contract:
    merchant_id: str
    product: str
    brand: str
    installments_from: int
    installments_to: int
    mdr_rate: Decimal
    first_settlement_days: int
    installment_interval_days: int | None
    day_count: str
    effective_from: date


def make_merchants(seed: int, count: int, effective_from: date) -> list[Merchant]:
    rng = random.Random(f"{seed}:merchants")
    return [
        Merchant(
            merchant_id=f"M{number:06d}",
            merchant_name=f"{rng.choice(_BUSINESS_TYPES)} {rng.choice(_FAMILY_NAMES)} {number}",
            status="ACTIVE",
            effective_from=effective_from,
        )
        for number in range(1, count + 1)
    ]


def make_contracts(seed: int, merchants: list[Merchant]) -> list[Contract]:
    """Um contrato de débito por lojista e bandeira: 1 parcela, D+1 útil (RN-03)."""
    rng = random.Random(f"{seed}:contracts")
    contracts = []
    for merchant in merchants:
        for brand in BRANDS:
            mdr_rate = (Decimal(rng.randint(_MDR_MIN_BP, _MDR_MAX_BP)) / Decimal(10000)).quantize(
                _MDR_SCALE
            )
            contracts.append(
                Contract(
                    merchant_id=merchant.merchant_id,
                    product=PRODUCT_DEBIT,
                    brand=brand,
                    installments_from=1,
                    installments_to=1,
                    mdr_rate=mdr_rate,
                    first_settlement_days=1,
                    installment_interval_days=None,
                    day_count=BUSINESS,
                    effective_from=merchant.effective_from,
                )
            )
    return contracts
