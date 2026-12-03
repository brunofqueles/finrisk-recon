"""Nomes e conteúdo dos arquivos das fontes, no layout da premissa da F1 (RECON-35).

UTF-8 sem BOM, fim de linha LF, separador `;`, ponto decimal, datas `AAAA-MM-DD`, booleanos
`true` e `false`. O layout é premissa de laboratório; os contratos de dados (G1) o formalizam.
"""

import json
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal

from recon.generator.business_calendar import CalendarDay
from recon.generator.merchants import PRODUCT_DEBIT, Contract, Merchant
from recon.generator.settlement import PAYMENT_STATUS_PAID, Credit, SettlementItem
from recon.generator.transactions import Transaction

SEPARATOR = ";"
S1_FILES_PER_DAY = 24
EVENT_AUTHORIZED = "AUTHORIZED"
EVENT_CAPTURED = "CAPTURED"


def format_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")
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


def s1_file_name(day: date, sequence: int) -> str:
    return f"s1_{day:%Y%m%d}_{sequence:06d}.json"


def s2_file_name(day: date) -> str:
    return f"s2_{day:%Y%m%d}_000001.csv"


def s3_file_name(day: date) -> str:
    return f"s3_{day:%Y%m%d}_000001.csv"


def _s1_events(transactions: Iterable[Transaction]) -> list[tuple[datetime, int, Transaction, str]]:
    events = []
    for tx in transactions:
        events.append((tx.authorized_at, 0, tx, EVENT_AUTHORIZED))
        events.append((tx.captured_at, 1, tx, EVENT_CAPTURED))
    events.sort(key=lambda e: (e[0], e[1], e[2].merchant_id, e[2].nsu))
    return events


def render_s1_files(day: date, transactions: Iterable[Transaction]) -> list[str]:
    """Os 24 arquivos do dia, um por hora UTC do evento (índice 0 a 23), em JSON Lines.

    Cada transação vira dois eventos, AUTHORIZED e CAPTURED, cada um no arquivo da sua hora.
    O valor vai como texto, para não passar por ponto flutuante.
    """
    lines_by_hour: list[list[str]] = [[] for _ in range(S1_FILES_PER_DAY)]
    for number, (event_time, _, tx, event_type) in enumerate(_s1_events(transactions), start=1):
        record = {
            "event_id": f"EVT-{day:%Y%m%d}-{number:07d}",
            "merchant_id": tx.merchant_id,
            "nsu": tx.nsu,
            "authorization_code": tx.authorization_code,
            "event_type": event_type,
            "event_seq": 1,
            "event_time": format_value(event_time),
            "amount": format_value(tx.amount),
            "product": PRODUCT_DEBIT,
            "brand": tx.brand,
            "installments": 1,
        }
        lines_by_hour[event_time.hour].append(
            json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        )
    return [render_lines(lines) for lines in lines_by_hour]


def render_s2(day: date, items: list[SettlementItem]) -> str:
    """Cabeçalho `H`, itens `I` e rodapé `T` com a contagem e o total líquido."""
    lines = [csv_line(("H", day, 1))]
    lines += [
        csv_line(
            (
                "I",
                item.payment_id,
                item.merchant_id,
                item.nsu,
                item.authorization_code,
                item.installment_number,
                None,
                None,
                item.gross_amount,
                item.fee_amount,
                item.net_amount,
                item.payment_date,
                PAYMENT_STATUS_PAID,
                False,
            )
        )
        for item in items
    ]
    total = sum((item.net_amount for item in items), Decimal("0.00"))
    lines.append(csv_line(("T", len(items), total)))
    return render_lines(lines)


def render_s3(day: date, credits: list[Credit]) -> str:
    """Cabeçalho `H`, lançamentos `E` e rodapé `T` com a contagem e o total creditado."""
    lines = [csv_line(("H", day, 1))]
    lines += [
        csv_line(
            (
                "E",
                credit.bank_entry_id,
                credit.entry_date,
                credit.amount,
                credit.payment_reference,
                credit.description,
            )
        )
        for credit in credits
    ]
    total = sum((credit.amount for credit in credits), Decimal("0.00"))
    lines.append(csv_line(("T", len(credits), total)))
    return render_lines(lines)
