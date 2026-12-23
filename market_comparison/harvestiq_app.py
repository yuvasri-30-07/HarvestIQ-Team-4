"""HarvestIQ | Net realisation and gross price.

Run locally with python harvestiq_app.py or python -m streamlit run harvestiq_app.py.
Supply twelve CSVs through the app or put them in a nearby data directory.
This file contains both the calculation engine and the native Streamlit views.
It has no dependency on the earlier HTML file, notebook or project modules.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal as D, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import subprocess
import sys

import altair as alt
import duckdb
import pandas as pd
import pandera.pandas as pa
import pyarrow as arrow
import pyarrow.parquet as pq
import streamlit as st


# 1. Project vocabulary. No unrecognised labels are displayed or exported.
HERE = Path(__file__).resolve().parent
MARKETS = ("Azadpur", "Parala", "CA store", "Chandigarh", "Bhattakufar")
METRICS = ("Net realisation (₹/kg)", "Gross price (₹/kg)")
MARKET_ALIAS = {"Delhi Azadpur": "Azadpur", "Shimla (Bhattakufar)": "Bhattakufar"}
VARIETIES = ("Royal Delicious", "Gala", "Golden", "Granny Smith", "Red Gold", "Royal Gala")
VARIETY_ALIAS = {"Royal": "Royal Delicious", "RD": "Royal Delicious",
                 "Delicious": "Royal Delicious", "Galla": "Gala", "Granny": "Granny Smith",
                 "GS": "Granny Smith", "RG": "Red Gold"}
SIZES = ("EL", "XL", "L", "M", "S", "ES", "Pittu")
SIZE_ALIAS = {"Medium": "M", "Large": "L", "Extra Large": "EL",
              "Small": "S", "Extra Small": "ES", "Pitto": "Pittu"}
SALES = {"sale", "patti", "agent patti"}
FIELDS = ("TXN_NO", "TXN_DATE", "TYPE", "PARTY_NAME", "VARIETY", "GRADE", "QTY", "UNIT",
          "RATE", "AMOUNT", "MARKET", "FREIGHT", "COMMISSION", "REMARKS")
NET, GROSS = METRICS
COST = "Deductions (₹/kg)"
FEES = ["Commission (₹/kg)", "Freight (₹/kg)", "Labour (₹/kg)"]
EXAMPLE = ("2026-08-24", "Royal Delicious", "M")
VALUE_SCALE = 10_000  # Keep four decimal places in rupees until the display step.
COLUMNS = ["market", "month", "week", "variety", "size", "flagged", "lots", "kg",
           "net", "gross", "commission", "freight", "labour"]


class InputError(ValueError):
    """Fixed messages avoid exposing the record that triggered a failure."""


def require(condition, message):
    if not condition:
        raise InputError(message)


# 2. Convert quantities and rates, then apply charge precedence.
def decimal(value):
    try:
        x = D(str(value).strip())
    except (ValueError, InvalidOperation):
        return None
    return x if x.is_finite() else None


def rate_per_kg(rate):
    """BRD rule 2. The unit of the price is independent of the unit of QTY."""
    n = decimal(rate)
    if n is None or n <= 0 or n > 5000:
        return None
    return n if n < 300 else n / 24


def kg_for(qty, unit, pack=""):
    n = decimal(qty)
    u = unit.strip().lower()
    factor = {"kg": D(1), "boxes": D(24), "crates": D(20)}.get(u)
    if str(pack).strip():
        factor = decimal(pack) if u in ("boxes", "crates") else None
    require(n is not None and n > 0 and factor is not None and factor > 0,
            "Unexpected quantity or packaging weight. Review the input privately.")
    return n * factor


def freight_rate(token):
    """Return INR per kg. A bare 120 means INR 120 per 24 kg, per contributor instruction."""
    token = re.sub(r"\s+", "", token.lower())
    if not token:
        return None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)/(kg|box)", token)
    if m:
        return D(m[1]) / (24 if m[2] == "box" else 1)
    require(decimal(token) == 120, "Unrecognised freight basis. Do not impute it.")
    return D(120) / 24


def commission_rate(token):
    token = token.strip()
    if not token:
        return None
    number = decimal(token.removesuffix("%"))
    require(number is not None and 0 <= number <= 100
            and (token.endswith("%") or number == 6), "Review unlabelled commission.")
    return number / 100


def deductions(market, charge, pct, note):
    """Choose each charge separately. Explicit column > note > permitted market default."""
    fre, com = freight_rate(charge), commission_rate(pct)
    mf = re.search(r"\bfreight\s+(\d+(?:\.\d+)?\s*/\s*(?:kg|box))\b", note, re.I)
    mc = re.search(r"\bcommission\s+(\d+(?:\.\d+)?\s*%)", note, re.I)
    nf = freight_rate(mf[1]) if mf else None
    nc = commission_rate(mc[1].replace(" ", "")) if mc else None
    flags = {
        "freight_conflict": int(fre is not None and nf is not None and fre != nf),
        "commission_conflict": int(com is not None and nc is not None and com != nc),
        "freight_from_note": int(fre is None and nf is not None),
        "commission_from_note": int(com is None and nc is not None),
        "bare_120": int(charge.strip() == "120"),
        "bare_6": int(pct.strip() == "6")
    }
    if fre is None:
        fre = nf
    if fre is None:
        default = {"Azadpur": 120, "Parala": 40, "Bhattakufar": 40}.get(market)
        if default is not None:
            fre = D(default) / 24
            flags["freight_default"] = 1
    if com is None:
        com = nc
    if com is None:
        com = D("0.06") if market == "Azadpur" else D("0.05")
        flags["commission_default"] = 1
    # "labour 25/box" confirms the charge. Do not add it twice.
    return fre, com, D(25) / 24, flags


def fixed(x):
    return int((x * VALUE_SCALE).to_integral_value(rounding=ROUND_HALF_UP))


def measure(row, counts):
    market = MARKET_ALIAS.get(row.MARKET.strip(), row.MARKET.strip())
    variety = VARIETY_ALIAS.get(row.VARIETY.strip(), row.VARIETY.strip())
    size = SIZE_ALIAS.get(row.GRADE.strip(), row.GRADE.strip())
    require(market in MARKETS and variety in VARIETIES and size in SIZES,
            "Unmapped market, variety or size. Extend the approved labels first.")
    kg = kg_for(row.QTY, row.UNIT, getattr(row, "KG_PER_PACK", ""))
    require(kg == int(kg), "Review fractional weights before using integer kg totals.")
    rate = rate_per_kg(row.RATE)
    if rate is None:
        counts["unpriced"] += 1
        return None
    counts["priced"] += 1
    freight, pct, labour, flags = deductions(market, row.FREIGHT, row.COMMISSION, row.REMARKS)
    counts.update(flags)
    gross = rate * kg
    units = kg if decimal(row.RATE) < 300 else kg / 24
    amount = decimal(row.AMOUNT)
    flagged = amount is None or abs(amount - gross) > D("0.50") + D("0.005") * units
    counts["amount_review"] += int(flagged)
    net = freight_value = None
    g, c, l = fixed(gross), fixed(gross * pct), fixed(kg * labour)
    if freight is None:
        counts["no_freight"] += 1
    else:
        freight_value = fixed(freight * kg)
        net = g - c - l - freight_value
        counts["paired"] += 1
        counts["paired_review"] += int(flagged)
    dt = row.TXN_DATE.date()
    start = dt - timedelta(days=dt.weekday())
    return (market, dt.strftime("%Y-%m"), start.isoformat(), variety, size, int(flagged), 1,
            int(kg), net, g, c, freight_value, l)


# 3. Clean the private register, validate it and group it in memory.
def make_payload(frame):
    """Exclude exact copies/test entries before separating sales and non-sales."""
    counts = Counter(raw_rows=len(frame))
    frame = frame.drop_duplicates().copy()
    counts["copies"] = counts["raw_rows"] - len(frame)
    demo = frame["PARTY_NAME"].str.contains(r"demo|test", case=False, na=False)
    counts["test_rows"] = int(demo.sum())
    frame = frame.loc[~demo].copy()
    require(frame.TXN_NO.ne("").all() and not frame.TXN_NO.duplicated().any(),
            "Unresolved transaction duplicates. Reconcile privately before comparison.")
    kinds = frame.TYPE.str.strip().str.lower()
    require(kinds.isin(SALES | {"purchase", "collection"}).all(),
            "Review unrecognised transaction types privately.")
    sale_mask = kinds.isin(SALES)
    counts["non_sales"] = int((~sale_mask).sum())
    counts["sales"] = int(sale_mask.sum())
    selected = [col for col in FIELDS if col not in ("PARTY_NAME", "TXN_NO")]
    if "KG_PER_PACK" in frame:
        selected.append("KG_PER_PACK")
    frame = frame.loc[sale_mask, selected].copy()
    # Read ISO dates independently. Generic day-first inference can swap their month and day.
    text = frame.TXN_DATE.str.strip()
    parsed = pd.to_datetime(text, format="%Y-%m-%d", errors="coerce")
    for fmt in ("%d-%m-%Y", "%d/%m/%y", "%d-%b-%y"):
        parsed = parsed.fillna(pd.to_datetime(text, format=fmt, errors="coerce"))
    frame["TXN_DATE"] = parsed
    require(frame.TXN_DATE.notna().all(), "Unresolved sale dates. Do not invent a week.")
    counts["months"] = int(frame.TXN_DATE.dt.to_period("M").nunique())
    rows = []
    for row in frame.itertuples(index=False):
        m = measure(row, counts)
        if m is not None:
            rows.append(m)
    require(rows and counts["paired"] > 0, "No sales have both a valid rate and known freight.")
    require(counts["raw_rows"] == sum(counts[k] for k in
            ("copies", "test_rows", "non_sales", "unpriced", "no_freight", "paired")),
            "Input reconciliation failed.")
    safe = pd.DataFrame(rows, columns=COLUMNS)
    for field in ("freight", "net"):
        safe[field] = safe[field].astype("Int64")
    schema = pa.DataFrameSchema({"kg": pa.Column(int, pa.Check.gt(0), coerce=True),
                                 "gross": pa.Column(int, pa.Check.gt(0), coerce=True)})
    schema.validate(safe[["kg", "gross"]])
    # No names, source IDs, remarks or transaction-level rows go into the report.
    data = arrow.BufferOutputStream()
    pq.write_table(arrow.Table.from_pandas(safe, preserve_index=False), data)
    private_table = pq.read_table(arrow.BufferReader(data.getvalue()))
    with duckdb.connect(":memory:") as db:
        db.register("measures", private_table)
        groups = db.execute("""
            SELECT market, month, week, variety, size, flagged, sum(lots), sum(kg),
                   sum(net), sum(gross), sum(commission), sum(freight), sum(labour)
            FROM measures
            GROUP BY market, month, week, variety, size, flagged, (net IS NULL)
            ORDER BY 1, 2, 3, 4, 5, 6, 9 NULLS LAST
        """).fetchall()
    result = pd.DataFrame(groups, columns=COLUMNS)
    for name in ("net", "freight"):
        result[name] = result[name].astype("Int64")
    return result, counts


# 4. Read exactly one batch. Keep raw data out of caches, logs and downloads.
def local_sources():
    """Check specific local folders only. Ignore .ipynb_checkpoints and other subfolders."""
    choices = {}
    folders = [
        ("data beside this script", HERE / "data"),
        ("data beside the project", HERE.parent / "data"),
        ("Downloads / Quantity / data", Path.home() / "Downloads" / "Quantity" / "data"),
        ("HarvestIQ-private / data", HERE.parent / "HarvestIQ-private" / "data"),
    ]
    seen = set()
    for label, folder in folders:
        try:
            folder = folder.resolve()
            if folder in seen or not folder.is_dir():
                continue
            seen.add(folder)
            files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".csv")
            if len(files) == 12:
                choices[label] = files
        except OSError:
            continue
    return choices


def read_batch(blobs):
    """CSV bytes can come from the local folder or the Streamlit file picker."""
    require(len(blobs) == 12, "Choose the twelve original monthly CSV files together.")
    require(len({sha256(b).digest() for b in blobs}) == 12, "The same register appears twice.")
    frames = []
    for blob in blobs:
        frame = pd.read_csv(BytesIO(blob), dtype="string", keep_default_na=False, encoding="utf-8-sig")
        require(not frame.empty and set(FIELDS).issubset(frame), "Check the CSV headers and file format.")
        frames.append(frame)
    register = pd.concat(frames, ignore_index=True).fillna("")
    groups, counts = make_payload(register)
    require(counts["months"] == 12, "Expected sales in twelve distinct months. Check the batch.")
    return groups, counts


def reset_filters():
    for name in ("month", "variety", "size", "week"):
        st.session_state[name] = ""
    st.session_state["strict"] = False


def read_source():
    uploads = []
    folders = local_sources()
    manual = "Choose CSV files"
    with st.expander("Data source · 12 monthly CSVs", expanded=not folders):
        if folders:
            choice = st.radio("Read from", [*folders, manual], horizontal=True, key="source")
        else:
            choice = manual
        if choice == manual:
            uploads = st.file_uploader("Select all 12 original monthly registers", type="csv",
                                       accept_multiple_files=True, key="files")
            st.caption("Select the 12 CSVs together on this computer. Collapse this panel to see more of the chart.")
        else:
            st.caption("Reading the selected folder on this computer. Subfolders are ignored.")
    if choice == manual and len(uploads) != 12:
        st.info(f"{len(uploads)} of 12 CSVs selected. Choose one register per month to start.")
        st.stop()

    try:
        blobs = ([f.getvalue() for f in uploads] if choice == manual
                 else [p.read_bytes() for p in folders[choice]])
        # A session holds only the aggregate groups and their content fingerprints.
        signature = tuple(sorted(sha256(b).digest() for b in blobs))
        if st.session_state.get("batch_id") != signature:
            with st.spinner("Checking quantities, charges and dates…"):
                groups, counts = read_batch(blobs)
            st.session_state["batch"] = (groups, counts)
            st.session_state["batch_id"] = signature
            reset_filters()
            st.session_state.pop("pair", None)
            st.session_state.pop("pair_strict", None)
        return st.session_state["batch"]
    except InputError as exc:
        st.error(str(exc))
    except Exception:
        # Do not echo a parser traceback or a private record in the UI.
        st.error("Could not validate this batch. Check the original UTF-8 CSVs and installed versions.")
    st.stop()


# 5. Common calculations for market cards, tables, charts and CSV exports.
def rates(rows):
    """Both prices use the same sales. Divide total rupees by kg once per group."""
    paired = rows[rows.net.notna()]
    kg = int(paired.kg.sum())
    sales = int(paired.lots.sum())

    def per_kg(field):
        return int(paired[field].sum()) / (VALUE_SCALE * kg) if kg else float("nan")

    net, gross = per_kg("net"), per_kg("gross")
    return {
        NET: net, GROSS: gross, COST: gross - net,
        FEES[0]: per_kg("commission"), FEES[1]: per_kg("freight"), FEES[2]: per_kg("labour"),
        "Sales": sales, "kg": kg,
        "Missing freight": int(rows.lots.sum()) - sales,
        "Amount flags": int(paired.loc[paired.flagged == 1, "lots"].sum()),
    }


def compare(rows, order=MARKETS):
    return pd.DataFrame([{"Market": m, **rates(rows[rows.market == m])} for m in order])


def same_week_options(rows):
    both = rows[rows.market.isin(MARKETS[:2]) & rows.net.notna()]
    counts = both.groupby(["week", "variety", "size"]).market.nunique()
    return list(counts[counts.eq(2)].index)


def money(number):
    return "—" if pd.isna(number) else f"₹{number:,.2f}"


def month_label(value):
    return date.fromisoformat(value + "-01").strftime("%b %Y") if value else "All months"


def week_label(value):
    if not value:
        return "All weeks"
    first = date.fromisoformat(value)
    last = first + timedelta(days=6)
    first_label = str(first.day) if first.month == last.month else f"{first.day} {first:%b}"
    return f"{first_label}–{last.day} {last:%b %Y}"


def pair_label(key):
    return f"{week_label(key[0])}  ·  {key[1]}  ·  {key[2]}"


def show_prices(table):
    view = table[["Market", NET, GROSS, *FEES, "Sales", "kg"]].copy()
    view.columns = ["Market", "Net realisation", "Gross price", "Commission",
                    "Freight", "Labour", "Sales", "kg"]
    for name in view.columns[1:6]:
        view[name] = view[name].map(money)
    for name in ["Sales", "kg"]:
        view[name] = view[name].map(lambda n: f"{n:,}")
    st.table(view, hide_index=True, border="horizontal")
    st.caption("All prices and charges are in ₹/kg. A dash means there were no comparable sales.")


def contrast(table):
    """Compare the first two markets without rounding their prices first."""
    a, b = table.iloc[0], table.iloc[1]
    if not a["Sales"] or not b["Sales"]:
        st.info("Choose a selection with eligible sales in both Azadpur and Parala to compare them.")
        return
    lines = []
    for column, name in [(NET, "Net realisation"), (GROSS, "Gross price")]:
        delta = a[column] - b[column]
        market = MARKETS[0] if delta > 0 else MARKETS[1]
        if abs(delta) < 0.005:
            lines.append(f"{name} differed by less than half a paisa per kg.")
        else:
            lines.append(f"{name} was **{money(abs(delta))}/kg higher in {market}**.")
    st.success("  \n".join(lines))
    st.caption(f"Deductions per kg · Azadpur {money(a[COST])}  /  Parala {money(b[COST])}. "
               "Differences use unrounded prices.")


def price_chart(table):
    """Native interactive Altair chart with two labelled bars per market."""
    labels = ["Net realisation", "Gross price"]
    long = table.melt(id_vars=["Market", "Sales", "kg"], value_vars=list(METRICS),
                      var_name="Measure", value_name="Price")
    long["Measure"] = long["Measure"].map(dict(zip(METRICS, labels)))
    long = long.dropna(subset=["Price"])
    low = min(0.0, float(long.Price.min()) * 1.16)
    high = max(1.0, float(long.Price.max()) * 1.15)
    base = alt.Chart(long).encode(
        y=alt.Y("Market:N", sort=list(MARKETS), title=None,
                scale=alt.Scale(paddingInner=0.28, paddingOuter=0.15),
                axis=alt.Axis(labelFontSize=13, ticks=False, domain=False, labelPadding=10)),
        yOffset=alt.YOffset("Measure:N", sort=labels, scale=alt.Scale(paddingInner=0.2)),
        x=alt.X("Price:Q", title="Price per kg (₹)", scale=alt.Scale(domain=[low, high])),
        tooltip=["Market:N", "Measure:N", alt.Tooltip("Price:Q", title="₹/kg", format=".2f"),
                 alt.Tooltip("Sales:Q", format=","), alt.Tooltip("kg:Q", format=",")],
    )
    bars = base.mark_bar(cornerRadiusEnd=3, height=12).encode(
        color=alt.Color("Measure:N", scale=alt.Scale(domain=labels, range=["#067760", "#d1843c"]),
                        legend=alt.Legend(title=None, orient="top", labelFontSize=13)))
    text = base.mark_text(align="left", dx=5, fontSize=13, fontWeight=600).encode(
        text=alt.Text("Price:Q", format=".2f"))
    chart = (bars + text).properties(height=max(140, long.Market.nunique() * 62))
    st.altair_chart(chart, width="stretch")


def csv_download(table, filename, **filters):
    export = table.copy()
    for column, value in filters.items():
        export[column] = value or "All"
    st.download_button("Export summary CSV", data=export.to_csv(
        index=False, float_format="%.6f").encode("utf-8-sig"), file_name=filename,
        mime="text/csv", on_click="ignore", key=filename, icon=":material/download:")



# 6. Markets page.
def markets_page(groups):
    st.subheader("Net realisation vs gross price")
    with st.container(border=True):
        m, v, s, w = st.columns([1.1, 1.3, 0.8, 1.4])
        month = m.selectbox("Month", ["", *sorted(groups.month.unique())],
                            format_func=month_label, key="month")
        variety = v.selectbox("Variety", ["", *VARIETIES],
                              format_func=lambda x: x or "All varieties", key="variety")
        size = s.selectbox("Size", ["", *SIZES],
                           format_func=lambda x: x or "All sizes", key="size")
        rows = groups if not month else groups[groups.month == month]
        weeks = ["", *sorted(rows.week.unique())]
        if st.session_state.get("week") not in weeks:
            st.session_state["week"] = ""
        week = w.selectbox("Week", weeks, format_func=week_label, key="week")
        for field, value in [("variety", variety), ("size", size), ("week", week)]:
            if value:
                rows = rows[rows[field] == value]
        flagged = rates(rows)["Amount flags"]
        left, right = st.columns([3, 1], vertical_alignment="center")
        strict = left.checkbox(f"Exclude bills with amount mismatches ({flagged:,})", key="strict")
        right.button("Reset filters", on_click=reset_filters, width="stretch")
        if month and week:
            st.caption("Only days inside both the selected month and the selected week are included.")

    if strict:
        rows = rows[rows.flagged == 0]
    totals = rates(rows)
    table = compare(rows)
    if not totals["Sales"]:
        st.info("No comparable sales. Broaden a filter or clear the amount check.")
    else:
        with st.container(key="kpis"):
            a, b, c, d = st.columns(4)
            a.metric(NET, money(totals[NET]), help="After commission, freight and labour.", border=True)
            b.metric(GROSS, money(totals[GROSS]), help="Before deductions.", border=True)
            c.metric(COST, money(totals[COST]), border=True)
            d.metric("Sales compared", f"{totals['Sales']:,}", border=True)
        st.caption(f"{totals['kg']:,} kg in both calculations  ·  "
                   + ("Reconciled bills only" if strict else "Rate-based estimates"))
        with st.container(border=True):
            st.markdown("#### Market prices per kg")
            price_chart(table)
            contrast(table)
        with st.container(border=True):
            st.markdown("#### What came off the gross price?")
            show_prices(table)
            csv_download(table, "Market-comparison.csv", Month=month, Variety=variety, Size=size,
                         Week=week, **{"Amount filter": "Reconciled" if strict else "All"})

    if totals["Missing freight"]:
        where = ", ".join(f"{r['Market']} {r['Missing freight']}" for _, r in table.iterrows()
                          if r["Missing freight"])
        st.warning(f"{totals['Missing freight']:,} priced sales lack freight ({where}). "
                   "Both prices exclude them so the weights match.")
    st.caption("Market averages can cover different fruit and dates. Use Matched weeks for a "
               "like-for-like comparison. Net estimates proceeds after charges. Check payments separately.")


# 7. Matched weeks page. This view has independent filters.
def show_pair_card(record):
    with st.container(border=True):
        st.markdown(f"#### {record['Market']}")
        n = int(record["Sales"])
        st.caption(f"{n:,} {'sale' if n == 1 else 'sales'}  ·  {record['kg']:,} kg")
        left, right = st.columns(2)
        left.metric(NET, money(record[NET]))
        right.metric(GROSS, money(record[GROSS]))
        st.table(pd.DataFrame({
            "Charge": ["Commission", "Freight", "Labour", "Total deductions"],
            "₹/kg": [money(record[col]) for col in [*FEES, COST]]}),
            hide_index=True, border="horizontal")


def show_worked_sale(rows):
    """Use the actual grouped amounts. Only show a single-sale example when available."""
    example = rows[rows.market.eq("Azadpur") & rows.net.notna()]
    if example.lots.sum() != 1:
        return
    sale = example.iloc[0]
    kg = int(sale.kg)
    total = {k: int(sale[k]) / VALUE_SCALE for k in ("gross", "commission", "freight", "labour", "net")}
    boxes = kg / 24
    with st.container(border=True):
        st.markdown("#### One Azadpur sale, line by line")
        st.caption(f"{kg:,} kg ÷ 24 = {boxes:g} equivalent boxes. "
                   "The unit costs below come from this sale.")
        rows_out = [
            ("Gross value", f"{boxes:g} × {money(total['gross'] / boxes)} per equivalent box", money(total["gross"])),
            ("Commission", f"{100 * total['commission'] / total['gross']:g}% of gross", "−" + money(total["commission"])),
            ("Freight", f"{kg:,} kg × {money(total['freight'] / kg)}/kg", "−" + money(total["freight"])),
            ("Labour", f"{boxes:g} × ₹25", "−" + money(total["labour"])),
            ("Net proceeds", "Gross value less all three charges", money(total["net"])),
            (NET, f"{money(total['net'])} ÷ {kg:,} kg", money(total["net"] / kg)),
            (GROSS, f"{money(total['gross'])} ÷ {kg:,} kg", money(total["gross"] / kg)),
        ]
        st.table(pd.DataFrame(rows_out, columns=["Stage", "Calculation", "Value"]),
                 hide_index=True, border="horizontal")


def select_example():
    st.session_state["pair"] = pair_label(EXAMPLE)


def matched_page(groups):
    st.subheader("Same variety, size and week")
    st.caption("Azadpur and Parala  ·  Full Monday–Sunday weeks  ·  Independent of the Markets filters")
    with st.container(border=True):
        strict = st.checkbox("Exclude bills with amount mismatches", key="pair_strict")
        rows = groups[groups.flagged == 0] if strict else groups
        choices = {pair_label(k): k for k in same_week_options(rows)}
        if not choices:
            st.info("There are no common weeks for this selection.")
            return
        example = pair_label(EXAMPLE)
        if st.session_state.get("pair") not in choices:
            st.session_state["pair"] = example if example in choices else next(iter(choices))
        selector, button = st.columns([3, 1], vertical_alignment="bottom")
        chosen = selector.selectbox("Common week · variety · size", list(choices), key="pair")
        button.button("August example", on_click=select_example,
                      disabled=example not in choices, width="stretch")
        st.caption(f"{len(choices)} matched combinations across both markets.")

    week, variety, size = choices[chosen]
    fruit = rows[(rows.variety == variety) & (rows["size"] == size) & rows.market.isin(MARKETS[:2])]
    selected = fruit[fruit.week == week]
    table = compare(selected, MARKETS[:2])
    contrast(table)
    if table.Sales.min() == 1:
        st.info("At least one market has a single sale. This week alone cannot establish a season-wide advantage.")
    if table["Amount flags"].sum():
        st.warning(f"{table['Amount flags'].sum()} bills in this comparison need an amount check.")
    for slot, (_, record) in zip(st.columns(2), table.iterrows()):
        with slot:
            show_pair_card(record)
    csv_download(table, "Matched-week.csv", Week=week, Variety=variety, Size=size,
                 **{"Amount filter": "Reconciled" if strict else "All"})

    month = week[:7]
    st.markdown("#### All sales of the same variety and size in " + month_label(month))
    st.caption("This is the calendar month containing the Monday. It can include sales from other weeks.")
    show_prices(compare(fruit[fruit.month == month], MARKETS[:2]))
    if (week, variety, size) == EXAMPLE:
        show_worked_sale(selected)



# 8. The dashboard and the downloadable decision log share these definitions.
RULES = [
    (NET, "Subtract commission, freight and labour from the gross value of each sale. "
          "Divide the sum of the resulting proceeds by the corresponding kg."),
    (GROSS, "Divide total gross value before deductions by the same kg used for net realisation. "
            "A larger sale carries more weight. Gross comes from the society’s registers."),
    ("Market order", "Keep Azadpur, Parala, CA store, Chandigarh and Bhattakufar in that order. "
                     "CA store remains separate. The order does not rank performance."),
    ("Quantity and rate", "A box is 24 kg and a crate is 20 kg unless a pack weight is stated. "
                          "A positive rate below ₹300 is per kg. Divide rates from ₹300 to ₹5,000 "
                          "inclusive by 24. Set other rates aside."),
    ("Charge precedence", "Use the column first, then an explicit charge in remarks, then the market "
                          "default. Interpret bare freight 120 as ₹120 per box and bare commission 6 "
                          "as 6% of gross. Each column takes priority independently."),
    ("Deductions", "Default commission is 6% in Azadpur and 5% elsewhere. Default freight per box is "
                   "₹120 in Azadpur and ₹40 in Parala and Bhattakufar. Charge labour once at ₹25 per box. "
                   "Use kg divided by 24 for box-based deductions, including consignments in crates."),
    ("Missing freight", "CA store and Chandigarh have no default freight. Exclude unresolved freight "
                        "from both prices and record the affected sales separately."),
    ("Bill check", "Flag missing amounts and differences from calculated gross above ₹0.50 plus "
                   "₹0.005 per pricing unit. The optional filter omits flagged bills from both prices. "
                   "This tolerance is an analysis assumption."),
    ("Matched weeks", "Read year-first and day-first dates separately. Compare the same variety and "
                      "size within a Monday–Sunday week with sales in both markets. A month filter "
                      "on Markets only includes days in that calendar month."),
    ("Labels and privacy", "Royal, RD and Delicious map to Royal Delicious. Medium maps to M. Keep EL "
                           "and XL distinct. Only approved categories, calendar periods, counts and "
                           "aggregated quantities and amounts appear in the report."),
]


def log_tables(counts):
    remaining = counts["raw_rows"]
    checks = [("Original monthly registers", 0, remaining)]
    for description, key in [
        ("Exact duplicates", "copies"), ("Test or demo", "test_rows"),
        ("Purchases and collections", "non_sales"), ("Rates outside rule 2", "unpriced"),
        ("Missing freight", "no_freight"), ("Optional bill filter", "paired_review"),
    ]:
        remaining -= counts[key]
        checks.append((description, counts[key], remaining))
    charges = [
        ("Bare 120 or 6", counts["bare_120"], counts["bare_6"]),
        ("Column over conflicting note", counts["freight_conflict"], counts["commission_conflict"]),
        ("From remarks", counts["freight_from_note"], counts["commission_from_note"]),
        ("Market default", counts["freight_default"], counts["commission_default"]),
    ]
    return (pd.DataFrame(checks, columns=["Register check", "Set aside", "Remaining"]),
            pd.DataFrame(charges, columns=["Charge check", "Freight", "Commission"]))


def markdown_table(table):
    lines = ["| " + " | ".join(table.columns) + " |", "|" + "---|" * len(table.columns)]
    for row in table.itertuples(index=False, name=None):
        lines.append("| " + " | ".join(map(str, row)) + " |")
    return "\n".join(lines)


def log_document(reference, audit, charges, period, matched_count):
    view = reference[["Market", NET, GROSS, COST, "Sales", "kg"]].copy()
    for col in [NET, GROSS, COST]:
        view[col] = view[col].map(money)
    parts = ["# HarvestIQ | Market comparison decision log", period, markdown_table(view)]
    for i, (heading, body) in enumerate(RULES, 1):
        parts.extend([f"### {i:02d} · {heading}", body])
    parts.extend([f"**{matched_count} shared week, variety and size combinations.**",
                  "## Coverage and exceptions", markdown_table(audit), markdown_table(charges),
                  "Basis • HarvestIQ BRD v1.0, rules 1, 2, 4 and 6. Bare charge units and column "
                  "precedence follow the contributor’s working assumptions."])
    return "\n\n".join(parts) + "\n"


def decision_page(groups, counts, period):
    st.subheader("How the comparison is built")
    st.caption("Full-period reference. The other tabs’ filters leave these figures unchanged.")
    reference = compare(groups)
    audit, charges = log_tables(counts)
    matched_count = len(same_week_options(groups))
    show_prices(reference)
    st.download_button("Download decision log", log_document(
        reference, audit, charges, period, matched_count).encode("utf-8"),
        file_name="decision_log.md", mime="text/markdown", on_click="ignore", icon=":material/download:")
    for i in range(0, len(RULES), 2):
        for n, (cell, (title, body)) in enumerate(zip(st.columns(2), RULES[i:i + 2]), i + 1):
            with cell.container(border=True):
                st.markdown(f"**{n:02d} · {title}**")
                st.write(body)
    st.markdown("#### Coverage and exceptions")
    st.table(audit, hide_index=True, border="horizontal")
    st.caption(f"{counts['amount_review']:,} priced sales triggered the bill check. "
               f"{counts['paired_review']:,} are in the default comparison. "
               f"The two markets share {matched_count} week, variety and size combinations.")
    st.table(charges, hide_index=True, border="horizontal")
    st.caption("Charge checks may overlap. Source · HarvestIQ BRD v1.0, rules 1, 2, 4 and 6.")


# 9. Streamlit layout. CSS only sets colours, spacing and print behaviour.
def main():
    st.set_page_config(page_title="HarvestIQ | Apple sales", page_icon="🍎", layout="wide")
    st.html("""
    <style>
    .stMainBlockContainer {max-width:1200px; padding-top:3.7rem; padding-bottom:2.8rem}
    .st-key-brand {background:#0c3c33; padding:1rem 1.35rem 1.1rem; min-height:4.5rem; border-radius:14px}
    .st-key-brand h2,.st-key-brand p {color:#ffffff !important; margin:0; padding:0}
    .st-key-brand h2 {font-size:1.6rem; letter-spacing:-0.6px}
    .st-key-brand [data-testid="stHeading"] {padding:0; margin:0}
    .st-key-brand [data-testid="stHorizontalBlock"] {align-items:center}
    .st-key-brand [data-testid="stIconMaterial"] {color:#efb970}
    [data-testid="stTabs"] [role="tab"][aria-selected="true"] p {color:#06816a}
    [data-baseweb="tab-highlight"] {background-color:#06816a}
    .st-key-kpis [data-testid="stColumn"]:first-child [data-testid="stTooltipIcon"] svg {fill:white}
    @media(max-width:650px){.st-key-brand{min-height:6.3rem}.st-key-brand p{font-size:0.9rem}}

    .st-key-kpis [data-testid="stColumn"]:first-child [data-testid="stMetric"]{
        background:#066752; color:white; border-color:#066752}
    .st-key-kpis [data-testid="stColumn"]:first-child [data-testid="stMetric"] *{color:white}
    .st-key-kpis [data-testid="stColumn"]:nth-child(2) [data-testid="stMetricValue"]{color:#c37127}
    [data-testid="stMetricValue"]{font-weight:650; font-size:1.8rem}
    [data-testid="stTabs"] button[role="tab"] p {font-weight:650}
    [data-testid="stTable"] td:nth-child(2){font-weight:650}
    @media print{
        .stApp, .stMain, [data-testid="stAppViewContainer"]{overflow:visible !important; height:auto !important}
        header, [data-testid="stDownloadButton"], [data-testid="stButton"],
        [data-testid="stExpander"]{display:none !important}
        [data-testid="stTable"], [data-testid="stMetric"] {break-inside:avoid}
        * {print-color-adjust:exact}
    }
    </style>
    """)
    with st.container(key="brand"):
        left, right = st.columns([1.6, 1], vertical_alignment="center")
        left.markdown("## :material/energy_savings_leaf: HarvestIQ")
        right.markdown("Apple sales  ·  Net realisation & gross price")

    groups, counts = read_source()
    period = f"{month_label(groups.month.min())} – {month_label(groups.month.max())}"
    st.caption(f"{period}  ·  {counts['months']} monthly registers  ·  INR per kilogram")
    markets, matched, log = st.tabs(["Markets", "Matched weeks", "Decision log"])
    with markets:
        markets_page(groups)
    with matched:
        matched_page(groups)
    with log:
        decision_page(groups, counts, period)
    st.caption("HarvestIQ  /  Internal analysis  ·  Ctrl+P to print the current page")


if __name__ == "__main__":
    if st.runtime.exists():
        main()
    else:
        # Running the file from a terminal or VS Code starts a local Streamlit server.
        command = [sys.executable, "-m", "streamlit", "run", str(Path(__file__).resolve()),
                   "--server.address=127.0.0.1", "--browser.serverAddress=127.0.0.1",
                   "--browser.gatherUsageStats=false", "--theme.primaryColor=#087560",
                   "--logger.level=warning", "--server.headless=false"]
        try:
            raise SystemExit(subprocess.call(command))
        except KeyboardInterrupt:
            pass
