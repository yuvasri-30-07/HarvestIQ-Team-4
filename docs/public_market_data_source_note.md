\# Public Market Data Source Note



\## Project

HarvestIQ – Apple Sales Realisation Analytics



\## Data Collection Period

01-12-2025 to 30-11-2026



\## 1. Data Source



Source: Government of India – Agmarknet



Report: Daily Price Arrival Report



URL:

https://agmarknet.gov.in/PriceAndArrivals/CommoditywiseDailyReport.aspx



Commodity: Apple

Commodity Group: Fruits

Price/Arrivals: Both

Variety: All Varieties

Grade: All Grades



\## 2. Downloaded Files



\### Himachal Pradesh



File:

Daily Price Arrival Report-01-12-2025 to 30-11-2026 for Himachal Pradesh.csv



Downloaded: 29-12-2026



Markets:

\- SMY Parala

\- SMY Bhattakufar



\### NCT of Delhi



File:

Daily Price Arrival Report-01-12-2025 to 30-11-2026 for NCT of Delhi.csv



Downloaded: 30-12-2026



Market:

\- APMC Azadpur



\## 3. Data Validation Summary



| Market | Total Rows | Available Dates | Missing Days |

|---|---:|---:|---:|

| APMC Azadpur | 863 | 287 | 78 |

| SMY Parala | 101 | 100 | 265 |

| SMY Bhattakufar | 85 | 85 | 280 |



The requested period contains 365 calendar days.



\## 4. Available Data Columns



\- State/UT

\- District

\- Market

\- Commodity

\- Variety

\- Grade

\- Min Price

\- Max Price

\- Modal Price

\- Price Unit

\- Arrival Quantity

\- Arrival Unit

\- Arrival Date



Price Unit: Rs./Quintal

Arrival Unit: Metric Tonnes



\## 5. Data Quality Notes



1\. Records are available for all three required markets.

2\. Daily data is incomplete for some dates.

3\. Missing dates are reported and are not manually filled.

4\. Original downloaded CSV files are retained without manual modification.

5\. Price and arrival quantities are retained in their original units.

6\. Arrival quantities should not be summed across varieties without checking whether market-level totals are repeated.



\## 6. Supporting Data Source



Open Government Data Platform:

https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity



Additional price-only CSV files were downloaded for reference.

They do not replace the combined Agmarknet Price and Arrival reports.



\## 7. Status



Public market data collection completed.

Data completeness limitations documented.

\## 8. Processed Dataset



Output file:

data/processed/public\_market\_prices\_apple.csv



Preparation script:

src/prepare\_public\_market\_data.py



The script combines Apple Price and Arrival records

for the following markets:



\- APMC Azadpur

\- SMY Parala

\- SMY Bhattakufar



Total processed records: 1,049



| Market | Records |

|---|---:|

| APMC Azadpur | 863 |

| SMY Parala | 101 |

| SMY Bhattakufar | 85 |



\## 9. Data Quality Validation



Validation results:



\- Total records: 1,049

\- Missing values in selected key columns: 0

\- Exact duplicate rows: 0

\- Invalid arrival dates: 0



\## 10. Data Limitations



The requested reporting period covers 365 calendar days.



Available unique dates:



\- APMC Azadpur: 287

\- SMY Parala: 100

\- SMY Bhattakufar: 85



Daily historical records are incomplete for all three

markets. Missing dates have not been filled or estimated.



Original source files are preserved. The processed dataset

retains individual market records, varieties, grades,

prices and arrival quantities without aggregating them.

\## 11. Transaction Period Coverage Analysis



Transaction data period:

16-12-2025 to 30-11-2026



Total calendar days: 350



Market-wise coverage within the transaction period:



| Market | Records | Available Dates | No-record Days |

|---|---:|---:|---:|

| APMC Azadpur | 829 | 276 | 74 |

| SMY Parala | 101 | 100 | 250 |

| SMY Bhattakufar | 85 | 85 | 265 |



The Agmarknet data does not provide complete daily

coverage for the transaction period.



No-record days indicate that no corresponding Apple

record was present in the downloaded report.

They do not indicate zero arrivals.



Missing dates have not been filled or estimated.



The coverage analysis is based on unique arrival dates

within the transaction period.

\## 12. Additional Official Source Reviewed



Source:

Himachal Pradesh State Agricultural Marketing Board



URL:

https://hpsamb.hp.gov.in/shimla\_kinnaur\_arrivals



The official APMC website provides historical

annual Apple arrival information for Bhatta-kuffer

and Parala markets.



Available historical period:

2015-16 to 2019-20.



Limitation:

The published information is annual arrival data

and does not provide the required daily price and

arrival records for December 2025 to November 2026.



Therefore, it is used only as a supporting reference

and not as a replacement for daily Agmarknet data.

