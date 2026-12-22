"""Tests use generated tokens only. Run with python -m unittest discover -s tests."""

from hashlib import sha256
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path
import unittest

import pandas as pd

from src.data_standardization import (
    CheckFailed, farmer_codes, kilograms, privacy_check, run, scan_project, transform,
)


def example():
    """Build a synthetic batch that can be used without any client records."""
    rows = []
    for n, kind in enumerate(["Purchase", "Collection", "Sale", "Purchase"], 1):
        rows.append({
            "_FILE": 1, "_ROW": n, "TXN_NO": f"T{n}", "TXN_DATE": "2026-01-31",
            "TYPE": kind, "PARTY_CODE": ["C1", "", "A1", ""][n-1],
            "PARTY_NAME": "SYNTHETIC_TOKEN", "MOBILE": "X" if n < 3 else "",
            "VILLAGE": "AREA_TOKEN", "VARIETY": "V", "GRADE": "M",
            "QTY": "2", "UNIT": [" Kg ", "Boxes", "Crates", "kg"][n-1],
            "RATE": "1", "AMOUNT": "2", "MARKET": "M1", "PAY_DATE": "",
            "REMARKS": "", "FREIGHT": "", "COMMISSION": ""
        })
    return pd.DataFrame(rows, dtype="string")


class QuantityAndPrivacyTests(unittest.TestCase):
    def test_rule_one(self):
        self.assertEqual(kilograms(example()).tolist(), [2, 48, 40, 2])

    def test_override(self):
        raw = example()
        raw["KG_PER_PACK"] = ["", "22", "", ""]
        self.assertEqual(kilograms(raw).tolist(), [2, 44, 40, 2])

    def test_invalid_input(self):
        for field, value in [("UNIT", "other"), ("QTY", "0"), ("QTY", "-2"),
                             ("QTY", ""), ("QTY", "inf"), ("KG_PER_PACK", "-2")]:
            with self.subTest(field=field, value=value):
                raw = example()
                raw[field] = value
                with self.assertRaises(CheckFailed):
                    kilograms(raw)

    def test_unique_private_pair_and_unresolved_row(self):
        clean, review = transform(example())
        self.assertEqual(len(clean), 3)
        self.assertEqual(clean["FARMER_ID"].dropna().tolist(), ["F001", "F001"])
        self.assertEqual(review["_ROW"].tolist(), ["4"])
        self.assertTrue(clean["UNIT"].eq("kg").all())
        self.assertTrue(clean.loc[:1, "PARTY_CODE"].isna().all())
        self.assertTrue(pd.isna(clean.loc[2, "FARMER_ID"]))
        self.assertEqual(clean.loc[2, "PARTY_CODE"], "A1")
        self.assertFalse({"QTY", "PARTY_NAME", "MOBILE", "VILLAGE"} & set(clean))

    def test_ambiguous_pair(self):
        raw = example()
        raw.loc[3, ["PARTY_CODE", "MOBILE"]] = ["C2", "X"]
        _, codes = farmer_codes(raw)
        self.assertTrue(pd.isna(codes.at[1]))

    def test_unknown_type_or_note_stops_export(self):
        for column in ["TYPE", "REMARKS"]:
            raw = example()
            raw.loc[0, column] = "UNREVIEWED"
            with self.assertRaises(CheckFailed):
                transform(raw)

    def test_no_private_matches_in_errors(self):
        raw = example()
        raw["ADDRESS"] = "LOCATION_TOKEN"
        check = privacy_check(raw)
        for token in ["synthetic_token", "AREA_TOKEN", "LOCATION_TOKEN", "9" * 10]:
            with self.assertRaises(CheckFailed) as caught:
                check(token)
            self.assertNotIn(token, str(caught.exception))

    def test_local_log_is_checked(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "example.log").write_text("AREA_TOKEN", encoding="utf-8")
            with self.assertRaises(CheckFailed):
                scan_project(privacy_check(example()), root)

    def test_public_title_is_recognized_only_in_readme(self):
        title = "A project with AREA_TOKEN in its public title"
        digest = sha256(title.casefold().encode()).hexdigest()
        check = privacy_check(example())
        with patch("src.data_standardization.README_TITLE_SHA256", digest):
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "README.md").write_text("# Project\n" + title, encoding="utf-8")
                scan_project(check, root)
                (root / "other.log").write_text(title, encoding="utf-8")
                with self.assertRaises(CheckFailed):
                    scan_project(check, root)
            with self.assertRaises(CheckFailed):
                check(title, source="clean CSV")
            with self.assertRaises(CheckFailed):
                check(title + " extra", readme=True)

    def test_village_elsewhere_in_readme_still_fails_privately(self):
        title = "Public AREA_TOKEN"
        digest = sha256(title.casefold().encode()).hexdigest()
        with patch("src.data_standardization.README_TITLE_SHA256", digest):
            with self.assertRaises(CheckFailed) as caught:
                privacy_check(example())(title + "\nAREA_TOKEN", source="README.md", readme=True)
        self.assertEqual(str(caught.exception), "Privacy check failed | README.md | line 2 | village")

    def test_name_phone_and_address_still_checked_in_title(self):
        for field, token in [("PARTY_NAME", "TOKEN_NAME"), ("ADDRESS", "TOKEN_LOCATION"),
                             ("MOBILE", "8" * 10)]:
            raw = example()
            raw[field] = token
            title = "Title " + token
            digest = sha256(title.casefold().encode()).hexdigest()
            with patch("src.data_standardization.README_TITLE_SHA256", digest):
                with self.assertRaises(CheckFailed) as caught:
                    privacy_check(raw)(title, readme=True)
            self.assertNotIn(token, str(caught.exception))

    def test_two_runs_agree_and_outputs_match(self):
        with TemporaryDirectory() as tmp:
            data, out = Path(tmp) / "in", Path(tmp) / "out"
            data.mkdir()
            # Generate search terms that cannot match literals in this test file.
            fixture = example()
            fixture["PARTY_NAME"] = fixture["PARTY_NAME"] + "_FIXTURE"
            fixture["VILLAGE"] = fixture["VILLAGE"] + "_FIXTURE"
            for i in range(12):
                fixture.to_csv(data / f"{i:02}.csv", index=False)
            first = run(data, out)
            before = pd.read_parquet(out / "cleaned_apple_data.parquet")
            self.assertEqual(first, run(data, out))
            after = pd.read_parquet(out / "cleaned_apple_data.parquet")
            pd.testing.assert_frame_equal(before, after)
            csv = pd.read_csv(out / "cleaned_apple_data.csv")
            self.assertEqual(len(after), 36)
            self.assertEqual(first["Rows for private review"], 12)
            self.assertEqual(csv["QTY_KG"].tolist(), after["QTY_KG"].tolist())
            self.assertEqual(csv["TXN_NO"].tolist(), after["TXN_NO"].tolist())


if __name__ == "__main__":
    unittest.main() 
