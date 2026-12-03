"""Gera as fontes de débito nos Volumes do `landing` (RECON-35).

Tudo é função pura de (semente, data), então rodar de novo para a mesma data e a mesma semente
reescreve os mesmos arquivos com o mesmo conteúdo. A data de referência vem do parâmetro do job,
nunca de `current_date()` (ADR-0003, regra comum 1).
"""

from datetime import date
from pathlib import Path

from recon.generator import files
from recon.generator.business_calendar import calendar_days
from recon.generator.merchants import make_contracts, make_merchants

VOLUMES_ROOT = Path("/Volumes")
DEFAULT_MERCHANT_COUNT = 200
S4_VOLUME = "s4_cadastros"


def _parse_date(name: str, text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{name} inválido (esperado AAAA-MM-DD): {text!r}") from exc


def _parse_positive_int(name: str, text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise ValueError(f"{name} inválido (esperado inteiro): {text!r}") from exc
    if value <= 0:
        raise ValueError(f"{name} deve ser positivo: {text!r}")
    return value


def write_file(volumes_root: Path, catalog: str, volume: str, file_name: str, content: str) -> Path:
    path = volumes_root / catalog / "landing" / volume / file_name
    path.write_text(content, encoding="utf-8", newline="\n")
    return path


def generate(
    catalog: str,
    reference_date: str,
    seed: str,
    transactions_per_day: str,
    history_start: str,
    volumes_root: Path = VOLUMES_ROOT,
    merchant_count: int = DEFAULT_MERCHANT_COUNT,
) -> list[Path]:
    day = _parse_date("reference_date", reference_date)
    start = _parse_date("history_start", history_start)
    seed_number = _parse_positive_int("seed", seed)
    _parse_positive_int("transactions_per_day", transactions_per_day)
    if day < start:
        raise ValueError(f"reference_date {day} é anterior a history_start {start}")

    merchants = make_merchants(seed_number, merchant_count, start)
    contracts = make_contracts(seed_number, merchants)
    s4_files = {
        "merchants": files.render_s4_merchants(merchants),
        "contracts": files.render_s4_contracts(contracts),
        "calendar": files.render_s4_calendar(calendar_days()),
    }
    return [
        write_file(volumes_root, catalog, S4_VOLUME, files.s4_file_name(entity, start), content)
        for entity, content in s4_files.items()
    ]


def run(spark, context) -> None:
    written = generate(
        catalog=context.catalog,
        reference_date=context.reference_date,
        seed=context.seed,
        transactions_per_day=context.transactions_per_day,
        history_start=context.history_start,
    )
    for path in written:
        print(f"gravado: {path}")
