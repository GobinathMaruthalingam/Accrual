"""Command line version: python od_cc_calculator.py sample/passbook.csv 10.5"""

import argparse
import sys
from datetime import date

from interest import daily_interest, parse_rate
from passbook import parse_date, read_passbook, to_paise


def parse_end(text):
    """None means the last entry of the statement."""
    if text is None:
        return None
    if text.lower() == "today":
        return date.today()
    end = parse_date(text)
    if end is None:
        raise ValueError(f"The end date must be 'today' or a date such as 31-10-2026, not {text!r}.")
    return end


def ask_for_rate():
    while True:
        try:
            return parse_rate(input("Yearly interest rate in % (for example 9.5): "))
        except ValueError as error:
            print(error)


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Interest on an overdraft or cash credit passbook.")
    parser.add_argument("passbook", help="CSV, Excel or PDF file")
    parser.add_argument("rate", nargs="?", help="yearly interest rate in percent; asked for if left out")
    parser.add_argument("--to", metavar="DATE", help="last day to charge, or 'today' (default: last entry in the file)")
    parser.add_argument("--day-count", choices=["365", "actual"], default="365",
                        help="days in a year; 'actual' uses 366 in leap years (default: 365)")
    options = parser.parse_args(arguments)

    try:
        rate = parse_rate(options.rate) if options.rate is not None else ask_for_rate()
        end = parse_end(options.to)
        with open(options.passbook, "rb") as file:
            book = read_passbook(file, options.passbook)
        days = daily_interest(book.entries, rate, end, options.day_count)
    except (ValueError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    first, last = days[0], days[-1]
    print(f"Period        {first.day:%d %b %Y} to {last.day:%d %b %Y} ({len(days)} days)")
    print(f"Rate          {rate}% a year")
    print(f"Outstanding   {last.borrowed:,.2f}")
    print(f"Interest      {to_paise(last.total):,.2f}")
    if book.skipped:
        print(f"Note: skipped {book.skipped} row(s) that had a balance but no readable date.")
    if not any(day.borrowed for day in days):
        print("Note: no borrowed balance found. Borrowed balances need DR, a minus sign or brackets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
