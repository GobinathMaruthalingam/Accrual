"""Streamlit page: streamlit run app.py"""

from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from interest import daily_interest, parse_rate
from passbook import read_passbook, to_paise

SAMPLE = Path(__file__).parent / "sample" / "passbook.csv"
GREEN = "#2F855A"

st.set_page_config(page_title="Accrual", layout="wide")


def load_passbook(uploaded, use_sample):
    if uploaded is not None:
        return read_passbook(uploaded, uploaded.name)
    if use_sample:
        with open(SAMPLE, "rb") as file:
            return read_passbook(file, SAMPLE.name)
    return None


def choose_end_date():
    choice = st.radio("Charge interest up to", ["Last entry in the passbook", "Today", "Another date"])
    if choice == "Today":
        return date.today()
    if choice == "Another date":
        return st.date_input("Last day", format="DD/MM/YYYY")
    return None


def as_table(days):
    return pd.DataFrame({
        "Date": [day.day for day in days],
        "Balance": [day.balance for day in days],
        "Borrowed": [day.borrowed for day in days],
        "Interest": [to_paise(day.interest) for day in days],
        "Total interest": [to_paise(day.total) for day in days],
    })


st.title("Accrual")
st.write("Interest on an overdraft or cash credit account, worked out day by day from the passbook.")

with st.sidebar:
    uploaded = st.file_uploader("Passbook", type=["csv", "xls", "xlsx", "pdf"])
    use_sample = st.toggle("Use the sample passbook", disabled=uploaded is not None)
    rate = st.number_input("Yearly interest rate (%)", min_value=0.0, max_value=100.0, value=10.5, step=0.05)
    end = choose_end_date()
    leap = st.checkbox("Use 366 days in leap years")

try:
    book = load_passbook(uploaded, use_sample)
    if book is None:
        st.info("Add a passbook on the left, or switch on the sample to see how it works.")
        st.stop()
    days = daily_interest(book.entries, parse_rate(f"{rate:.2f}"), end, "actual" if leap else "365")
except ValueError as error:
    st.error(str(error))
    st.stop()

first, last = days[0], days[-1]
interest, outstanding, period = st.columns(3)
interest.metric("Interest", f"₹{to_paise(last.total):,.2f}")
outstanding.metric("Borrowed on the last day", f"₹{last.borrowed:,.2f}")
period.metric("Days", len(days), help="Both the first and the last day are counted.")
st.caption(f"{first.day:%d %b %Y} to {last.day:%d %b %Y} at {rate:.2f}% a year")

if book.skipped:
    st.warning(f"Skipped {book.skipped} row(s) that had a balance but no readable date.")
if not any(day.borrowed for day in days):
    st.warning("No borrowed balance found. Borrowed balances need DR, a minus sign or brackets.")

table = as_table(days)

st.subheader("Borrowed each day (₹)")
st.bar_chart(table.astype({"Borrowed": float}), x="Date", y="Borrowed", x_label="", y_label="",
             color=GREEN, height=260)

st.subheader("Day by day")
columns = st.multiselect("Columns", list(table.columns), default=list(table.columns))
money = {name: "{:,.2f}" for name in columns if name != "Date"}
st.dataframe(table[columns].style.format(money), hide_index=True, width="stretch",
             column_config={"Date": st.column_config.DateColumn(format="DD MMM YYYY")})
st.download_button("Download as CSV", table[columns].to_csv(index=False), "interest.csv", "text/csv")
