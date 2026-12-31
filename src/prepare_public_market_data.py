import csv
from pathlib import Path
from datetime import datetime
from decimal import Decimal, InvalidOperation
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data" / "raw" / "public_market_prices"
OUTPUT_DIR = ROOT / "data" / "processed"

OUTPUT_FILE = OUTPUT_DIR / "public_market_prices_apple.csv"

FILES = [
    (
        "Daily Price Arrival Report-01-12-2025 to 30-11-2026 for NCT of Delhi.csv",
        {"APMC Azadpur"}
    ),
    (
        "Daily Price Arrival Report-01-12-2025 to 30-11-2026 for Himachal Pradesh.csv",
        {"SMY Parala", "SMY Bhattakufar"}
    )
]

COLUMNS = [
    "State/UT",
    "District",
    "Market",
    "Commodity Group",
    "Commodity",
    "Variety",
    "Grade",
    "Min Price",
    "Max Price",
    "Modal Price",
    "Price Unit",
    "Arrival Quantity",
    "Arrival Unit",
    "Arrival Date",
]

def clean_number(value):
    value = (value or "").strip()

    if not value:
        return ""

    try:
        return format(
            Decimal(value.replace(",", "")),
            "f"
        )
    except InvalidOperation:
        return value


def main():

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    all_rows = []

    for filename, required_markets in FILES:

        file_path = DATA_DIR / filename

        if not file_path.exists():
            raise FileNotFoundError(
                f"Source file not found: {file_path}"
            )

        print(f"\nReading: {filename}")

        with file_path.open(
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as file:

            # Skip the report title row
            next(file, None)

            reader = csv.DictReader(file)

            if not reader.fieldnames:
                raise ValueError(
                    f"CSV headers not found: {filename}"
                )

            if not set(COLUMNS).issubset(reader.fieldnames):
                raise ValueError(
                    f"Required columns are missing in {filename}"
                )

            for row in reader:

                if row.get("Commodity", "").strip() != "Apple":
                    continue

                market = row.get("Market", "").strip()

                if market not in required_markets:
                    continue

                record = {
                    column: (row.get(column) or "").strip()
                    for column in COLUMNS
                }

                record["Arrival Date"] = datetime.strptime(
                    record["Arrival Date"],
                    "%d-%m-%Y"
                ).strftime("%Y-%m-%d")

                for column in [
                    "Min Price",
                    "Max Price",
                    "Modal Price",
                    "Arrival Quantity",
                ]:
                    record[column] = clean_number(
                        record[column]
                    )

                record["source_file"] = filename

                all_rows.append(record)

    if not all_rows:
        raise ValueError("No Apple market records found.")

    # Preserve all source records; do not aggregate arrivals
    output_columns = COLUMNS + ["source_file"]

    with OUTPUT_FILE.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=output_columns
        )

        writer.writeheader()
        writer.writerows(all_rows)

    # Market-level summary
    summary = defaultdict(
        lambda: {"rows": 0, "dates": set()}
    )

    for row in all_rows:
        market = row["Market"]
        summary[market]["rows"] += 1
        summary[market]["dates"].add(row["Arrival Date"])

    print("\nDATA PREPARATION COMPLETED")
    print("-" * 45)

    for market, values in sorted(summary.items()):

        dates = sorted(values["dates"])

        print(f"\nMarket: {market}")
        print(f"Records: {values['rows']}")
        print(f"Unique dates: {len(dates)}")
        print(f"From: {dates[0]}")
        print(f"To: {dates[-1]}")

    print("\nTotal records:", len(all_rows))
    print("Output file:", OUTPUT_FILE)


if __name__ == "__main__":
    main()