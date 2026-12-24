from datetime import date
from decimal import Decimal

import pytest

from interest import daily_interest, parse_rate
from passbook import to_paise


def entries(*rows):
    return [(date.fromisoformat(day), Decimal(balance)) for day, balance in rows]


def total(days):
    return to_paise(days[-1].total)


def test_missing_days_carry_the_last_balance():
    days = daily_interest(entries(("2026-07-01", "-1000"), ("2026-07-04", "-3000")), Decimal("10"))
    assert [day.balance for day in days] == [-1000, -1000, -1000, -3000]


def test_several_transactions_on_one_day_use_the_last_balance():
    days = daily_interest(entries(("2026-07-01", "-1000"), ("2026-07-01", "-9000"), ("2026-07-01", "-2000")), 10)
    assert [day.balance for day in days] == [-2000]


def test_newest_first_statement_gives_the_same_answer():
    rows = entries(("2026-07-01", "-1000"), ("2026-07-05", "-2000"), ("2026-07-05", "-3000"), ("2026-07-09", "500"))
    assert daily_interest(rows, 10) == daily_interest(rows[::-1], 10)


def test_money_in_the_account_earns_no_interest():
    days = daily_interest(entries(("2026-07-01", "5000"), ("2026-07-02", "-3650")), 10)
    assert [day.borrowed for day in days] == [0, 3650]
    assert total(days) == Decimal("1.00")


def test_stops_at_the_last_entry_unless_told_otherwise():
    rows = entries(("2026-07-01", "-3650"), ("2026-07-10", "-3650"))
    assert total(daily_interest(rows, 10)) == Decimal("10.00")
    assert total(daily_interest(rows, 10, end=date(2026, 7, 31))) == Decimal("31.00")
    assert total(daily_interest(rows, 10, end=date(2026, 7, 5))) == Decimal("5.00")


def test_end_before_the_first_entry_is_an_error():
    with pytest.raises(ValueError, match="before the first entry"):
        daily_interest(entries(("2026-07-01", "-1000")), 10, end=date(2026, 6, 30))


def test_leap_year():
    rows = entries(("2028-01-01", "-36600"))
    end = date(2028, 12, 31)
    assert len(daily_interest(rows, 10, end)) == 366
    assert total(daily_interest(rows, 10, end)) == Decimal("3670.03")
    assert total(daily_interest(rows, 10, end, day_count="actual")) == Decimal("3660.00")


def test_actual_day_count_changes_on_new_years_day():
    days = daily_interest(entries(("2027-12-31", "-36500"), ("2028-01-01", "-36600")), 10, day_count="actual")
    assert [to_paise(day.interest) for day in days] == [10, 10]


def test_half_a_paisa_rounds_up():
    # 1,050 x 10.95% / 365 is exactly 0.315. With floats it came out as 0.31.
    assert total(daily_interest(entries(("2026-07-01", "-1050")), Decimal("10.95"))) == Decimal("0.32")


def test_rounding_happens_once_at_the_end():
    # Every day is 0.0000684..., which would vanish if each day were rounded. 73 days add up to exactly 0.005.
    days = daily_interest(entries(("2026-01-01", "-2.50")), 1, end=date(2026, 3, 14))
    assert len(days) == 73
    assert total(days) == Decimal("0.01")


@pytest.mark.parametrize("text", ["-9.5", "nan", "inf", "101", "ten", ""])
def test_bad_rates_are_rejected(text):
    with pytest.raises(ValueError, match="rate"):
        parse_rate(text)


def test_good_rates():
    assert parse_rate(" 9.5% ") == Decimal("9.5")
    assert parse_rate("0") == 0
