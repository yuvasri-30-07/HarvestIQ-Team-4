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

