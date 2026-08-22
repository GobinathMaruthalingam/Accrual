"""
Overdraft (OD) / Cash Credit (CC) Interest Calculator

This script securely parses an m-passbook (CSV/Excel/PDF) completely in-memory, 
forward-fills missing dates to create a continuous time-series, and calculates 
the accumulated interest on the utilized balance up to the current system date.

SECURITY:
- Runs entirely in-memory using Pandas DataFrames (and pdfplumber for PDFs).
- No temporary files are generated or saved to disk.
- No external network calls or telemetry are used. Data remains strictly local.
"""

import pandas as pd
from datetime import datetime
import os
import argparse
import sys
import re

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
    Helper to clean and parse currency strings (e.g., 'INR 1,200.50 DR', '-1200.5').
    Uses Regex to robustly extract numeric values and determine sign, making it 
    immune to prefixes like 'INR', 'Rs.', spaces, and commas.
    """
    if pd.isna(value):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
        
    val_str = str(value).strip().upper()
    
    # Financial statements use 'DR' for debit (borrowed).
    is_dr = 'DR' in val_str
    
    # Extract only digits and decimal points (ignoring currency symbols, commas, etc)
    match = re.search(r'[\d,]+\.?\d*', val_str)
    if not match:
        return 0.0
        
    num_str = match.group().replace(',', '')
    
    try:
        parsed_val = float(num_str)
        # Assuming Debit (DR) or negative sign means borrowed funds
        if is_dr:
            return -parsed_val
        if '-' in val_str and not is_dr:
            return -parsed_val
        return parsed_val
    except ValueError:
        return 0.0


def load_passbook_in_memory(file_path: str) -> pd.DataFrame:
    """
    Loads the passbook securely into memory without generating temp files.
    
    Args:
        file_path (str): The local path to the CSV, Excel, or PDF file.
        
    Returns:
        pd.DataFrame: A standardized DataFrame containing at least 'Date' and 'Balance' columns.
    """
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"File not found or is not a valid file: {file_path}")
        
    _, ext = os.path.splitext(file_path)
    ext = ext.lower()
    
    # We rely on internal parsing to keep data purely in memory
    if ext == '.csv':
        df = pd.read_csv(file_path)
    elif ext in ['.xls', '.xlsx']:
        df = pd.read_excel(file_path)
    elif ext == '.pdf':
        try:
            import pdfplumber
        except ImportError:
            raise ImportError("To parse PDF files, please install the library: pip install pdfplumber")
            
        dfs_to_concat = []
        raw_data = [] # Fallback for text-based extraction
        
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                # 1. Attempt standard table extraction
                tables = page.extract_tables()
                for table in tables:
                    if not table or len(table) < 2:
                        continue
                    
                    # Normalize header for matching (handle \n in headers)
                    header = [str(c).lower().replace('\n', ' ').strip() if c is not None else "" for c in table[0]]
                    
                    has_date = any('date' in h for h in header)
                    has_balance = any('balance' in h for h in header)
                    
                    if has_date and has_balance:
                        df_table = pd.DataFrame(table[1:], columns=header)
                        dfs_to_concat.append(df_table)
                
                # 2. Fallback: Extract raw text and parse line-by-line using Regex
                text = page.extract_text()
                if text:
                    for line in text.split('\n'):
                        line = line.strip()
                        # Match common date formats at the start of the line (e.g., 03 Jul 2026, 03-07-2026)
                        date_match = re.match(r'^(\d{1,2}[-/ \.](?:[A-Za-z]{3}|\d{1,2})[-/ \.]\d{2,4})', line)
                        if date_match:
                            date_str = date_match.group(1)
                            # Match the balance at the end of the line (e.g., 71,000.00 DR)
                            # Regex looks backwards from end of string: digits, commas, optional decimals, optional DR/CR
                            balance_match = re.search(r'([\d,]+(?:\.\d+)?(?:\s*[A-Za-z]{2}\.?)?)$', line)
                            if balance_match:
                                balance_str = balance_match.group(1)
                                raw_data.append({'Date': date_str, 'Balance': balance_str})
                        
        if dfs_to_concat:
            df = pd.concat(dfs_to_concat, ignore_index=True)
            # Standardize column names
            cols_map = {str(c).lower().strip().replace('\n', ' '): c for c in df.columns}
            date_col = next((cols_map[c] for c in cols_map if 'date' in c), None)
            balance_col = next((cols_map[c] for c in cols_map if 'balance' in c), None)
            
            if not date_col:
                 raise ValueError("Required column 'Date' not found in the passbook tables.")
            if not balance_col:
                 raise ValueError("Required column 'Balance' not found in the passbook tables.")
                 
            df = df.rename(columns={date_col: 'Date', balance_col: 'Balance'})
            
        elif raw_data:
            # Fallback was successful
            df = pd.DataFrame(raw_data)
        else:
            raise ValueError("Could not extract tables or parse text lines containing Date/Balance from the PDF.")
    else:
        raise ValueError(f"Unsupported file format: {ext}. Only CSV, Excel, and PDF are supported.")
        
    return df


def calculate_od_interest_from_df(df: pd.DataFrame, annual_rate: float):
    """
    Executes the data processing and mathematical calculation logic on a DataFrame.
    
    Args:
        df (pd.DataFrame): Passbook DataFrame containing 'Date' and 'Balance' columns.
        annual_rate (float): Annual interest rate (e.g., 9.5).
        
    Returns:
        tuple: (total_days, current_principal, total_interest, df_continuous)
    """
    # 2. Extract and sanitize core columns
    df = df.copy()
    df['Balance'] = df['Balance'].apply(clean_currency)
    
    # Safely parse dates; unparseable dates become NaT, which are dropped
    # Setting dayfirst=True to handle common non-US formats safely, configurable if needed
    df['Date'] = pd.to_datetime(df['Date'], errors='coerce', dayfirst=True)
    df = df.dropna(subset=['Date'])
    
    if df.empty:
        raise ValueError("No valid dates found in the passbook.")
        
    # Detect reverse-chronological order and flip if necessary
    if len(df) > 1 and df['Date'].iloc[0] > df['Date'].iloc[-1]:
        df = df.iloc[::-1].reset_index(drop=True)
        
    # Sort chronologically (using mergesort for stable sorting to preserve intra-day order)
    df = df.sort_values(by='Date', kind='mergesort')
    
    # For multiple transactions on the same day, take the last row as the true EOD balance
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
    
    return total_days, current_principal, total_interest, df_continuous


def calculate_od_interest(file_path: str, annual_rate: float):
    """
    Executes the data processing and mathematical calculation logic from a file.
    
    Args:
        file_path (str): Local path to the passbook file.
        annual_rate (float): Annual interest rate (e.g., 9.5).
    """
    # 1. Parse and load into memory
    df = load_passbook_in_memory(file_path)
    
    total_days, current_principal, total_interest, df_continuous = calculate_od_interest_from_df(df, annual_rate)
    
    first_date = df_continuous.index.min()
    current_date = df_continuous.index.max()
    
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
    parser.add_argument("file_path", help="Local path to the m-passbook file (CSV/Excel/PDF).")
    parser.add_argument("annual_rate", type=float, nargs='?', help="Optional: Annual interest rate percentage (e.g., 9.5).")
    
    args = parser.parse_args()
    
    annual_rate = args.annual_rate
    
    if annual_rate is None:
        # Interactively ask for the interest rate if not provided in command line
        while True:
            try:
                rate_input = input("\nPlease enter the Annual Interest Rate % (e.g., 9.5): ").strip()
                annual_rate = float(rate_input)
                if annual_rate < 0:
                    print("Interest rate cannot be negative. Please try again.")
                    continue
                break
            except ValueError:
                print("Invalid input. Please enter a valid numerical value.")
            
    try:
        calculate_od_interest(args.file_path, annual_rate)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
