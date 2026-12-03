"""Testes do calendário de dias úteis e da data de liquidação (RN-03)."""

from datetime import date

import pytest

from recon.generator.business_calendar import (
    CALENDAR_END,
    CALENDAR_START,
    calendar_days,
    easter_sunday,
    holidays,
    is_business_day,
    next_business_day,
    settlement_date,
)


def test_easter_for_known_years():
    assert easter_sunday(2026) == date(2026, 4, 5)
    assert easter_sunday(2027) == date(2027, 3, 28)


def test_moving_holidays_follow_easter():
    assert holidays(2026)[date(2026, 2, 16)] == "Carnaval (segunda-feira)"
    assert holidays(2026)[date(2026, 2, 17)] == "Carnaval (terça-feira)"
    assert holidays(2026)[date(2026, 4, 3)] == "Sexta-feira Santa"
    assert holidays(2026)[date(2026, 6, 4)] == "Corpus Christi"
    assert holidays(2027)[date(2027, 2, 8)] == "Carnaval (segunda-feira)"
    assert holidays(2027)[date(2027, 2, 9)] == "Carnaval (terça-feira)"
    assert holidays(2027)[date(2027, 3, 26)] == "Sexta-feira Santa"
    assert holidays(2027)[date(2027, 5, 27)] == "Corpus Christi"


def test_each_year_has_13_bank_holidays_and_2_sao_paulo_holidays():
    for year in (2026, 2027):
        names = holidays(year).values()
        assert len(names) == 15
        assert sum("(municipal)" in n or "(estadual)" in n for n in names) == 2


def test_sao_paulo_holidays_are_not_business_days():
    assert not is_business_day(date(2026, 7, 9))  # quinta
    assert not is_business_day(date(2027, 1, 25))  # segunda
    assert not is_business_day(date(2027, 7, 9))  # sexta
    assert holidays(2026)[date(2026, 1, 25)] == "Aniversário da cidade de São Paulo (municipal)"


def test_ash_wednesday_and_new_years_eve_stay_business_days():
    assert is_business_day(date(2026, 2, 18))
    assert is_business_day(date(2026, 12, 31))
    assert is_business_day(date(2027, 2, 10))
    assert is_business_day(date(2027, 12, 31))


def test_weekends_and_holidays_are_not_business_days():
    assert not is_business_day(date(2026, 12, 5))  # sábado
    assert not is_business_day(date(2026, 12, 6))  # domingo
    assert not is_business_day(date(2026, 12, 25))  # Natal, sexta-feira
    assert is_business_day(date(2026, 12, 7))  # segunda-feira


def test_next_business_day_is_strictly_after():
    assert next_business_day(date(2026, 12, 7)) == date(2026, 12, 8)
    assert next_business_day(date(2026, 12, 4)) == date(2026, 12, 7)
    assert next_business_day(date(2026, 12, 5)) == date(2026, 12, 7)


def test_business_settlement_skips_holiday_and_weekend():
    # quinta 24/12: sexta 25/12 é Natal, depois vem o fim de semana
    assert settlement_date(date(2026, 12, 24), 1, "BUSINESS") == date(2026, 12, 28)
    assert settlement_date(date(2026, 12, 4), 1, "BUSINESS") == date(2026, 12, 7)
    assert settlement_date(date(2026, 12, 3), 2, "BUSINESS") == date(2026, 12, 7)


def test_business_settlement_skips_carnival_and_sao_paulo_holiday():
    # sexta 13/02: segunda 16 e terça 17 são Carnaval, a liquidação vai para quarta 18
    assert settlement_date(date(2026, 2, 13), 1, "BUSINESS") == date(2026, 2, 18)
    # quarta 08/07: quinta 09/07 é feriado estadual, a liquidação vai para sexta 10/07
    assert settlement_date(date(2026, 7, 8), 1, "BUSINESS") == date(2026, 7, 10)


def test_calendar_day_count_rolls_to_the_next_business_day():
    assert settlement_date(date(2026, 12, 1), 30, "CALENDAR") == date(2026, 12, 31)
    assert settlement_date(date(2026, 12, 2), 30, "CALENDAR") == date(2027, 1, 4)


def test_unknown_day_count_is_rejected():
    with pytest.raises(ValueError, match="contagem de dias inválida"):
        settlement_date(date(2026, 12, 1), 1, "WEEKLY")


def test_calendar_covers_the_whole_range_once():
    days = calendar_days()

    assert days[0].calendar_date == CALENDAR_START
    assert days[-1].calendar_date == CALENDAR_END
    assert len(days) == (CALENDAR_END - CALENDAR_START).days + 1
    assert len({d.calendar_date for d in days}) == len(days)
    christmas = next(d for d in days if d.calendar_date == date(2026, 12, 25))
    assert (christmas.is_business_day, christmas.holiday_name) == (False, "Natal")
    assert sum(d.holiday_name != "" for d in days) == 30
