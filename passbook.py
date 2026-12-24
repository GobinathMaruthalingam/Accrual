"""Reads an overdraft or cash credit passbook (CSV, Excel or PDF) into dated balances.

A balance below zero means money borrowed from the bank. Files are read in memory
and nothing is written to disk.
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import NamedTuple

import pandas as pd
import pdfplumber
from pdfplumber.utils.exceptions import PdfminerException

PAISA = Decimal("0.01")
DATE_FORMATS = ("%d %m %Y", "%d %b %Y", "%Y %m %d", "%d %m %y", "%d %b %y")

# A line of a PDF that starts with a date and ends with an amount in rupees and paise.
STATEMENT_LINE = re.compile(
    r"^(\d{1,2}[-/. ](?:[a-z]{3,9}|\d{1,2})[-/. ]\d{2,4})\b.*\s"
    r"([-(]?(?:₹|rs\.?|inr)?[\d,]+\.\d{2}[-)]?\s*(?:[dc]r\.?)?)$",
    re.IGNORECASE,
)


class Entry(NamedTuple):
    day: date
    balance: Decimal


@dataclass
class Passbook:
    entries: list[Entry]  # in the order of the file
    skipped: int  # rows with a balance but no readable date, such as a total


def to_paise(value):
    """Round to two decimal places, with half a paisa going up."""
    value = Fraction(value)
    exact = Decimal(value.numerator) / Decimal(value.denominator)
    return exact.quantize(PAISA, rounding=ROUND_HALF_UP)


def parse_date(text):
    """Read a date with the day first (or year first, as in 2026-07-03). None if it isn't a date."""
    parts = re.split(r"[-/.,\s]+", text.strip())[:3]
    if len(parts) < 3:
        return None
    cleaned = f"{parts[0]} {parts[1][:3]} {parts[2]}"
    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, date_format).date()
        except ValueError:
            continue
    return None


def parse_balance(text):
    """Turn '71,000.00 DR', '-71000', '71,000.00-' or '(71,000.00)' into Decimal('-71000.00').

    DR, a minus sign or brackets mean borrowed money. Anything that can't be read
    raises an error, because a wrong guess would quietly change the interest.
    """
    amount = re.sub(r"INR|RS\.?|₹|\s", "", text.upper())

    marker = re.search(r"-?(DR|CR)\.?$", amount)
    side = marker.group(1) if marker else ""
    if marker:
        amount = amount[: marker.start()]

    negative = True
    if amount.startswith("(") and amount.endswith(")"):
        amount = amount[1:-1]
    elif amount.startswith("-"):
        amount = amount[1:]
    elif amount.endswith("-"):
        amount = amount[:-1]
    else:
        negative = False

    if not re.fullmatch(r"\d[\d,]*(\.\d+)?", amount):
        raise ValueError(f"Could not read the balance {text!r}.")
    if negative and side == "CR":
        raise ValueError(f"The balance {text!r} has a minus sign and CR, so its side is unclear.")

    value = to_paise(Decimal(amount.replace(",", "")))
    return -value if negative or side == "DR" else value


def find_column(cells, word):
    """Position of the column called `word`, or else the first one that contains it."""
    for name in (word, f"closing {word}"):
        if name in cells:
            return cells.index(name)
    return next((i for i, cell in enumerate(cells) if word in cell), None)


def find_header(row):
    """(date column, balance column) if this row is the table header, else None."""
    cells = [" ".join(cell.lower().split()) for cell in row]
    date_column = find_column(cells, "date")
    balance_column = find_column(cells, "balance")
    if date_column is None or balance_column is None or date_column == balance_column:
        return None
    return date_column, balance_column


def rows_to_passbook(rows):
    """Pick the date and balance out of every row below a header."""
    header = None
    entries = []
    skipped = 0
    for row in rows:
        new_header = find_header(row)
        if new_header:
            header = new_header
            continue
        if header is None or len(row) <= max(header):
            continue

        day = parse_date(row[header[0]])
        balance = row[header[1]].strip()
        if not balance:
            continue  # nothing printed, so the earlier balance still stands
        if day is None:
            skipped += 1
            continue
        entries.append(Entry(day, parse_balance(balance)))

    if header is None:
        raise ValueError("Could not find a date column and a balance column in this file.")
    if not entries:
        raise ValueError("No dated balances were found in this file.")
    return Passbook(entries, skipped)


def read_csv(file):
    # An odd character in a narration should not stop the file from being read
    text = file.read().decode("utf-8-sig", errors="replace")
    return list(csv.reader(io.StringIO(text)))


def read_excel(file):
    # dtype=str keeps pandas from turning amounts into floats we would have to trust
    return pd.read_excel(file, header=None, dtype=str).fillna("").values.tolist()


def read_pdf(file):
    rows, lines = [], []
    try:
        with pdfplumber.open(file) as pdf:
            for page in pdf.pages:
                for table in page.extract_tables():
                    rows += [[cell or "" for cell in row] for row in table]
                lines += page.extract_text().splitlines()
    except PdfminerException:
        raise ValueError("Could not open this PDF. If it has a password, save a copy without one first.") from None

    if any(find_header(row) for row in rows):
        return rows
    # No ruled table in the PDF, so fall back to lines like "03 Jul 2026 NEFT ... 1,200.50 DR"
    matches = [STATEMENT_LINE.match(line.strip()) for line in lines]
    return [["date", "balance"]] + [list(match.groups()) for match in matches if match]


READERS = {"csv": read_csv, "xls": read_excel, "xlsx": read_excel, "pdf": read_pdf}


def read_passbook(file, name):
    """Read an open binary file. `name` is only used to tell the format."""
    extension = name.rsplit(".", 1)[-1].lower()
    if extension not in READERS:
        raise ValueError("The passbook must be a CSV, Excel or PDF file.")
    return rows_to_passbook(READERS[extension](file))
