import streamlit as st
import pandas as pd
import io
import re
import traceback

# Import the core logic from our secure calculator script
from od_cc_calculator import calculate_od_interest_from_df

# Page Config: Ensure it acts as a secure local app
st.set_page_config(
    page_title="Secure OD/CC Interest Calculator",
    page_icon="🔒",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Hide Streamlit UI elements for a cleaner, app-like feel
hide_streamlit_style = """
<style>
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}
</style>
"""
st.markdown(hide_streamlit_style, unsafe_allow_html=True)

def parse_uploaded_file(uploaded_file):
    """
    Parses the uploaded file-like object directly in memory.
    No data is ever written to disk.
    """
    ext = uploaded_file.name.split('.')[-1].lower()
    
    if ext == 'csv':
        df = pd.read_csv(uploaded_file)
    elif ext in ['xls', 'xlsx']:
        df = pd.read_excel(uploaded_file)
    elif ext == 'pdf':
        try:
            import pdfplumber
        except ImportError:
            raise ImportError("Please install pdfplumber to parse PDFs (pip install pdfplumber)")
            
        dfs_to_concat = []
        raw_data = []
        
        with pdfplumber.open(uploaded_file) as pdf:
            for page in pdf.pages:
                tables = page.extract_tables()
                for table in tables:
                    if not table or len(table) < 2:
                        continue
                    
                    header = [str(c).lower().replace('\n', ' ').strip() if c is not None else "" for c in table[0]]
                    has_date = any('date' in h for h in header)
                    has_balance = any('balance' in h for h in header)
                    
                    if has_date and has_balance:
                        df_table = pd.DataFrame(table[1:], columns=header)
                        dfs_to_concat.append(df_table)
                        
                text = page.extract_text()
                if text:
                    for line in text.split('\n'):
                        line = line.strip()
                        date_match = re.match(r'^(\d{1,2}[-/ \.](?:[A-Za-z]{3}|\d{1,2})[-/ \.]\d{2,4})', line)
                        if date_match:
                            date_str = date_match.group(1)
                            balance_match = re.search(r'([\d,]+(?:\.\d+)?(?:\s*[A-Za-z]{2}\.?)?)$', line)
                            if balance_match:
                                balance_str = balance_match.group(1)
                                raw_data.append({'Date': date_str, 'Balance': balance_str})
                                
        if dfs_to_concat:
            df = pd.concat(dfs_to_concat, ignore_index=True)
            cols_map = {str(c).lower().strip().replace('\n', ' '): c for c in df.columns}
            date_col = next((cols_map[c] for c in cols_map if 'date' in c), None)
            balance_col = next((cols_map[c] for c in cols_map if 'balance' in c), None)
            
            if not date_col or not balance_col:
                raise ValueError("Required columns 'Date' and 'Balance' not found in the passbook tables.")
                
            df = df.rename(columns={date_col: 'Date', balance_col: 'Balance'})
            
        elif raw_data:
            df = pd.DataFrame(raw_data)
        else:
            raise ValueError("Could not extract tables or parse text lines containing Date/Balance from the PDF.")
            
    else:
        raise ValueError(f"Unsupported file format: {ext}. Please upload a CSV, Excel, or PDF file.")
        
    return df

st.title("🔒 Secure Offline OD/CC Interest Calculator")
st.markdown("This tool runs entirely in your local memory. **No data is uploaded, saved, or sent externally.**")

# Sidebar for inputs
with st.sidebar:
    st.header("Parameters")
    annual_rate = st.number_input(
        "Annual Interest Rate (%)",
        min_value=0.0,
        max_value=100.0,
        value=10.0,
        step=0.1,
        help="The bank's stated annual interest rate for the OD/CC facility."
    )
    
    uploaded_file = st.file_uploader(
        "Upload m-Passbook (CSV, Excel, PDF)",
        type=['csv', 'xls', 'xlsx', 'pdf'],
        help="Upload the bank statement. It will be parsed entirely in memory."
    )
    
    calculate_btn = st.button("Calculate Interest", type="primary")

if calculate_btn:
    if uploaded_file is None:
        st.warning("⚠️ Please upload an m-passbook file to calculate interest.")
    else:
        with st.spinner("Processing file securely in memory..."):
            try:
                # 1. Parse into DataFrame securely
                df_raw = parse_uploaded_file(uploaded_file)
                
                # Check for required columns
                if 'Date' not in df_raw.columns or 'Balance' not in df_raw.columns:
                    # In case parsing didn't normalize exactly, try to find case-insensitive matches
                    cols_lower = [c.lower() for c in df_raw.columns]
                    if 'date' in cols_lower and 'balance' in cols_lower:
                        df_raw.columns = [c.capitalize() if c.lower() in ['date', 'balance'] else c for c in df_raw.columns]
                    else:
                        st.error("❌ The uploaded file must contain 'Date' and 'Balance' columns.")
                        st.stop()

                # 2. Execute calculation logic
                total_days, current_principal, total_interest, df_continuous = calculate_od_interest_from_df(
                    df_raw, annual_rate
                )
                
                # 3. Display Metrics
                st.subheader("Calculation Summary")
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    st.metric(
                        label="Total Days Calculated",
                        value=f"{total_days} Days"
                    )
                with col2:
                    st.metric(
                        label="Current Outstanding Balance",
                        value=f"₹ {current_principal:,.2f}"
                    )
                with col3:
                    st.metric(
                        label="Total Accumulated Interest",
                        value=f"₹ {total_interest:,.2f}"
                    )
                
                # 4. Display DataFrame
                st.subheader("Day-by-Day Audit Trail")
                st.markdown("Below is the fully normalized, continuous daily ledger showing forward-filled balances and interest accrued per day.")
                
                # Format dataframe for display
                display_df = df_continuous.copy()
                
                # Reset index to make 'Date' a standard column instead of an index.
                # This fixes the empty header issue when exporting to CSV and in the UI.
                display_df = display_df.reset_index()
                
                # Ensure the Date column is formatted strictly as YYYY-MM-DD string 
                # to prevent Excel data type errors upon CSV export.
                if 'Date' in display_df.columns:
                    display_df['Date'] = pd.to_datetime(display_df['Date']).dt.strftime('%Y-%m-%d')
                elif 'index' in display_df.columns:
                    display_df = display_df.rename(columns={'index': 'Date'})
                    display_df['Date'] = pd.to_datetime(display_df['Date']).dt.strftime('%Y-%m-%d')
                
                # Add Cumulative Interest for a better audit trail
                display_df['Cumulative_Interest'] = display_df['Daily_Interest'].cumsum()
                
                display_df = display_df.round(2)
                
                # Allow user to select which columns to view
                all_available_columns = list(display_df.columns)
                
                # Default columns to show, explicitly including 'Date' first
                default_cols = ['Date', 'Balance', 'Daily_Interest', 'Cumulative_Interest']
                # Ensure defaults are actually in the dataframe
                default_cols = [c for c in default_cols if c in all_available_columns]
                
                selected_cols = st.multiselect(
                    "Select columns to display:",
                    options=all_available_columns,
                    default=default_cols,
                    help="Add or remove columns to customize your day-by-day audit trail view."
                )
                
                if selected_cols:
                    st.dataframe(display_df[selected_cols], width='stretch', hide_index=True)
                else:
                    st.info("Please select at least one column to view the audit trail.")

            except ValueError as ve:
                st.error(f"❌ **Data Error:** {ve}")
            except Exception as e:
                st.error(f"❌ **An unexpected error occurred:** {str(e)}")
                with st.expander("Show Technical Details"):
                    st.code(traceback.format_exc())
