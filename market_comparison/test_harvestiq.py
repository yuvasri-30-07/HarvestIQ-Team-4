"""Synthetic checks for the standalone Streamlit app. Run python -m unittest -v test_harvestiq."""
import unittest
from decimal import Decimal as D

import pandas as pd

from harvestiq_app import (
    InputError, MARKETS, METRICS, RULES, read_batch, commission_rate, deductions,
    freight_rate, kg_for, make_payload, rate_per_kg, rates, compare, same_week_options,
    log_document, log_tables,
)


def summary(data, reconciled=False, **filters):
    frame = data[0]
    for key, value in filters.items():
        frame = frame[frame[key] == value]
    if reconciled:
        frame = frame[frame.flagged == 0]
    return compare(frame)


def sale(number, **replace):
    row = dict(TXN_NO=str(number), TXN_DATE="24/08/26", TYPE="Patti",
               PARTY_NAME="PRIVATE_TOKEN", VARIETY="RD", GRADE="Medium",
               QTY="1", UNIT="Boxes", RATE="2400", AMOUNT="2400",
               MARKET="Delhi Azadpur", FREIGHT="", COMMISSION="", REMARKS="")
    return {**row, **replace}


def payload(*rows):
    return make_payload(pd.DataFrame(rows, dtype="string"))


class MarketComparison(unittest.TestCase):
    def test_quantity_and_price_units_are_independent(self):
        self.assertEqual(kg_for("2", "Boxes"), 48)
        self.assertEqual(kg_for("2", "Crates"), 40)
        self.assertEqual(kg_for("15", "Kg"), 15)
        self.assertEqual(kg_for("2", "Boxes", "22"), 44)
        with self.assertRaises(InputError):
            kg_for("2", "bags")
        with self.assertRaises(InputError):
            kg_for("0", "Kg")

    def test_rate_limits(self):
        self.assertEqual(rate_per_kg("299.99"), D("299.99"))
        self.assertEqual(rate_per_kg("300"), D("12.5"))
        self.assertEqual(rate_per_kg("5000"), D(5000) / 24)
        for v in ("5000.01", "-1", "0", "nan", "", "invalid"):
            self.assertIsNone(rate_per_kg(v))

    def test_user_assumptions_and_column_precedence(self):
        f, c, l, checks = deductions("Parala", "120", "6", "freight 2.5/kg, commission 5%")
        self.assertEqual((f, c, l), (D(5), D("0.06"), D(25) / 24))
        for k in ("freight_conflict", "commission_conflict", "bare_120", "bare_6"):
            self.assertEqual(checks[k], 1)

    def test_independent_note_fallback_and_explicit_units(self):
        f, c, l, flags = deductions("CA store", "2.5/kg", "", "commission 6%, labour 25/box")
        self.assertEqual((f, c, l), (D("2.5"), D(".06"), D(25) / 24))
        self.assertEqual(flags["commission_from_note"], 1)
        self.assertEqual(deductions("Chandigarh", "", "5%", "freight 120/box")[0], 5)
        self.assertEqual(freight_rate("110/box"), D(110) / 24)
        with self.assertRaises(InputError):
            freight_rate("91")
        with self.assertRaises(InputError):
            commission_rate("7")

    def test_market_defaults_and_no_double_labour(self):
        for market, freight in zip(MARKETS, [120, 40, None, None, 40]):
            f, c, l, _ = deductions(market, "", "", "labour 25/box")
            self.assertEqual(f, D(freight) / 24 if freight is not None else None)
            self.assertEqual(c, D(".06") if market == "Azadpur" else D(".05"))
            self.assertEqual(l, D(25) / 24)

    def test_net_and_gross_follow_weight(self):
        data = payload(sale(1), sale(2, QTY="72", UNIT="Kg", RATE="50", AMOUNT="3600"))
        table = summary(data)
        self.assertEqual(table.Market.tolist(), list(MARKETS))
        self.assertEqual(list(table.columns)[1:3], list(METRICS))
        first = table.iloc[0]
        self.assertEqual(first[METRICS[1]], 6000 / 96)
        self.assertAlmostEqual(first[METRICS[0]], (6000 - sum([360, 480, 100])) / 96)
        self.assertEqual(first["Sales"], 2)

    def test_crates_use_equivalent_boxes(self):
        data = payload(sale(1, QTY="6", UNIT="Crates", AMOUNT="12000"))
        x = summary(data).iloc[0]
        self.assertEqual(x["kg"], 120)
        self.assertAlmostEqual(x[METRICS[0]], (12000 - sum([720, 600, 125])) / 120)
        self.assertEqual(x["Amount flags"], 0)

    def test_no_freight_excludes_same_sale_from_both_prices(self):
        data = payload(sale(1, MARKET="CA store"),
                       sale(2, MARKET="CA store", RATE="40", AMOUNT="960", FREIGHT="120"),
                       sale(3, MARKET="Chandigarh"))
        ca, ch = summary(data).iloc[2], summary(data).iloc[3]
        self.assertEqual(data[1]["no_freight"], 2)
        self.assertEqual((ca["kg"], ca["Missing freight"], ca[METRICS[1]]), (24, 1, 40))
        self.assertTrue(pd.isna(ch[METRICS[0]]) and pd.isna(ch[METRICS[1]]))

    def test_duplicates_test_rows_non_sales_and_rate_filter(self):
        data = payload(sale(1), sale(1), sale(2, PARTY_NAME="DEMO"), sale(3, TYPE="Purchase"),
                       sale(4, TYPE="Collection"), sale(5, RATE="8000"), sale(6, TYPE="Agent patti"))
        keys = ("raw_rows", "copies", "test_rows", "non_sales", "unpriced", "paired")
        self.assertEqual([data[1][k] for k in keys], [7, 1, 1, 2, 1, 2])
        with self.assertRaises(InputError):
            payload(sale(1), sale(1, QTY="2"))

    def test_reconciliation_filter_respects_price_basis(self):
        data = payload(sale(1, AMOUNT="2400.51"), sale(2, AMOUNT="2400.50"),
                       sale(3, RATE="100", AMOUNT="2400.62"), sale(4, AMOUNT=""))
        self.assertEqual(data[1]["paired_review"], 2)
        self.assertEqual(summary(data, reconciled=True)["Sales"].sum(), 2)
        self.assertEqual(summary(data)["Sales"].sum(), 4)

    def test_iso_date_agrees_with_other_formats(self):
        data = payload(sale(1, TXN_DATE="2026-08-12"), sale(2, TXN_DATE="12/08/26"),
                       sale(3, TXN_DATE="12-08-2026"), sale(4, TXN_DATE="12-Aug-26"))
        self.assertEqual(summary(data, month="2026-08", week="2026-08-10")["Sales"].sum(), 4)
        self.assertEqual(summary(data, month="2026-12")["Sales"].sum(), 0)

    def test_calendar_aliases_and_distinct_sizes(self):
        data = payload(sale(1, TXN_DATE="30-08-2026"),
                       sale(2, MARKET="Parala", TXN_DATE="31/08/26", VARIETY="Royal", GRADE="M"),
                       sale(3, TXN_DATE="01/09/26", GRADE="XL"),
                       sale(4, TXN_DATE="01/09/26", GRADE="Extra Large"))
        week = summary(data, variety="Royal Delicious", size="M", week="2026-08-24")
        self.assertEqual(week["Sales"].tolist(), [1, 0, 0, 0, 0])
        self.assertEqual(summary(data, week="2026-08-31")["Sales"].sum(), 3)
        self.assertEqual(summary(data, month="2026-08", week="2026-08-31")["Sales"].sum(), 1)
        self.assertEqual(summary(data, size="EL")["Sales"].sum(), 1)

    def test_report_omits_private_fields_and_ids(self):
        data = payload(sale("PRIVATE_SALE_NUMBER", REMARKS="HIDDEN_NOTE", MOBILE="PRIVATE_MOBILE",
                            VILLAGE="PRIVATE_LOCATION"))
        report = compare(data[0])
        text = report.to_csv() + log_document(report, *log_tables(data[1]), "Demo period", 0)
        text += data[0].to_csv()
        for marker in ("PRIVATE_TOKEN", "PRIVATE_SALE_NUMBER", "PRIVATE_MOBILE", "PRIVATE_LOCATION",
                       "HIDDEN_NOTE", "PARTY_NAME", "TXN_NO"):
            self.assertNotIn(marker, text)
        self.assertEqual([title for title, _ in RULES[:2]], list(METRICS))
        with self.assertRaisesRegex(InputError, "Unmapped"):
            payload(sale(1, MARKET="Unknown label"))

    def test_twelve_files_and_reproducibility(self):
        files = [pd.DataFrame([sale(i, TXN_DATE=f"01/{i:02d}/26")]).to_csv(
            index=False).encode() for i in range(1, 13)]
        with self.assertRaises(InputError):
            read_batch(files[:-1])
        with self.assertRaises(InputError):
            read_batch(files[:-1] + files[:1])
        first, second = read_batch(files), read_batch(files[::-1])
        pd.testing.assert_frame_equal(first[0], second[0])
        self.assertEqual(first[1]["months"], 12)

    def test_pair_selection_and_missing_sales(self):
        frame, _ = payload(sale(1), sale(2, MARKET="Parala"), sale(3, TXN_DATE="03/08/26"))
        self.assertEqual(same_week_options(frame), [("2026-08-24", "Royal Delicious", "M")])
        self.assertTrue(pd.isna(rates(frame.iloc[:0])[METRICS[0]]))


if __name__ == "__main__":
    unittest.main()
