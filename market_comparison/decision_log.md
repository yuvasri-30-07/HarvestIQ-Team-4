# HarvestIQ | Market comparison decision log

**22 December 2026** · BRD v1.0, rules 1, 2, 4 and 6 · Contributor working assumptions

Display net realisation first, followed by gross price. Use the same eligible sales and total kg for both measures. The values below describe the calculation rules. Input files and generated sales reports stay private.

### 01 · Net realisation (₹/kg)

Subtract commission, freight and labour from the gross value of each sale. Divide the sum of the resulting proceeds by the corresponding kg.

### 02 · Gross price (₹/kg)

Divide total gross value before deductions by the same kg used for net realisation. A larger sale carries more weight. Gross comes from the society’s registers.

### 03 · Market order

Keep Azadpur, Parala, CA store, Chandigarh and Bhattakufar in that order. CA store remains separate. The order does not rank performance.

### 04 · Quantity and rate

A box is 24 kg and a crate is 20 kg unless a pack weight is stated. A positive rate below ₹300 is per kg. Divide rates from ₹300 to ₹5,000 inclusive by 24. Set other rates aside.

### 05 · Charge precedence

Use the column first, then an explicit charge in remarks, then the market default. Interpret bare freight 120 as ₹120 per box and bare commission 6 as 6% of gross. Each column takes priority independently.

### 06 · Deductions

Default commission is 6% in Azadpur and 5% elsewhere. Default freight per box is ₹120 in Azadpur and ₹40 in Parala and Bhattakufar. Charge labour once at ₹25 per box. Use kg divided by 24 for box-based deductions, including consignments in crates.

### 07 · Missing freight

CA store and Chandigarh have no default freight. Exclude unresolved freight from both prices and record the affected sales separately.

### 08 · Bill check

Flag missing amounts and differences from calculated gross above ₹0.50 plus ₹0.005 per pricing unit. The optional filter omits flagged bills from both prices. This tolerance is an analysis assumption.

### 09 · Matched weeks

Read year-first and day-first dates separately. Compare the same variety and size within a Monday–Sunday week with sales in both markets. A month filter on Markets only includes days in that calendar month.

### 10 · Labels and privacy

Royal, RD and Delicious map to Royal Delicious. Medium maps to M. Keep EL and XL distinct. Only approved categories, calendar periods, counts and aggregated quantities and amounts appear in the report.

## Verification

Run these commands from the repository root with Python 3.11 or later. The tests use synthetic records. Select the twelve private monthly registers in the local app.

```bash
python -m pip install -r market_comparison/requirements.txt
python -m unittest discover -s market_comparison -p "test_harvestiq.py" -v
python -m streamlit run market_comparison/harvestiq_app.py --server.address 127.0.0.1
```
