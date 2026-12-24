"""Daily simple interest on the borrowed part of an overdraft or cash credit balance."""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from fractions import Fraction


@dataclass(frozen=True)
class Day:
    day: date
    balance: Decimal  # closing balance, below zero when money is borrowed
    borrowed: Decimal
    interest: Fraction  # exact; rounded only when shown
    total: Fraction  # interest from the first day up to this one, also exact


def parse_rate(text):
    """Read a yearly rate in percent, such as '9.5'."""
    try:
        rate = Decimal(str(text).strip().rstrip("%"))
    except InvalidOperation:
        raise ValueError(f"The interest rate must be a number, not {text!r}.") from None
    if not rate.is_finite() or not 0 <= rate <= 100:
        raise ValueError(f"The interest rate must be between 0 and 100, not {text}.")
    return rate


def closing_balances(entries):
    """Last balance of each date, for statements printed oldest first or newest first."""
    if entries[0][0] > entries[-1][0]:
        entries = entries[::-1]
    # sorted() keeps the order of rows that share a date, so the last one wins
    return dict(sorted(entries, key=lambda entry: entry[0]))


def days_in_year(day, day_count):
    if day_count == "actual" and calendar.isleap(day.year):
        return 366
    return 365


def daily_interest(entries, annual_rate, end=None, day_count="365"):
    """One Day for every date from the first entry to `end`, both included.

    `end` defaults to the date of the last entry. A date without an entry keeps the
    balance of the day before it.
    """
    closing = closing_balances(entries)
    day = min(closing)
    end = end or max(closing)
    if end < day:
        raise ValueError(f"The end date {end:%d %b %Y} is before the first entry, {day:%d %b %Y}.")

    days = []
    total = Fraction(0)
    while day <= end:
        balance = closing.get(day, days[-1].balance if days else None)
        borrowed = max(-balance, Decimal(0))
        interest = Fraction(borrowed) * Fraction(annual_rate) / (100 * days_in_year(day, day_count))
        total += interest
        days.append(Day(day, balance, borrowed, interest, total))
        day += timedelta(days=1)
    return days
