"""
ask_the_data.py  --  "Ask the Data" tab (MySQL, read-only) for the NYC 311 Streamlit dashboard

Install:   pip install mysql-connector-python google-genai

Secrets (.streamlit/secrets.toml)  -- use the READ-ONLY MySQL user, not root:
    GEMINI_API_KEY = "AIza..."
    # GEMINI_MODEL = "gemini-2.5-flash"   # optional: any model enabled for your key in AI Studio
    [mysql]
    host = "localhost"
    port = 3306
    user = "agent_ro"
    password = "..."
    database = "nyc_311_service"

Use in your app:
    from ask_the_data import render_ask_the_data
    elif page == "Ask the Data":
        render_ask_the_data()
"""

import json
import os
import re

import mysql.connector
import pandas as pd
import streamlit as st
from google import genai
from google.genai import types

DEFAULT_MODEL = "gemini-2.5-flash"
VIEW = "t_311"   # set to "t_311" after creating the fast table (see notes)
MAX_ROWS = 500
MAX_RETRIES = 1
QUERY_TIMEOUT_MS = 60_000

SCHEMA_DOC = f"""
MySQL 8 view: {VIEW}  (NYC 311 requests, one row per request)
Columns:
- ID, status                      : request id / status ('Closed', ...)
- Resolution_Hours                : hours between creation and closing (NULL if not closed)
- Resolution_Category             : resolution category text
- Created_Time, Close_Time        : TIME
- created_hour                    : 0-23
- Created_Date, Closed_Date       : DATE
- Created_Day_Name                : weekday name
- Created_Month_Name, Month_Number: month name / 1-12
- created_year                    : year
- weekday_no                      : Monday = 0 ... Sunday = 6
- day_type                        : 'Weekday' | 'Weekend'
- day_period                      : 'Daytime' (06:00-17:59) | 'Nighttime' (18:00-05:59)
- agency, agency_name             : agency code / full name
- channel                         : submission channel
- borough, community_board
- complaint_type, descriptor
- location_type
- is_valid_closed                 : 1 if status='Closed' AND Resolution_Hours IS NOT NULL AND Resolution_Hours >= 0
"""

FEW_SHOT = """
Example 1 -- median resolution time by borough:
SELECT borough, MAX(cnt) AS valid_closed,
       ROUND(AVG(CASE WHEN rn IN (FLOOR((cnt+1)/2), CEIL((cnt+1)/2)) THEN h END), 2) AS median_hours
FROM (
    SELECT borough, Resolution_Hours AS h,
           ROW_NUMBER() OVER (PARTITION BY borough ORDER BY Resolution_Hours) AS rn,
           COUNT(*) OVER (PARTITION BY borough) AS cnt
    FROM vw_311
    WHERE is_valid_closed = 1
) v
GROUP BY borough
ORDER BY median_hours DESC
LIMIT 50;

Example 2 -- median resolution time per channel (same pattern, different partition column):
... PARTITION BY channel ... GROUP BY channel ORDER BY median_hours LIMIT 50;

Example 3 -- share of requests by period of day:
SELECT day_period, COUNT(*) AS requests,
       ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS share_pct
FROM vw_311
GROUP BY day_period
LIMIT 50;

Example 4 -- % of valid closed requests resolved within 24 hours, per agency:
SELECT agency, COUNT(*) AS valid_closed,
       ROUND(100 * SUM(Resolution_Hours <= 24) / COUNT(*), 2) AS pct_within_24h
FROM vw_311
WHERE is_valid_closed = 1
GROUP BY agency
HAVING COUNT(*) >= 30
ORDER BY pct_within_24h
LIMIT 50;

Example 5 -- top complaint types by volume:
SELECT complaint_type, COUNT(*) AS requests,
       ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_total
FROM vw_311
GROUP BY complaint_type
ORDER BY requests DESC
LIMIT 10;
"""

FEW_SHOT = FEW_SHOT.replace("vw_311", VIEW)

SYSTEM_PROMPT = f"""You are a data analyst assistant for the NYC 311 operations director.
Translate the question into ONE MySQL 8 query over this view only:
{SCHEMA_DOC}

Rules (strict):
1. Output ONLY JSON: {{"sql": "...", "explanation": "..."}}. No markdown, no backticks.
2. Single read-only SELECT (or WITH ... SELECT) on {VIEW} ONLY. No other tables, no comments.
3. Resolution time: ALWAYS the MEDIAN, NEVER AVG/mean of Resolution_Hours (heavy outliers).
   MySQL has no MEDIAN(): use the ROW_NUMBER() / COUNT() OVER pattern shown in the examples.
4. Any query that uses Resolution_Hours must filter is_valid_closed = 1.
5. For borough/ZIP-type questions exclude 'Unspecified' / NULL values.
6. SLA / due dates are out of scope for this project: if asked, return {{"sql": "", "explanation": "SLA is not part of this analysis."}}.
7. For rankings of medians/percentages, add HAVING COUNT(*) >= 30 so tiny groups don't mislead.
8. Always ORDER BY something sensible and add LIMIT (max {MAX_ROWS}). Use readable aliases.
9. If the view cannot answer the question, return {{"sql": "", "explanation": "<why>"}}.
"explanation" = one short sentence on what the query computes.

Follow the style of these tested queries:
{FEW_SHOT}
"""

ANSWER_PROMPT = """You are briefing the NYC 311 operations director.
Given the question, SQL and result rows, write 2-3 sentences in the same language as the question.
Quote the real numbers. Say 'median' when talking about resolution time. Mention sample size
if it is small. Do not invent anything that is not in the rows. If the rows are empty, say so."""


# ------------------------------------------------------------------ guardrails
FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate|grant|revoke|call|do|handler|"
    r"load|outfile|dumpfile|into|lock|unlock|set|use|show|describe|explain|sleep|benchmark|"
    r"information_schema|mysql|performance_schema|sys)\b",
    re.IGNORECASE,
)
MEAN_ON_RESOLUTION = re.compile(r"\b(avg|mean)\s*\(\s*(h|resolution_hours)\s*\)", re.IGNORECASE)
TABLE_REF = re.compile(r"\b(?:from|join)\s+`?([A-Za-z_][\w$]*)`?", re.IGNORECASE)


def validate_sql(sql: str) -> str:
    """Return cleaned SQL or raise ValueError with a message the LLM can learn from."""
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise ValueError("Empty query.")
    if ";" in sql:
        raise ValueError("Only one statement is allowed.")
    if "--" in sql or "/*" in sql or "#" in sql:
        raise ValueError("Comments are not allowed.")
    if not re.match(r"^(select|with)\b", sql, re.IGNORECASE):
        raise ValueError("Only SELECT / WITH queries are allowed.")
    if FORBIDDEN.search(sql):
        raise ValueError("Forbidden keyword found (read-only mode).")

    # CTE names are allowed as table refs; everything else must be the view
    ctes = {m.lower() for m in re.findall(r"\b([A-Za-z_]\w*)\s+as\s*\(", sql, re.IGNORECASE)}
    for t in TABLE_REF.findall(sql):
        if t.lower() != VIEW and t.lower() not in ctes:
            raise ValueError(f"Only the view {VIEW} may be queried, found: {t}.")

    if MEAN_ON_RESOLUTION.search(sql):
        raise ValueError("Never use AVG/mean on resolution time. Use the median pattern.")
    if re.search(r"resolution_hours", sql, re.IGNORECASE) and not re.search(
        r"is_valid_closed", sql, re.IGNORECASE
    ):
        raise ValueError("Queries on Resolution_Hours must filter is_valid_closed = 1.")
    if not re.search(r"\blimit\s+\d+", sql, re.IGNORECASE):
        sql = f"{sql}\nLIMIT {MAX_ROWS}"
    return sql


# ------------------------------------------------------------------ DB + LLM
def _client() -> genai.Client:
    key = os.getenv("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY", None)
    if not key:
        st.error("GEMINI_API_KEY is missing (env var or .streamlit/secrets.toml).")
        st.stop()
    return genai.Client(api_key=key)


def _model() -> str:
    return os.getenv("GEMINI_MODEL") or st.secrets.get("GEMINI_MODEL", DEFAULT_MODEL)


def _generate(client, system: str, user: str, as_json: bool, max_tokens: int) -> str:
    cfg = types.GenerateContentConfig(
        system_instruction=system,
        max_output_tokens=max_tokens,
        temperature=0,
        response_mime_type="application/json" if as_json else "text/plain",
    )
    resp = client.models.generate_content(model=_model(), contents=user, config=cfg)
    return (resp.text or "").strip()


def _run_query(sql: str) -> pd.DataFrame:
    cfg = st.secrets["mysql"]
    con = mysql.connector.connect(
        host=cfg["host"],
        port=int(cfg.get("port", 3306)),
        user=cfg["user"],
        password=cfg["password"],
        database=cfg["database"],
        connection_timeout=10,
    )
    try:
        cur = con.cursor()
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        cur.execute(f"SET SESSION MAX_EXECUTION_TIME={QUERY_TIMEOUT_MS}")
        cur.execute(sql)
        rows = cur.fetchall()
        cols = [c[0] for c in cur.description]
        return pd.DataFrame(rows, columns=cols)
    finally:
        con.close()


def _ask_llm_for_sql(client, question: str, feedback: str | None = None) -> dict:
    msg = question if not feedback else (
        f"{question}\n\nYour previous query was rejected: {feedback}\nFix it."
    )
    text = _generate(client, SYSTEM_PROMPT, msg, as_json=True, max_tokens=4000)
    return json.loads(re.sub(r"```json|```", "", text).strip())


def _summarize(client, question: str, sql: str, result: pd.DataFrame) -> str:
    user = (f"Question: {question}\n\nSQL:\n{sql}\n\n"
            f"Rows (CSV):\n{result.head(30).to_csv(index=False)}")
    return _generate(client, ANSWER_PROMPT, user, as_json=False, max_tokens=2000)


def _auto_chart(result: pd.DataFrame):
    if len(result) < 2 or len(result) > 40 or result.shape[1] < 2:
        return
    label = result.columns[0]
    nums = [c for c in result.columns[1:] if pd.api.types.is_numeric_dtype(result[c])]
    if pd.api.types.is_numeric_dtype(result[label]) or not nums:
        return
    st.bar_chart(result.set_index(label)[nums[-1]], color="#FF8A00")


# ------------------------------------------------------------------ UI
EXAMPLES = [
    "What are the top 10 complaint types by volume?",
    "Which borough has the slowest median resolution time?",
    "Does the channel affect median resolution time?",
    "Which agencies resolve the lowest % within 24 hours?",
    "What hours of the day have the most requests?",
]


def render_ask_the_data():
    st.subheader("Ask the Data")
    st.caption(
        "Ask in plain language. Answers come from the database only (read-only), "
        "resolution time is always the median, and the exact SQL is shown."
    )

    if "atd_history" not in st.session_state:
        st.session_state.atd_history = []

    cols = st.columns(len(EXAMPLES))
    for i, ex in enumerate(EXAMPLES):
        if cols[i].button(f"Example {i + 1}", help=ex, key=f"atd_ex_{i}"):
            st.session_state.atd_question = ex

    question = st.text_input(
        "Your question", key="atd_question",
        placeholder="e.g. Which complaint types take the longest to resolve (median)?",
    )

    if st.button("Ask", type="primary") and question.strip():
        client = _client()
        feedback, sql, explanation = None, "", ""
        with st.spinner("Thinking..."):
            try:
                for attempt in range(MAX_RETRIES + 1):
                    out = _ask_llm_for_sql(client, question, feedback)
                    explanation = out.get("explanation", "")
                    if not out.get("sql", "").strip():
                        st.warning(explanation or "This can't be answered from the data.")
                        return
                    try:
                        sql = validate_sql(out["sql"])
                        break
                    except ValueError as e:
                        feedback = str(e)
                        if attempt == MAX_RETRIES:
                            st.error(f"Query blocked by guardrails: {e}")
                            return
                result = _run_query(sql)
                answer = _summarize(client, question, sql, result)
            except json.JSONDecodeError:
                st.error("The model returned an unreadable response. Try rephrasing.")
                return
            except Exception as e:
                st.error(f"Could not run the query: {e}")
                return

        st.session_state.atd_history.insert(
            0, {"q": question, "a": answer, "sql": sql, "exp": explanation, "df": result}
        )

    for item in st.session_state.atd_history[:5]:
        with st.container(border=True):
            st.markdown(f"**Q:** {item['q']}")
            st.markdown(item["a"])
            _auto_chart(item["df"])
            st.dataframe(item["df"], use_container_width=True, hide_index=True)
            with st.expander("Show the query behind this answer"):
                if item["exp"]:
                    st.caption(item["exp"])
                st.code(item["sql"], language="sql")
