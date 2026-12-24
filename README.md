# Accrual

[![tests](https://github.com/GobinathMaruthalingam/Accrual/actions/workflows/tests.yml/badge.svg)](https://github.com/GobinathMaruthalingam/Accrual/actions/workflows/tests.yml)

Works out the interest a bank charges on an overdraft (OD) or cash credit (CC) account, one day at a time, from the account's passbook.

Give it a CSV, Excel or PDF passbook and the yearly rate. It fills in the days with no transactions, charges interest only on the days money was actually borrowed, and shows every day so the total can be checked against the bank's figure.

![Accrual showing the sample passbook](docs/app.png)

## Run it

Needs Python 3.12 or newer.

```bash
git clone https://github.com/GobinathMaruthalingam/Accrual.git
cd Accrual
pip install -r requirements.txt

streamlit run app.py
```

Switch on **Use the sample passbook** to try it without a statement of your own. The same calculation is available in the terminal:

```
$ python od_cc_calculator.py sample/passbook.csv 10.5
Period        01 Oct 2026 to 31 Oct 2026 (31 days)
Rate          10.5% a year
Outstanding   50,368.25
Interest      521.37
```

| Option | Meaning |
| --- | --- |
| `--to 31-10-2026` | Last day to charge. Left out, it stops at the last entry in the file. |
| `--to today` | Assume nothing has changed since the last entry and charge up to today. |
| `--day-count actual` | Divide by 366 in leap years. Left out, every year has 365 days. |

## A worked example

[`sample/passbook.csv`](sample/passbook.csv) is a made-up shop account for October 2026. At 10.5% a year:

| Days | Closing balance | Borrowed | Days × borrowed |
| --- | ---: | ---: | ---: |
| 1 to 2 Oct | 45,000.00 DR | 45,000.00 | 90,000.00 |
| 3 to 6 Oct | 75,000.00 DR | 75,000.00 | 3,00,000.00 |
| 7 to 11 Oct | 80,000.00 DR | 80,000.00 | 4,00,000.00 |
| 12 to 14 Oct | 15,000.00 CR | 0.00 | 0.00 |
| 15 to 20 Oct | 45,000.00 DR | 45,000.00 | 2,70,000.00 |
| 21 to 26 Oct | 83,500.50 DR | 83,500.50 | 5,01,003.00 |
| 27 to 30 Oct | 50,250.25 DR | 50,250.25 | 2,01,001.00 |
| 31 Oct | 50,368.25 DR | 50,368.25 | 50,368.25 |
| **Total** | | | **18,12,372.25** |

18,12,372.25 × 10.5 ÷ (100 × 365) = 521.3673…, which is **₹521.37**.

Two details in there are easy to get wrong. On 7 October there are two transactions, and only the balance after the second one counts. From 12 to 14 October the account is in credit, so those days cost nothing.

## How it is calculated

- **Interest for a day** is borrowed amount × yearly rate ÷ (100 × days in the year). It is simple interest. The first and last day are both counted.
- **Borrowed or not** comes from the balance itself. `71,000.00 DR`, `-71,000.00`, `71,000.00-` and `(71,000.00)` are borrowed. `71,000.00 CR` or a plain `71,000.00` is the customer's own money.
- **Money is never a float.** Balances are `Decimal` and interest is kept as an exact fraction. It is rounded once, on the total, to the nearest paisa with half a paisa going up. The rows on screen are rounded copies, so adding them by hand can differ from the total by a few paise.
- **Unclear input stops the run.** If a balance can't be read, the program says which one. A blank balance keeps the previous day's figure. Rows with a balance but no date, such as a page total, are skipped and counted on screen.

## Code

| File | Job |
| --- | --- |
| [`passbook.py`](passbook.py) | Turns a CSV, Excel or PDF file into dated balances |
| [`interest.py`](interest.py) | The calculation, with no knowledge of files or screens |
| [`app.py`](app.py) | The Streamlit page |
| [`od_cc_calculator.py`](od_cc_calculator.py) | The terminal version |

```bash
pip install -r requirements-dev.txt
pytest
```

## Limits

- Interest the bank adds to the account is only picked up when it appears in the passbook. The program does not compound it by itself.
- One rate for the whole period. No rate changes midway, no penal interest above the limit.
- Dates are read day first, so `03/07/2026` is 3 July.
- Banks lay out PDFs differently. Ruled tables work best, plain text lines are the fallback, and scanned PDFs don't work. A PDF with a password has to be saved without one first.
- It is a checking tool. The bank's own statement is the final word.

The passbook is read in memory and never saved. The page opens only on your own computer, and Streamlit's usage reporting is switched off in [`.streamlit/config.toml`](.streamlit/config.toml).
