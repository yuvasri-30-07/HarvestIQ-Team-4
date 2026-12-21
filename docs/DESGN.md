# Technical Design Documentation

# Data Flow Documentation :- 
first from Raw Transaction Dataset to data cleaning , then Data Validation . in validation have 2 outcomes , either passed or failed 
- Failed : means error records
- Passed : if paased then data Transformation , it involves 3 values
- 1. Party Master
  2. Transactions
  3. Transaction Items
- all this 3 values  conclusion is Analytics & Reporting

## Data Flow Diagram

```mermaid
flowchart TD
    A["Raw Transaction CSV - 18 Columns"] 
    B["Data Cleaning"]
    C["Data Validation"]
    D["Invalid Records"]
    E["Data Transformation"]
    F["Party Master Table"]
    G["Transaction Table"]
    H["Transaction Items Table"]
    I["KPI Calculations"]
    J["Dashboard and Reporting"]

    A --> B
    B --> C
    C -->|Failed| D
    C -->|Passed| E
    E --> F
    E --> G
    E --> H
    F --> I
    G --> I
    H --> I
    I --> J
```

## 1. Input Files

### transactions.csv

This file contains raw transaction records, party details,
product information, pricing, payments and additional charges.

| Category | Input Columns | Count |
|----------|---------------|-------|
| Transaction Details | txn_no, txn_date, type | 3 |
| Party Details | party_code, prty_name, mobile, village | 4 |
| Product Details | variety, gade | 2 |
| Quantity Details | quantity, unit | 2 |
| Financial Details | rate, amount | 2 |
| Market Details | market | 1 |
| Payment Details | pay_date | 1 |
| Additional Charges | freight, commission | 2 |
| Other Information | remarks | 1 |
| **Total** | | **18** |

## 2. Data Cleaning Steps

| Step | Columns | Cleaning Operation |
|------|---------|--------------------|
| 01 | prty_name | Rename to party_name |
| 02 | gade | Rename to grade |
| 03 | txn_no | Validate missing and duplicate transaction references |
| 04 | txn_date, pay_date | Convert into YYYY-MM-DD date format |
| 05 | type | Standardize transaction categories |
| 06 | party_code | Validate party identifiers |
| 07 | party_name | Remove extra spaces and standardize names |
| 08 | mobile | Store as text and validate phone number format |
| 09 | village, market | Standardize location names |
| 10 | variety, grade | Standardize product categories |
| 11 | quantity | Convert to numeric and validate values |
| 12 | unit | Standardize measurement units |
| 13 | rate, amount | Convert to decimal numeric format |
| 14 | freight, commission | Validate charges and investigate missing values |
| 15 | remarks | Remove unnecessary spaces |
| 16 | All Columns | Identify missing values |
| 17 | All Columns | Remove confirmed duplicate records |
| 18 | Financial Columns | Validate calculation consistency |

## 3. Output Tables

### 3.1 Party Master Table

Table Name - dim_party

| Column | Data Type | Description |
|--------|-----------|-------------|
| party_code | VARCHAR | Primary Key |
| party_name | VARCHAR | Party name |
| mobile | VARCHAR | Contact number |
| village | VARCHAR | Party location |

### 3.2 Transaction Table

Table Name - transactions

| Column | Data Type | Description |
|--------|-----------|-------------|
| txn_no | VARCHAR | Transaction identifier |
| txn_date | DATE | Transaction date |
| type | VARCHAR | Transaction category |
| party_code | VARCHAR | Foreign Key |
| market | VARCHAR | Market location |
| pay_date | DATE | Payment date |
| freight | DECIMAL | Transportation charges |
| commission | DECIMAL | Commission charges |
| remarks | TEXT | Additional information |

### 3.3 Transaction Items Table

Table Name - transaction_items

| Column | Data Type | Description |
|--------|-----------|-------------|
| txn_no | VARCHAR | Foreign Key |
| line_no | INTEGER | Generated item identifier |
| variety | VARCHAR | Product variety |
| grade | VARCHAR | Product quality |
| quantity | DECIMAL | Product quantity |
| unit | VARCHAR | Measurement unit |
| rate | DECIMAL | Price per unit |
| amount | DECIMAL | Transaction item value |

## 4. Data Quality Checks

- [ ] Missing value validation
- [ ] Duplicate record detection
- [ ] Transaction number validation
- [ ] Party code consistency
- [ ] Mobile number validation
- [ ] Invalid date detection
- [ ] Quantity and rate validation
- [ ] Amount calculation verification
- [ ] Freight and commission validation
- [ ] Referential integrity verification
- [ ] Source and output financial reconciliation

## Quantity Standardization and Farmer Data Privacy

**Standard Quantity Unit:** Kilogram (kg)

**Source Units:** Kg, Boxes, Crates

**Source Dataset:** 12 monthly CSV files containing 1,555 records.

### Quantity Conversion Rules

| Source Unit | Conversion Factor | Target Unit | Records |
|---|---:|---|---:|
| Kg | 1 | kg | 780 |
| Boxes | 24 | kg | 615 |
| Crates | 20 | kg | 160 |

Conversion follows BRD R5 and Section 11, Business Rule 1. Explicit packaging weight overrides take precedence.

### Farmer Identifier Standardization

- Existing farmer codes are mapped to standardized identifiers such as F001 and F002.
- Farmer names, mobile numbers and village information are excluded from clean outputs.
- Missing or ambiguous farmer identifiers require identity reconciliation.
- Raw datasets and private identifier mappings remain outside version control.
- Logs and repository files must be checked for personal information before release.

### Validation Criteria

- All standardized quantities are expressed in kilograms.
- No invalid or missing quantity values.
- Consistent farmer identifiers across monthly datasets.
- No farmer personal information in published outputs.
- All source records accounted for.

## Implementation References

- notebooks/quantity_farmer_standardization.ipynb
- src/data_standardization.py
- reports/data_quality_note.md

## Validation Results

|  Metric                                         | Result      |
|-------------------------------------------------|-------------|
|                                                 |             |    
|  Source files                                   | 12          |
|                                                 |             |  
|  Original records                               |  1,555      |
|                                                 |             |
|  Retained records                               |   1,551     |  
|                                                 |             |
|  Records set aside for identity review          |       4     |
|                                                 |             |
|  Farmer transactions                            |      107    |
|                                                 |             |
|  Unique farmer codes                            |        90   |
|                                                 |             |
|  Missing farmer IDs in retained farmer records  |      0      |
|                                                 |             |
|  Standard quantity unit                         |     kg      |


