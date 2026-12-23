# Week 2 · Quantity conversion and farmer privacy

**Standard quantity unit** — kilogram (`kg`).

**Recorded units** — `Kg`, `Boxes` and `Crates`.

This step retained **1,551 of 1,555 rows**. Four farmer transactions need identity review.
Each of the 107 retained farmer transactions has a code. The batch contains 90 distinct codes.

## Conversion rule

| Recorded unit | Source rows | Calculation | Retained rows | Retained kg |
|---|---:|---|---:|---:|
| Kg | 780 | QTY × 1 | 777 | 1,188,250 |
| Boxes | 615 | QTY × 24 | 614 | 924,552 |
| Crates | 160 | QTY × 20 | 160 | 231,380 |
| **Total** | **1,555** | | **1,551** | **2,344,182** |

An explicit pack weight overrides the default. The current extracts have no such overrides.
For future files, supply a verified weight in `KG_PER_PACK` for the affected box or crate.
The run stops on unknown units, invalid weights, non-positive quantities or new free-text
remarks that need review. Freight and labour amounts per box describe charges.

The clean table replaces `QTY` with `QTY_KG` and sets every `UNIT` to `kg`.
Source amounts, rates and charge terms keep their original basis. Use the separate
rate rules before comparing prices. The total above covers mixed transaction types
before the team's duplicate and test-row checks. Use this total for reconciliation only.

## Farmer identification

1. Treat `Purchase` and `Collection` as farmer transactions. This follows the supplied notebook.
2. Map the sorted, distinct source codes across the full batch to `F001`, `F002` and so on.
   Replaying the same batch gives the same result. A future batch with a different set
   of codes needs a private, persistent lookup for cross-batch continuity.
3. Five rows lacked a code. One matched exactly one known code using a complete name
   and mobile pair in memory. Hold the other four for review. They account for 8,400 kg.
4. Drop names, phone numbers and village or address fields. Clear the original party code
   for farmers. Other transactions keep their non-farmer party code and a blank farmer ID.
5. Search for known farmer names, locations, phone values and ten-digit phone patterns
   before writing the tables and aggregate log. A match stops the run without printing it.

## Monthly reconciliation

| Month | Input | Retained | Held for identity review |
|---|---:|---:|---:|
| Dec 2025 | 17 | 17 | 0 |
| Jan 2026 | 12 | 12 | 0 |
| Feb 2026 | 12 | 12 | 0 |
| Mar 2026 | 10 | 10 | 0 |
| Apr 2026 | 12 | 12 | 0 |
| May 2026 | 8 | 8 | 0 |
| Jun 2026 | 41 | 41 | 0 |
| Jul 2026 | 392 | 392 | 0 |
| Aug 2026 | 413 | 411 | 2 |
| Sep 2026 | 378 | 376 | 2 |
| Oct 2026 | 206 | 206 | 0 |
| Nov 2026 | 54 | 54 | 0 |
| **Total** | **1,555** | **1,551** | **4** |

## Reproduce this step

Use Python 3.11 or later and the project's NumPy, pandas, Pandera, PyArrow and DuckDB
dependencies. From the project root, run the synthetic tests without client data.

```bash
python -m unittest discover -s tests -p "test_data_standardization.py" -v
```

For a private run, keep the 12 original exports in `../HarvestIQ-private/data/`.
The loader accepts the original October filename with its double dot.
Run the following command from the repository root after staging changes.

```bash
python src/data_standardization.py
```

To use another private input directory, append `--data-dir "path/to/your/csv/folder"`.
The [notebook](../notebooks/quantity_farmer_standardization.ipynb) calls the
[same implementation](../src/data_standardization.py).

The scan covers the Git index when available, project source and documentation,
notebooks, local project logs, both clean exports and the identity review file.
It does not inspect Git history, remote branches or screenshots. A clean search
cannot guarantee detection of an unknown spelling or a previously unseen address.

The run writes CSV and Parquet from the same validated rows to
`../HarvestIQ-private/clean_data/`. DuckDB checks the count and quantity in Parquet.
The separate private review file contains the input file's one-based position in
alphabetical order, the one-based data row and a reason. The log contains totals only.
Keep all inputs, generated files, the private lookup and the confidential BRD outside Git.

**Reference** — BRD v1.0, R5 and R11 (p. 5), section 8 (p. 6), sections 11–12 (p. 7)
and Annexure A.4–A.5 (p. 9).
