import io
from datetime import date, datetime
from decimal import Decimal

import openpyxl
import pytest
from reportlab.lib import colors
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, SimpleDocTemplate, Table, TableStyle

from passbook import parse_balance, parse_date, read_passbook


def read_csv_text(text):
    return read_passbook(io.BytesIO(text.encode("utf-8")), "passbook.csv")


@pytest.mark.parametrize("text, expected", [
    ("71,000.00 DR", "-71000.00"),
    ("71,000.00 Cr.", "71000.00"),
    ("1,20,500.75Dr", "-120500.75"),
    ("-1200.5", "-1200.50"),
    ("1,200.50-", "-1200.50"),
    ("(1,200.50)", "-1200.50"),
    ("-500.00 DR", "-500.00"),
    ("500.00-CR", "500.00"),       # the hyphen only separates the amount from CR
    ("Rs.500.00", "500.00"),
    ("₹ 500 DR", "-500.00"),
    ("INR -500", "-500.00"),
    ("0.00 DR", "0.00"),
])
def test_balance_sign_and_amount(text, expected):
    assert parse_balance(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["N/A", "-", "ADDRESS", "1.200,50", "-500.00 CR", "12-34"])
def test_unreadable_balance_is_an_error_not_zero(text):
    with pytest.raises(ValueError, match="balance"):
        parse_balance(text)


@pytest.mark.parametrize("text", [
    "03-07-2026", "3/7/2026", "03.07.26", "03 Jul 2026", "03-JUL-26", "3 July 2026",
    "2026-07-03", "2026-07-03 00:00:00", "03-07-2026 14:05", "03-07-\n2026",
])
def test_dates_are_read_day_first(text):
    assert parse_date(text) == date(2026, 7, 3)


@pytest.mark.parametrize("text", ["", "Total", "31-02-2026", "Opening Balance", "Page 1 of 2"])
def test_text_that_is_not_a_date(text):
    assert parse_date(text) is None


def test_mixed_date_formats_in_one_file():
    book = read_csv_text("Date,Balance\n01-07-2026,1000 DR\n05 Jul 2026,5000 DR\n2026-07-09,700 DR\n")
    assert [entry.day.day for entry in book.entries] == [1, 5, 9]


def test_header_is_found_below_bank_details_and_under_other_names():
    book = read_csv_text(
        "Account holder,A Sample\n"
        "\n"
        "Txn Date,Particulars,Closing Balance (INR)\n"
        "01-07-2026,NEFT,1000 DR\n"
    )
    assert book.entries == [(date(2026, 7, 1), Decimal("-1000.00"))]


def test_blank_balance_does_not_clear_the_debt():
    book = read_csv_text("Date,Balance\n01-07-2026,1000 DR\n05-07-2026,\n")
    assert book.entries == [(date(2026, 7, 1), Decimal("-1000.00"))]


def test_rows_with_a_balance_but_no_date_are_counted():
    book = read_csv_text("Date,Balance\n01-07-2026,1000 DR\nTotal,1000 DR\n")
    assert len(book.entries) == 1
    assert book.skipped == 1


def test_missing_columns_and_empty_files():
    with pytest.raises(ValueError, match="date column"):
        read_csv_text("Date,Amount\n01-07-2026,1000\n")
    with pytest.raises(ValueError, match="No dated balances"):
        read_csv_text("Date,Balance\n")
    with pytest.raises(ValueError, match="CSV, Excel or PDF"):
        read_passbook(io.BytesIO(b""), "passbook.txt")


def test_pdf_with_a_password():
    file = io.BytesIO()
    page = canvas.Canvas(file, encrypt=StandardEncryption("secret"))
    page.drawString(50, 750, "01-07-2026 NEFT 500.00 1,000.00 DR")
    page.save()
    file.seek(0)
    with pytest.raises(ValueError, match="password"):
        read_passbook(file, "passbook.pdf")


def test_excel_with_real_dates_and_numbers():
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["Date", "Balance"])
    sheet.append([datetime(2026, 7, 3), -71000.5])
    sheet.append(["05-07-2026", "2,000.00 DR"])
    file = io.BytesIO()
    workbook.save(file)
    file.seek(0)

    book = read_passbook(file, "Passbook.XLSX")

    assert book.entries == [
        (date(2026, 7, 3), Decimal("-71000.50")),
        (date(2026, 7, 5), Decimal("-2000.00")),
    ]


def test_pdf_table_continues_on_a_page_without_a_header():
    file = io.BytesIO()
    grid = TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)])
    SimpleDocTemplate(file).build([
        Table([["Date", "Details", "Balance"], ["01-07-2026", "NEFT", "1,000.00 DR"]], style=grid),
        PageBreak(),
        Table([["05-07-2026", "RTGS", "9,000.00 DR"], ["06-07-2026", "RTGS", "8,000.00 DR"]], style=grid),
    ])
    file.seek(0)

    book = read_passbook(file, "passbook.pdf")

    assert [entry.balance for entry in book.entries] == [-1000, -9000, -8000]


def test_pdf_without_a_table_keeps_the_minus_sign():
    file = io.BytesIO()
    page = canvas.Canvas(file)
    for number, line in enumerate([
        "Date Details Amount Balance",
        "01-07-2026 NEFT 500.00 -1,200.50",
        "02-07-2026 NEFT 500.00 (1,300.50)",
        "03 Jul 2026 NEFT 500.00 1,400.50 DR",
        "04-07-2026 UPI REF 99887",
    ]):
        page.drawString(50, 750 - 20 * number, line)
    page.save()
    file.seek(0)

    book = read_passbook(file, "passbook.pdf")

    assert [str(entry.balance) for entry in book.entries] == ["-1200.50", "-1300.50", "-1400.50"]
