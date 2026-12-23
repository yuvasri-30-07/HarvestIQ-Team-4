"""HarvestIQ Week 2. Convert quantities and publish farmer codes only."""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import subprocess
import unicodedata

import duckdb
import numpy as np
import pandas as pd
import pandera.pandas as pa

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT.parent / "HarvestIQ-private"
KG_PER_UNIT = {"kg": 1, "boxes": 24, "crates": 20}
FARMER_TYPES = {"purchase", "collection"}
OTHER_TYPES = {"patti", "agent patti", "sale"}
EXPORT = [
    "TXN_NO", "TXN_DATE", "TYPE", "PARTY_CODE", "VARIETY", "GRADE",
    "QTY_KG", "UNIT", "RATE", "AMOUNT", "MARKET", "PAY_DATE",
    "REMARKS", "FREIGHT", "COMMISSION", "FARMER_ID",
]


class CheckFailed(ValueError):
    """Use fixed messages so errors cannot echo private field values."""


def require(condition, reason):
    if not condition:
        raise CheckFailed(reason)


def load_months(folder):
    files = sorted(Path(folder).glob("*.csv"))
    require(len(files) == 12, "Select the folder with just the 12 monthly CSVs.")
    frames = []
    for number, path in enumerate(files, 1):
        table = pd.read_csv(path, dtype="string", keep_default_na=False, encoding="utf-8-sig")
        required = (set(EXPORT) - {"QTY_KG", "FARMER_ID"}) | {
            "QTY", "PARTY_NAME", "MOBILE", "VILLAGE"
        }
        require(required.issubset(table), "A monthly export is missing required columns.")
        require(not table.empty, "One of the monthly exports is empty.")
        table["_FILE"] = number  # One-based file position in sorted order.
        table["_ROW"] = np.arange(1, len(table) + 1)
        frames.append(table)
    return pd.concat(frames, ignore_index=True)


def kilograms(raw):
    """R5 and rule 1. A supplied per-pack weight takes priority for packages."""
    unit = raw["UNIT"].str.strip().str.lower()
    factor = unit.map(KG_PER_UNIT).astype(float)
    require(factor.notna().all(), "Unrecognized or missing quantity unit.")
    qty = pd.to_numeric(raw["QTY"], errors="coerce").astype(float)
    require((np.isfinite(qty) & (qty > 0)).all(), "Invalid quantity.")
    if "KG_PER_PACK" in raw:
        override = raw["KG_PER_PACK"].astype("string").str.strip().fillna("")
        use = override.ne("")
        weight = pd.to_numeric(override, errors="coerce").astype(float)
        valid = np.isfinite(weight) & (weight > 0) & unit.isin(["boxes", "crates"])
        require((~use | valid).all(), "Invalid package weight override.")
        factor.loc[use] = weight.loc[use]
    return qty * factor


def farmer_codes(raw):
    """Resolve a missing code only if the exact private pair has one known code."""
    kind = raw["TYPE"].str.strip().str.lower()
    require(kind.isin(FARMER_TYPES | OTHER_TYPES).all(), "Unexpected transaction type.")
    farmer = kind.isin(FARMER_TYPES)
    code = raw["PARTY_CODE"].str.strip().replace("", pd.NA).where(farmer)
    known = sorted(code.dropna().unique())
    mapping = {key: f"F{i:03d}" for i, key in enumerate(known, 1)}
    pair = raw[["PARTY_NAME", "MOBILE"]].apply(lambda col: col.str.strip().fillna(""))
    complete = farmer & pair.ne("").all(axis=1)
    pairs = pair.assign(code=code).loc[complete & code.notna()]
    matches = pairs.groupby(["PARTY_NAME", "MOBILE"])["code"].agg(["nunique", "first"])
    lookup = matches.loc[matches["nunique"].eq(1), "first"].to_dict()
    missing = complete & code.isna()
    for idx in raw.index[missing]:
        code.at[idx] = lookup.get(tuple(pair.loc[idx]), pd.NA)
    ids = code.map(mapping).astype("string")
    return farmer, ids


def transform(raw):
    farmer, ids = farmer_codes(raw)
    unresolved = farmer & ids.isna()
    review = raw.loc[unresolved, ["_FILE", "_ROW"]].copy()
    review["REASON"] = "Unresolved farmer code"
    clean = raw.copy()
    clean["QTY_KG"] = kilograms(raw)
    clean["UNIT"] = "kg"
    clean["FARMER_ID"] = ids
    clean.loc[farmer, "PARTY_CODE"] = pd.NA
    # Free-text notes need review before a new value can leave the raw files.
    note_types = {"", "commission 6%", "labour 25/box", "freight 120/box", "scab", "hail marks"}
    require(clean["REMARKS"].isin(note_types).all(), "Review new remarks or a possible pack override.")
    clean = clean.loc[~unresolved, EXPORT].copy()
    for column in ["TXN_DATE", "PAY_DATE"]:
        dates = clean[column].replace("", pd.NA)
        clean[column] = pd.to_datetime(dates, format="mixed", dayfirst=True, errors="raise")
    clean["RATE"] = pd.to_numeric(clean["RATE"], errors="raise")
    retained = farmer.loc[clean.index]
    require(clean.loc[retained, "FARMER_ID"].str.fullmatch(r"F[0-9]{3,}", na=False).all(),
            "Missing or invalid farmer ID.")
    require(clean.loc[~retained, "FARMER_ID"].isna().all(), "Unexpected farmer ID.")
    require(clean.loc[retained, "PARTY_CODE"].isna().all(), "Source farmer code retained.")
    schema = pa.DataFrameSchema({
        "UNIT": pa.Column(str, pa.Check.eq("kg")),
        "QTY_KG": pa.Column(float, [pa.Check.gt(0), pa.Check(lambda s: np.isfinite(s))]),
    })
    schema.validate(clean[["UNIT", "QTY_KG"]])
    require(len(clean) + len(review) == len(raw), "Row count did not reconcile.")
    return clean.reset_index(drop=True), review.reset_index(drop=True)


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


# Exact public organization title in README.md at 5bad72b, after normalization.
# Store the title fingerprint so the code needs no private location literals.
README_TITLE_SHA256 = "52d0be6af783d35f5dbbda5e62ac4da46a50ec496ea230bb43eb699f8f330d5d"


def is_public_title(line):
    title = normalize(line.strip(" \t#*_")).replace(" – ", " - ").replace(" — ", " - ")
    return sha256(title.encode("utf-8")).hexdigest() == README_TITLE_SHA256


def privacy_check(raw):
    """Report the source, line and category only. Never print the matching value."""
    farmer = raw["TYPE"].str.strip().str.lower().isin(FARMER_TYPES)

    def values(fields):
        return {normalize(v) for field in fields if field in raw
                for v in raw.loc[farmer, field].dropna() if v.strip()}

    names = values(["PARTY_NAME"])
    addresses = values(["ADDRESS", "FARMER_ADDRESS"])
    villages = values(["VILLAGE"])
    phones = {re.sub(r"\D", "", v) for v in raw["MOBILE"].dropna() if v.strip()}
    phone_pattern = re.compile(r"(?<!\d)(?:\+?91[ .()-]*)?\d(?:[ .()-]*\d){9}(?!\d)")

    def check(text, *, source="content", readme=False):
        lines = [normalize(line) for line in text.splitlines()]

        def verify(category, terms, lines_to_check, pattern=None):
            def matches(value):
                return (any(term and term in value for term in terms)
                        or (pattern is not None and pattern.search(value)))

            # Preserve multi-line detection even if the match spans two lines.
            if matches(normalize(" ".join(lines_to_check))):
                where = next((f"line {i}" for i, line in enumerate(lines_to_check, 1)
                              if matches(line)), "across lines")
                raise CheckFailed(f"Privacy check failed | {source} | {where} | {category}")

        verify("farmer name", names, lines)
        verify("address", addresses, lines)
        verify("phone", phones, lines, phone_pattern)
        # Only the village check recognizes the one approved public title.
        # A changed title, another line, any log or any table is still checked.
        if readme:
            lines = ["[organization]" if is_public_title(line) else line for line in lines]
        verify("village", villages, lines)

    return check


def scan_project(check, root=ROOT):
    """Check the Git index and working files, including local logs."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True).stdout

    # Only return expected, public filenames in an error.
    known = {".gitignore", "README.md", "requirements.txt", "docs/DESGN.md",
             "notebooks/quantity_farmer_standardization.ipynb", "src/data_standardization.py",
             "tests/test_data_standardization.py", "reports/data_quality_note.md"}

    def inspect(rel, contents, area):
        check(rel, source=f"{area} filename")
        label = rel if rel in known else "other file"
        check(contents, source=f"{area} {label}", readme=(rel == "README.md"))

    if (root / ".git").exists():
        indexed = git("ls-files", "--cached", "-z").decode().split("\0")
        for rel in filter(None, indexed):
            require(not rel.lower().endswith((".csv", ".parquet", ".xlsx", ".pdf", ".zip")),
                    "A private or unsupported file type is staged. Review the Git index.")
            inspect(rel, git("show", ":" + rel).decode("utf-8-sig"), "Git index")

    def inspect_file(file):
        inspect(file.relative_to(root).as_posix(), file.read_text(encoding="utf-8-sig"), "Local")

    for name in [".gitignore", "README.md", "requirements.txt"]:
        file = root / name
        if file.is_file():
            inspect_file(file)
    for folder in ["src", "tests", "docs", "reports", "notebooks", "logs"]:
        for file in (root / folder).rglob("*"):
            if file.is_file() and file.suffix.lower() in {".py", ".ipynb", ".md", ".log", ".txt"}:
                inspect_file(file)
    for file in root.glob("*.log"):
        inspect_file(file)


def run(data_dir=None, output_dir=None):
    """Read the private batch once and return only aggregate results."""
    try:
        raw = load_months(data_dir or PRIVATE / "data")
        clean, review = transform(raw)
        check = privacy_check(raw)
        scan_project(check)
        csv_text = clean.to_csv(index=False, lineterminator="\n")
        review_text = review.to_csv(index=False, lineterminator="\n")
        check(csv_text, source="clean CSV")
        check(review_text, source="identity review")
        parquet = clean.to_parquet(index=False, engine="pyarrow")
        decoded = pd.read_parquet(BytesIO(parquet), engine="pyarrow")
        pd.testing.assert_frame_equal(clean, decoded, check_dtype=False)
        check(decoded.to_csv(index=False), source="clean Parquet")
        farmer = raw["TYPE"].str.strip().str.lower().isin(FARMER_TYPES)
        summary = {
            "Monthly files": int(raw["_FILE"].nunique()),
            "Input rows": len(raw),
            "Retained rows": len(clean),
            "Rows for private review": len(review),
            "Farmer rows received": int(farmer.sum()),
            "Farmer rows with codes": int(clean["FARMER_ID"].notna().sum()),
            "Distinct farmer codes": int(clean["FARMER_ID"].nunique()),
            "Retained quantity (kg)": float(clean["QTY_KG"].sum()),
        }
        out = Path(output_dir or PRIVATE / "clean_data").resolve()
        require(not out.is_relative_to(ROOT), "Select an output folder outside the repository.")
        out.mkdir(parents=True, exist_ok=True)
        target = out / "cleaned_apple_data.parquet"
        target.write_bytes(parquet)
        with duckdb.connect(":memory:") as db:
            count, kg = db.execute(
                "SELECT count(*), sum(QTY_KG) FROM read_parquet(?) WHERE UNIT = 'kg'",
                [str(target)]
            ).fetchone()
        require(count == len(clean) and np.isclose(kg, clean["QTY_KG"].sum()),
                "Parquet verification failed.")
        log = "\n".join(f"{key} = {value}" for key, value in summary.items()) + "\n"
        check(log, source="validation log")
        (out / "cleaned_apple_data.csv").write_bytes(csv_text.encode())
        (out / "identity_review.csv").write_bytes(review_text.encode())
        (out / "validation.log").write_bytes(log.encode())
        return summary
    except CheckFailed:
        raise
    except Exception:
        raise CheckFailed("Run stopped. Check input format, dependencies and Git files privately.") from None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="Folder with the 12 private monthly CSVs.")
    args = parser.parse_args()
    try:
        for label, value in run(args.data_dir).items():
            print(f"{label} = {value}")
    except CheckFailed as exc:
        raise SystemExit(str(exc)) from None
