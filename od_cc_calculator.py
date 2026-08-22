"""
Overdraft (OD) / Cash Credit (CC) Interest Calculator

This script securely parses an m-passbook (CSV/Excel) completely in-memory, 
forward-fills missing dates to create a continuous time-series, and calculates 
the accumulated interest on the utilized balance up to the current system date.

SECURITY:
- Runs entirely in-memory using Pandas DataFrames.
- No temporary files are generated or saved to disk.
- No external network calls or telemetry are used. Data remains strictly local.
"""

import pandas as pd
from datetime import datetime
import os
import argparse
import sys

def determine_borrowed_amount(balance: float) -> float:
    """
    Determines the utilized (borrowed) amount based on the EOD balance.
    
    Logic:
    In OD/CC accounts, a negative balance typically indicates borrowed funds (Debit/Dr),
    while a positive balance indicates excess deposited funds (Credit/Cr).
    Interest is only calculated on the borrowed amount (the utilization).
    
    Args:
        balance (float): The end-of-day balance.
        
    Returns:
        float: The absolute value of the borrowed principal, or 0.0 if not in deficit.
    """
    try:
        val = float(balance)
        # Assuming negative balance denotes a debit/borrowed amount.
        if val < 0:
            return abs(val)
        return 0.0
    except (ValueError, TypeError):
        return 0.0


def clean_currency(value) -> float:
    """
    Helper to clean and parse currency strings (e.g., '$1,200.50', '-1,200.50', '1,200.50 Dr').
    Converts them to a signed float representation.
    """
    if pd.isna(value):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
        
    val_str = str(value).strip().upper()
    
    # Financial statements sometimes use 'DR' to denote a negative balance (money owed).
    is_dr = 'DR' in val_str
    
    # Strip common currency symbols, commas, and textual markers
    for char in ['$', ',', '€', '£', '₹', 'DR', 'CR', ' ']:
        val_str = val_str.replace(char, '')
        
    try:
        parsed_val = float(val_str)
        # If it was explicitly marked as 'DR' and parsed as positive, make it negative.
        if is_dr and parsed_val > 0:
            return -parsed_val
        return parsed_val
    except ValueError:
        return 0.0


def load_passbook_in_memory(file_path: str) -> pd.DataFrame:
    """
    Loads the passbook securely into memory without generating temp files.
    
    Args:
        file_path (str): The local path to the CSV or Excel file.
        
    Returns:
        pd.DataFrame: A standardized DataFrame containing at least 'Date' and 'Balance' columns.
    """
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"File not found or is not a valid file: {file_path}")
        
    _, ext = os.path.splitext(file_path)
    ext = ext.lower()
    
    # We rely on pandas' internal parsing to keep data purely in memory
    if ext == '.csv':
        df = pd.read_csv(file_path)
    elif ext in ['.xls', '.xlsx']:
        df = pd.read_excel(file_path)
    else:
        raise ValueError(f"Unsupported file format: {ext}. Only CSV and Excel are supported.")
        
    # Standardize column names (case-insensitive search)
    cols_map = {c.lower().strip(): c for c in df.columns}
    
    if 'date' not in cols_map:
         raise ValueError("Required column 'Date' not found in the passbook.")
    if 'balance' not in cols_map:
         raise ValueError("Required column 'Balance' not found in the passbook.")
         
    df.rename(columns={
        cols_map['date']: 'Date', 
        cols_map['balance']: 'Balance'
    }, inplace=True)
    
    return df


def calculate_od_interest(file_path: str, annual_rate: float):
    """
    Executes the data processing and mathematical calculation logic.
    
    Args:
        file_path (str): Local path to the passbook file.
        annual_rate (float): Annual interest rate (e.g., 9.5).
    """
    # 1. Parse and load into memory
    df = load_passbook_in_memory(file_path)
    
    # 2. Extract and sanitize core columns
    df['Balance'] = df['Balance'].apply(clean_currency)
    
    # Safely parse dates; unparseable dates become NaT, which are dropped
    # Setting dayfirst=True to handle common non-US formats safely, configurable if needed
    df['Date'] = pd.to_datetime(df['Date'], errors='coerce', dayfirst=True)
    df = df.dropna(subset=['Date'])
    
    if df.empty:
        raise ValueError("No valid dates found in the passbook.")
        
    # Sort chronologically just in case the file wasn't sorted
    df = df.sort_values(by='Date')
    
    # If there are multiple transactions on the same day, take the last row as the true EOD balance
    df = df.groupby('Date').last().reset_index()
    
    first_date = df['Date'].min()
    current_date = pd.to_datetime(datetime.now().date())
    
    if first_date > current_date:
        raise ValueError("First transaction date is in the future. Cannot calculate interest.")
        
    # 3. Date Normalization
    # Generate a continuous daily time-series from the first transaction to today
    date_range = pd.date_range(start=first_date, end=current_date, freq='D')
    
    # Reindex the DataFrame to ensure every single day exists in the series
    df.set_index('Date', inplace=True)
    df_continuous = df.reindex(date_range)
    
    # 4. Forward-Fill
    # Carry over the EOD balance for any missing days where no transaction occurred
    df_continuous['Balance'] = df_continuous['Balance'].ffill()
    df_continuous['Balance'] = df_continuous['Balance'].fillna(0.0) # Fallback if first day is NaN
    
    # 5. Determine the utilized (borrowed) amount for each day
    df_continuous['Borrowed_Amount'] = df_continuous['Balance'].apply(determine_borrowed_amount)
    
    # 6. Calculate daily interest
    # Formula: (Outstanding EOD Balance * Annual Rate) / (365 * 100)
    daily_rate = annual_rate / (365.0 * 100.0)
    df_continuous['Daily_Interest'] = df_continuous['Borrowed_Amount'] * daily_rate
    
    # 7. Final Totals
    total_days = len(df_continuous)
    current_principal = df_continuous['Borrowed_Amount'].iloc[-1]
    total_interest = df_continuous['Daily_Interest'].sum()
    
    # Output presentation
    print("\n" + "="*55)
    print(" OD/CC INTEREST CALCULATION SUMMARY ".center(55, "="))
    print("="*55)
    print(f"Calculation Start Date : {first_date.strftime('%Y-%m-%d')}")
    print(f"Calculation End Date   : {current_date.strftime('%Y-%m-%d')}")
    print(f"Annual Interest Rate   : {annual_rate}%")
    print("-" * 55)
    print(f"Total Days Calculated  : {total_days}")
    print(f"Current Outstanding    : {current_principal:,.2f}")
    print(f"Total Accum. Interest  : {total_interest:,.2f}")
    print("="*55 + "\n")
    
    return total_days, current_principal, total_interest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Highly secure, local-only script to calculate OD/CC Accumulated Interest.")
    parser.add_argument("file_path", help="Local path to the m-passbook file (CSV/Excel).")
    parser.add_argument("annual_rate", type=float, help="Annual interest rate percentage (e.g., 9.5).")
    
    args = parser.parse_args()
    
    try:
        calculate_od_interest(args.file_path, args.annual_rate)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
