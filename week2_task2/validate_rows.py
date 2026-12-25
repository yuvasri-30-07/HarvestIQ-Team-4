

import os
from pathlib import Path
import pandas as pd
import duckdb

data_folder = Path(
    os.environ.get(
        "HARVESTIQ_DATA_DIR",
        Path(__file__).resolve().parent.parent / "data"
    )
)
csv_files = sorted(data_folder.glob("KHAGS_pattis_*.csv"))
def parse_dates(s):
    date_text = s.astype(str).str.strip()
    iso_mask = date_text.str.match(r"^\d{4}-\d{2}-\d{2}$")

    parsed = pd.Series(
        pd.NaT, index=s.index, dtype="datetime64[ns]"
    )

    parsed.loc[iso_mask] = pd.to_datetime(
        date_text.loc[iso_mask],
        format="%Y-%m-%d",
        errors="coerce"
    )

    parsed.loc[~iso_mask] = pd.to_datetime(
        date_text.loc[~iso_mask],
        format="mixed",
        dayfirst=True,
        errors="coerce"
    )

    return parsed
# Column-level validation rules

def validate_columns(df, file_name):
    rules = {
        "TXN_NO": lambda s: s.notna() & s.astype(str).str.strip().ne(""),
       "TXN_DATE": lambda s: parse_dates(s).notna(),
        "TYPE": lambda s: s.isin([
            "Patti", "Sale", "Agent patti",
            "Collection", "Purchase"
        ]),
        "PARTY_CODE": lambda s: pd.Series(True, index=s.index),
        "PARTY_NAME": lambda s: s.notna() & s.astype(str).str.strip().ne(""),
        "MOBILE": lambda s: pd.Series(True, index=s.index),
        "VILLAGE": lambda s: pd.Series(True, index=s.index),
        "VARIETY": lambda s: s.notna() & s.astype(str).str.strip().ne(""),
        "GRADE": lambda s: s.notna() & s.astype(str).str.strip().ne(""),
        "QTY": lambda s: pd.to_numeric(s, errors="coerce").gt(0),
        "UNIT": lambda s: s.notna() & s.astype(str).str.strip().ne(""),
        "RATE": lambda s: pd.to_numeric(s, errors="coerce").gt(0),
        "AMOUNT": lambda s: pd.to_numeric(s, errors="coerce").ge(0),
        "MARKET": lambda s: pd.Series(True, index=s.index),
      "PAY_DATE": lambda s: (
    s.isna() | s.astype(str).str.strip().eq("") |
    parse_dates(s).notna()
),
        "REMARKS": lambda s: pd.Series(True, index=s.index),
        "FREIGHT": lambda s: pd.Series(True, index=s.index),
        "COMMISSION": lambda s: pd.Series(True, index=s.index),
    }

    print(f"\nValidation results for: {file_name}")

    for column, check in rules.items():
        if column not in df.columns:
            print(f"{column}: FAIL - Column missing")
            continue

        valid = check(df[column])
        invalid_count = int((~valid).sum())

        result = "PASS" if invalid_count == 0 else "REVIEW"

        print(
            f"{column}: {result} | "
            f"Invalid rows: {invalid_count}"
        )

# Load all monthly files
frames = []

for file in csv_files:
    df = pd.read_csv(file)

    validate_columns(df, file.name)

    df["SOURCE_FILE"] = file.name
    frames.append(df)

raw_data = pd.concat(frames, ignore_index=True)

# Add blank status column
raw_data["STATUS"] = "loaded"
# Flag rows for manual review
raw_data["REVIEW_FLAG"] = ""

duplicate_mask = raw_data["TXN_NO"].duplicated(keep=False)

test_mask = raw_data["PARTY_NAME"].astype(str).str.contains(
    r"demo|test", case=False, na=False
)

raw_data.loc[duplicate_mask, "REVIEW_FLAG"] = "Repeated TXN_NO - review"

raw_data.loc[test_mask, "REVIEW_FLAG"] = "Test-like PARTY_NAME - confirm"

raw_data.loc[
    duplicate_mask & test_mask, "REVIEW_FLAG"
] = "Repeated TXN_NO + Test-like PARTY_NAME - review"
# Add reason for records set aside
raw_data["SET_ASIDE_REASON"] = ""

# Set aside test-like records for separate review
raw_data.loc[test_mask, "STATUS"] = "set aside"

raw_data.loc[test_mask, "SET_ASIDE_REASON"] = (
    "Test-like PARTY_NAME (Demo/TEST/test entry); "
    "matching normal transaction exists with same TXN_NO"
)
# Save test-like rows separately
test_report = raw_data.loc[test_mask].copy()

test_report["REVIEW_REASON"] = (
    "Test-like PARTY_NAME; matching normal transaction exists "
    "with same TXN_NO"
)

test_path = Path(__file__).parent / "test_rows.csv"
test_report.to_csv(test_path, index=False)

print("\nTest rows report saved:", len(test_report))
print("Test rows file:", test_path)
print("\nStatus count:")
print(raw_data["STATUS"].value_counts())

print("\nSet aside reasons:")
print(
    raw_data.loc[
        raw_data["STATUS"] == "set aside",
        ["TXN_NO", "PARTY_NAME", "STATUS", "SET_ASIDE_REASON"]
    ].to_string(index=False)
)

print("\nReview flag count:")
print(raw_data["REVIEW_FLAG"].value_counts())

# Create DuckDB database
db_path = Path(__file__).parent / "harvestiq_week2.duckdb"
con = duckdb.connect(str(db_path))

con.register("raw_df", raw_data)
con.execute("CREATE OR REPLACE TABLE raw_pattis AS SELECT * FROM raw_df")

# Check total rows
result = con.execute("""
    SELECT COUNT(*) AS total_rows
    FROM raw_pattis
""").fetchone()

print("Monthly files loaded:", len(csv_files))
print("Total rows in raw table:", result[0])
print("Status column added successfully!")
status_count = con.execute("""
    SELECT
        COALESCE(NULLIF(STATUS, ''), 'blank') AS status,
        COUNT(*) AS total
    FROM raw_pattis
    GROUP BY 1
    ORDER BY 1
""").fetchdf()

print("\nStatus count:")
print(status_count)
print("\nAvailable columns:", raw_data.columns.tolist())
print("\nMissing values in all columns:")
print(raw_data.isnull().sum().to_string())
print("\nDate range:")


# Date range check - handle different date formats
date_text = raw_data["TXN_DATE"].astype(str).str.strip()

iso_mask = date_text.str.match(r"^\d{4}-\d{2}-\d{2}$")

parsed_dates = pd.Series(
    pd.NaT, index=raw_data.index, dtype="datetime64[ns]"
)

parsed_dates.loc[iso_mask] = pd.to_datetime(
    date_text.loc[iso_mask],
    format="%Y-%m-%d",
    errors="coerce"
)

parsed_dates.loc[~iso_mask] = pd.to_datetime(
    date_text.loc[~iso_mask],
    dayfirst=True,
    format="mixed",
    errors="coerce"
)

print("\nCorrected date range:")
print("First date:", parsed_dates.min())
print("Last date:", parsed_dates.max())
print("Invalid date count:", parsed_dates.isna().sum())

print("\nDates outside expected period:")
print(
    raw_data.loc[
        (parsed_dates < "2025-12-01") |
        (parsed_dates > "2026-11-30"),
        ["TXN_NO", "TXN_DATE", "SOURCE_FILE"]
    ].to_string(index=False)
)

print("\nOriginal date samples:")
print(raw_data["TXN_DATE"].head(15).to_list())

print("\nDate data type:")
print(raw_data["TXN_DATE"].dtype)
print("\nTransaction types:")
print(raw_data["TYPE"].value_counts(dropna=False))

print("\nMarkets:")
print(raw_data["MARKET"].value_counts(dropna=False))
missing_check = con.execute("""
    SELECT
        COUNT(*) AS total_rows,
        COUNT(*) FILTER (WHERE TXN_NO IS NULL OR TRIM(CAST(TXN_NO AS VARCHAR)) = '') AS missing_txn,
        COUNT(*) FILTER (WHERE TXN_DATE IS NULL OR TRIM(CAST(TXN_DATE AS VARCHAR)) = '') AS missing_date,
        COUNT(*) FILTER (WHERE TYPE IS NULL OR TRIM(CAST(TYPE AS VARCHAR)) = '') AS missing_type,
        COUNT(*) FILTER (WHERE QTY IS NULL) AS missing_qty,
        COUNT(*) FILTER (WHERE AMOUNT IS NULL) AS missing_amount
    FROM raw_pattis
""").fetchdf()

print("\nMissing values report:")
print("\nInvalid quantity or rate:")

invalid_values = con.execute("""
    SELECT TXN_NO, TYPE, QTY, UNIT, RATE, AMOUNT, MARKET
    FROM raw_pattis
    WHERE QTY <= 0 OR RATE <= 0 OR AMOUNT < 0
""").fetchdf()

print(invalid_values.to_string(index=False))
print("Total invalid rows:", len(invalid_values))
print(missing_check)

duplicate_check = con.execute("""
    SELECT
        TXN_NO,
        COUNT(*) AS occurrences,
        STRING_AGG(SOURCE_FILE, ', ') AS source_files
    FROM raw_pattis
    GROUP BY TXN_NO
    HAVING COUNT(*) > 1
    ORDER BY occurrences DESC
""").fetchdf()

print("\nDuplicate transaction numbers:")
print(duplicate_check)

print("\nTotal duplicate transaction numbers:", len(duplicate_check))
# Inspect all repeated transaction numbers

duplicate_details = con.execute("""
    SELECT *
    FROM raw_pattis
    WHERE TXN_NO IN (
        SELECT TXN_NO
        FROM raw_pattis
        GROUP BY TXN_NO
        HAVING COUNT(*) > 1
    )
    ORDER BY TXN_NO, TXN_DATE
""").fetchdf()

print("\nAll duplicate transaction details:")
print(duplicate_details.to_string(index=False))

print("\nDuplicate rows summary:")
print(
    duplicate_details.groupby("TXN_NO").size()
)
# Count exact duplicate rows

exact_duplicates = duplicate_details.drop(
    columns=["SOURCE_FILE", "STATUS"]
).duplicated()

print("\nExact duplicate rows:", exact_duplicates.sum())
# Save flagged records for manual review
review_records = raw_data[
    raw_data["REVIEW_FLAG"] != ""
]

review_path = Path(__file__).parent / "review_records.csv"

review_records.to_csv(review_path, index=False)

# Refresh DuckDB table with REVIEW_FLAG column
con.unregister("raw_df")
con.register("raw_df", raw_data)

con.execute("""
    CREATE OR REPLACE TABLE raw_pattis AS
    SELECT * FROM raw_df
""")

print("\nReview records saved:", len(review_records))
print("Review file:", review_path)
# Verify row status counts
status_counts = con.execute("""
    SELECT
        COUNT(*) AS total_rows,
        COUNT(*) FILTER (WHERE STATUS = 'loaded') AS loaded,
        COUNT(*) FILTER (WHERE STATUS = 'loaded with correction') AS corrected,
        COUNT(*) FILTER (WHERE STATUS = 'set aside') AS set_aside
    FROM raw_pattis
""").df()

print("\nFinal Status Count:")
print(status_counts)
# Inspect exact duplicate records
compare_cols = [
    col for col in raw_data.columns
    if col not in ["SOURCE_FILE", "STATUS", "REVIEW_FLAG"]
]

duplicate_rows = raw_data[
    raw_data.duplicated(subset=compare_cols, keep=False)
]

print("\nExact Duplicate Records - Sample:")
print(
    duplicate_rows[
        ["TXN_NO", "TXN_DATE", "PARTY_NAME", "QTY",
         "UNIT", "RATE", "AMOUNT", "MARKET", "SOURCE_FILE"]
    ].head(20).to_string(index=False)
)
# Save exact duplicate records for review
duplicate_report = duplicate_rows.copy()

duplicate_report["REVIEW_REASON"] = (
    "Exact duplicate record - manual verification required"
)

duplicate_path = Path(__file__).parent / "duplicate_review.csv"

duplicate_report.to_csv(duplicate_path, index=False)

print("\nDuplicate review report saved:")
print(duplicate_path)
print("Duplicate rows:", len(duplicate_report))
con.close()