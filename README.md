# NYC 311 Service Requests Analysis (2024)


### Team Member : 
- Malak Mohamed - Team Leader
- Malak Ahmed
- Manar Esam
- Farah Khaled
- Marian Mohsen
- Walaa Ismail 

## Instructor
**DR. Amal Mahmoud**

## Overview :
End-to-end analysis of **3,456,770** NYC 311 service requests: data cleaning, star-schema modeling, SQL analysis, interactive dashboards and an "Ask the Data" assistant.

## Business Problem
A Smart City Consulting case: help NYC 311 Operations reduce resolution time and allocate resources more effectively.

- Which complaint types have the highest volume and longest resolution time?
- Which agencies are slowest to close requests?
- Which areas have slower response?
- When do requests peak?
- Is the submission channel related to resolution speed?
- How many requests are still not closed?

## Key Insights
Resolution time is the **median** for closed requests with valid dates.

| Metric | Value |
|---|---|
| Total requests | 3,456,770 |
| Closed | 98.9% |
| Not closed | 38,762 |
| Median resolution time | 8.1 hours |

- **Top complaints:** Illegal Parking (14.6%), Residential Noise (11.0%), Heat/Hot Water (7.7%).
- **Agencies:** NYPD handles 44.8% of requests (median 1.1 hours), followed by HPD with 21.2% (about 3.9 days).
- **Slowest high-volume agencies** (over 10K requests): TLC (about 72 days), EDC (35 days), DPR (26 days), DOB (16 days).
- **Boroughs:** Brooklyn has the most requests (30.2%). The Bronx and Staten Island have the longest median (13.5 hours).
- **Peaks:** 10 AM is the busiest hour, Monday the busiest weekday, December the busiest month.
- **Channels:** Median is 1.9 hours for Mobile, 5.4 for Online and 29.2 for Phone. This may reflect different complaint types per channel, not the channel itself.

## Recommendations
1. Review the backlog and workflow of the slowest agencies (TLC, EDC, DPR, DOB).
2. Plan Heat/Hot Water capacity ahead of the cold season.
3. Align staffing with the late-morning and Monday peaks.
4. Compare channels within the same complaint type before promoting one.
5. Record due dates: they are missing in about 99% of requests, so SLA compliance cannot be measured reliably.

## Tools
Python (pandas, Plotly, Streamlit, DuckDB) · MySQL 8 · Excel · Power BI · Gemini API · Tableau 

## Project Structure
| Folder | Contents |
|---|---|
| `Data/` | Monthly Parquet files, merge script, 100K sample |
| `Python/` | Cleaning, modeling, dashboard, "Ask the Data" |
| `SQL/` | Load, cleaning, star schema, analysis queries |
| `Excel/` | Excel analysis workbook |
| `Power Bi/` | Power BI report (Git LFS) |
| `Tableau/` | Tableau report |

## Data Model
Star schema with one fact table (one row per request).

![Data Model](SQL/Model.png)

## How to Run

### Setup
```bash
git lfs install
git clone https://github.com/malakmrabie/-NYC-311-Service-Analysis-.git
cd ./-NYC-311-Service-Analysis-
pip install pandas numpy pyarrow duckdb plotly streamlit mysql-connector-python google-genai openpyxl
python Data/311_2024_all_months/merge_data.py
```
The scripts use Windows paths under `C:\NYC 311 Service Request`. Update them to match your machine.

### Python pipeline
```bash
python "Python/311 Project Cleaning.py"
python Python/nyc311_modeling_local.py
```

### SQL pipeline (MySQL 8)
Starts from the merged raw CSV. Update the path in `upload data.sql` and enable `local_infile`.

| # | File in `SQL/` | Purpose |
|---|---|---|
| 1 | `upload data.sql` | Create the database and load the CSV |
| 2 | `Create clean data.sql` | Build the clean table |
| 3 | `ALL DIM.sql` | Build the dimensions |
| 4 | `dim resloution category.sql` | Classify resolution texts |
| 5 | `FACT.sql` | Build the fact table and foreign keys |
| 6 | `query.sql` | Analysis queries, creates `vw_311` |
| 7 | `t_311.sql` | Build the indexed table for "Ask the Data" |

Before step 7, create the read-only user:
```sql
CREATE USER IF NOT EXISTS 'agent_ro'@'localhost' IDENTIFIED BY 'CHANGE_ME';
```
When rebuilding, drop `Fact_Service_Request` before re-running the dimension scripts.

### Dashboard
![Overview](images/1.png)
Create `.streamlit/secrets.toml` in the folder you run the command from. Never commit it.
```toml
GEMINI_API_KEY = "your-key"
GEMINI_MODEL = "gemini-3.5-flash-lite"

[mysql]
host = "localhost"
port = 3306
user = "agent_ro"
password = "your-password"
database = "nyc_311_service"
```
```bash
streamlit run Python/nyc311_dashboard.py
```
Pages: Overview, Complaints, Geography, Time Patterns, Resolution and Ask the Data.

## Author
**Malak** · [GitHub](https://github.com/malakmrabie) [Google Drive](https://drive.google.com/drive/folders/1de377FURqsa5cEGr90ImF4bXtvCXvei6?usp=sharing)
