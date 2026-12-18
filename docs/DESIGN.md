# Technical Design Documentation 

## 1. Project Overview 
Documentation  of HarvestIQ About data flow , tables , measures and checks 

## 2. Data Flow :- 

## Data Flow Diagram :
| Raw Transaction CSV |------>| Data Cleaning |------>| Data Validation |----->| Failed |------>| Invalid Records|
                                                                        |------>| Passed |----->| Data Transformation |---->| Party Master Table |----->| KPI Calculation |----->| Dashboard and Reporting|                                                                                                
                                                                                                                            | Transaction Table  |------>| KPI Calculation|------>| Dashboard and Reporting|
                                                                                                                            | Transaction items Tables|-----> | KPI Calculation|---->| Dashboarding and Reporting| 
# Data Flow Documentation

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



