"""Calendário de dias úteis do gerador.

Dia não útil é sábado, domingo ou feriado da lista abaixo. A base é o calendário bancário
nacional (Resolução CMN 4.880/2020: não são dias úteis sábados, domingos e feriados de âmbito
nacional) e, para São Paulo capital, dois feriados locais.

Fontes e premissas (RECON-35):
- 2026: os 13 feriados bancários nacionais da Febraban (Carnaval segunda e terça, Sexta-feira
  Santa, Corpus Christi, Tiradentes, Dia do Trabalho, Independência, Aparecida, Finados,
  Consciência Negra, Natal, Confraternização Universal e Proclamação da República).
- [PREMISSA] 2027: a Febraban ainda não publicou a lista. Foi derivada pela mesma regra de 2026
  (datas fixas e datas móveis a partir da Páscoa).
- [PREMISSA] 25/01 (aniversário da cidade de São Paulo) e 09/07 (Revolução Constitucionalista)
  tratados como dias não úteis. As fontes dizem que feriado local fecha agência, mas não dizem
  que uma adquirente deixa de pagar lojista de São Paulo nesses dias. É escolha do laboratório.
- Quarta-feira de Cinzas e 31/12 seguem como dias úteis: o expediente é reduzido, mas há
  compensação entre bancos.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache

CALENDAR_START = date(2026, 1, 1)
CALENDAR_END = date(2027, 12, 31)

_NATIONAL_FIXED_HOLIDAYS = {
    (1, 1): "Confraternização Universal",
    (4, 21): "Tiradentes",
    (5, 1): "Dia do Trabalho",
    (9, 7): "Independência do Brasil",
    (10, 12): "Nossa Senhora Aparecida",
    (11, 2): "Finados",
    (11, 15): "Proclamação da República",
    (11, 20): "Dia da Consciência Negra",
    (12, 25): "Natal",
}

# [PREMISSA] feriados de São Paulo capital tratados como não úteis (ver docstring do módulo).
_SAO_PAULO_FIXED_HOLIDAYS = {
    (1, 25): "Aniversário da cidade de São Paulo (municipal)",
    (7, 9): "Revolução Constitucionalista (estadual)",
}

# Feriados móveis: deslocamento em dias a partir do domingo de Páscoa.
_EASTER_OFFSETS = {
    -48: "Carnaval (segunda-feira)",
    -47: "Carnaval (terça-feira)",
    -2: "Sexta-feira Santa",
    60: "Corpus Christi",
}

BUSINESS = "BUSINESS"
CALENDAR = "CALENDAR"


@dataclass(frozen=True)
class CalendarDay:
    calendar_date: date
    is_business_day: bool
    holiday_name: str


def easter_sunday(year: int) -> date:
    """Domingo de Páscoa pelo algoritmo de Meeus, Jones e Butcher (calendário gregoriano)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    q = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * q) // 451
    month, day = divmod(h + q - 7 * m + 114, 31)
    return date(year, month, day + 1)


@cache
def holidays(year: int) -> dict[date, str]:
    fixed = _NATIONAL_FIXED_HOLIDAYS | _SAO_PAULO_FIXED_HOLIDAYS
    result = {date(year, month, day): name for (month, day), name in fixed.items()}
    easter = easter_sunday(year)
    for offset, name in _EASTER_OFFSETS.items():
        result[easter + timedelta(days=offset)] = name
    return result


def is_business_day(day: date) -> bool:
    return day.weekday() < 5 and day not in holidays(day.year)


def next_business_day(day: date) -> date:
    """Primeiro dia útil estritamente depois de `day`."""
    candidate = day + timedelta(days=1)
    while not is_business_day(candidate):
        candidate += timedelta(days=1)
    return candidate


def settlement_date(capture_day: date, first_settlement_days: int, day_count: str) -> date:
    """Data de liquidação esperada (RN-03), a partir do prazo e da contagem do contrato.

    `BUSINESS` conta dias úteis; `CALENDAR` soma dias corridos e rola para o próximo dia útil.
    """
    if day_count == BUSINESS:
        settled = capture_day
        for _ in range(first_settlement_days):
            settled = next_business_day(settled)
        return settled
    if day_count == CALENDAR:
        settled = capture_day + timedelta(days=first_settlement_days)
        while not is_business_day(settled):
            settled += timedelta(days=1)
        return settled
    raise ValueError(f"contagem de dias inválida: {day_count!r}")


def calendar_days(start: date = CALENDAR_START, end: date = CALENDAR_END) -> list[CalendarDay]:
    days = []
    day = start
    while day <= end:
        days.append(CalendarDay(day, is_business_day(day), holidays(day.year).get(day, "")))
        day += timedelta(days=1)
    return days
