import pprint
import pandas as pd

# --- STEP 2: CHECK DATA CONNECTION ---
URL = "https://data.bnm.gov.my/dataset/exchangerates_daily_0900.parquet"


def test_connection(url: str) -> pd.DataFrame | None:
    try:
        df = pd.read_parquet(url, storage_options={"User-Agent": "pandas"})
        print("Connection Success! Dataset loaded.")
        return df
    except Exception as e:
        print(f"Connection Failed: {e}")
        return None


# --- STEP 3: GET TO KNOW THE DATA (COLUMNS & LATEST ROW) ---
temp_bnm_data = test_connection(URL)

if temp_bnm_data is not None:
    print("\n--- STEP 3: SCHEMA & SAMPLE ---")
    print(f"Total columns: {len(temp_bnm_data.columns)}")
    print("Columns:", list(temp_bnm_data.columns))
    print("\nLatest raw row:")
    pprint.pprint(temp_bnm_data.tail(1).to_dict(orient="records")[0])

    # --- STEP 4: CHECK TOTAL ROWS & STORE TEMPORARY TABLE ---
    total_rows, total_cols = temp_bnm_data.shape
    print("\n--- STEP 4: ROW & COLUMN CHECK ---")
    print(f"Total rows: {total_rows} | Total columns: {total_cols}")

    working_df = temp_bnm_data.copy()
    working_df["date"] = pd.to_datetime(working_df["date"], errors="raise")
    working_df = working_df.sort_values(["date", "rate_type"]).reset_index(drop=True)

    print(f"Date range: {working_df['date'].min().date()} to {working_df['date'].max().date()}")
    print("\n--- PREVIEW (TOP 2) ---")
    print(working_df.head(2))
    print("\n... middle rows hidden ...\n")
    print("--- PREVIEW (BOTTOM 2) ---")
    print(working_df.tail(2))

    # --- STEP 5: BUILD A CLEAN TABLE (FILTER RATE TYPE & SELECT COLUMNS) ---
    target_cols = ["date", "rate_type", "USD", "SGD", "EUR", "GBP", "JPY"]
    available_cols = [c for c in target_cols if c in working_df.columns]

    # Filter to 'middle' rate so each date has one row per currency for charting
    table_df = working_df[working_df["rate_type"] == "middle"][available_cols].copy()
    table_df["date"] = table_df["date"].dt.strftime("%Y-%m-%d")

    print("\n--- STEP 5: CLEAN TABLE PREVIEW (MIDDLE RATE, LAST 10 ROWS) ---")
    print(f"Clean table shape: {table_df.shape[0]} rows x {table_df.shape[1]} columns")
    print(table_df.tail(10).to_string(index=False))
else:
    print("Error: Could not load BNM dataset.")
