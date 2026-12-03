"""Nomes e conteúdo dos arquivos das fontes, no layout da premissa da F1 (RECON-35).

UTF-8 sem BOM, fim de linha LF, separador `;`, ponto decimal, datas `AAAA-MM-DD`, booleanos
`true` e `false`. O layout é premissa de laboratório; os contratos de dados (G1) o formalizam.
"""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from recon.generator.business_calendar import CalendarDay
from recon.generator.merchants import Contract, Merchant

SEPARATOR = ";"


def format_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def csv_line(values: Iterable) -> str:
    cells = [format_value(value) for value in values]
    for cell in cells:
        if SEPARATOR in cell or "\n" in cell or "\r" in cell:
            raise ValueError(f"valor com separador ou quebra de linha: {cell!r}")
    return SEPARATOR.join(cells)


def render_lines(lines: Iterable[str]) -> str:
    return "".join(f"{line}\n" for line in lines)


def s4_file_name(entity: str, day: date) -> str:
    """`s4_<entidade>_<AAAAMMDD>_000001.csv`: carga única, com a data de início do histórico."""
    return f"s4_{entity}_{day:%Y%m%d}_000001.csv"


def render_s4_merchants(merchants: Iterable[Merchant]) -> str:
    lines = [csv_line(("merchant_id", "merchant_name", "status", "effective_from"))]
    lines += [
        csv_line((m.merchant_id, m.merchant_name, m.status, m.effective_from)) for m in merchants
    ]
    return render_lines(lines)


def render_s4_contracts(contracts: Iterable[Contract]) -> str:
    lines = [
        csv_line(
            (
                "merchant_id",
                "product",
                "brand",
                "installments_from",
                "installments_to",
                "mdr_rate",
                "first_settlement_days",
                "installment_interval_days",
                "day_count",
                "effective_from",
            )
        )
    ]
    lines += [
        csv_line(
            (
                c.merchant_id,
                c.product,
                c.brand,
                c.installments_from,
                c.installments_to,
                c.mdr_rate,
                c.first_settlement_days,
                c.installment_interval_days,
                c.day_count,
                c.effective_from,
            )
        )
        for c in contracts
    ]
    return render_lines(lines)


def render_s4_calendar(days: Iterable[CalendarDay]) -> str:
    lines = [csv_line(("calendar_date", "is_business_day", "holiday_name"))]
    lines += [csv_line((d.calendar_date, d.is_business_day, d.holiday_name)) for d in days]
    return render_lines(lines)
