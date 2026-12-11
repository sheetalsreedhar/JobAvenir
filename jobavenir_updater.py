"""
JobAvenir — collects new Jobicy postings in the background while the app runs.

streamlit_app.py calls two functions:
    start_background_updates(mysql_settings)   once per run; starts one thread
    status_text()                               one line for the sidebar

Every UPDATE_EVERY_HOURS hours the thread does what the notebooks and File 2
do by hand, using the same rules:
    1. Pull from the Jobicy API like 02_Jobicy_Data_Collection.ipynb (same 17
       searches, at most one pull per hour) and save every response unchanged
       in data/jobicy/raw/<UTC time>/.
    2. Clean that pull like the notebook (one row per job ID, HTML removed,
       the same 10-keyword skill dictionary).
    3. Load it into MySQL with the SQL of File 2 Steps 2e, 6, 7, 8 and 9
       (skills, companies, job_postings, O*NET title match, job_skills),
       reading from temporary tables. The stg_* tables and the cleaned CSV
       files are not touched.
    4. Clear the app's cached reads so the pages show the new rows.

A posting seen again keeps its first-seen date (collected_at) and gets a new
last_seen_at, exactly as in File 2. Nothing is deleted.

The thread runs only while the Streamlit app is running. If the app was
closed for longer than UPDATE_EVERY_HOURS, it pulls about half a minute after
the app starts. The notebook keeps working as before and sees the app's pulls,
because both use data/jobicy/raw/ and the same one-hour rule.

If you change the searches, the skill dictionary or the File 2 load SQL,
change them here as well.
"""

from __future__ import annotations

import io
import json
import re
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

import jobavenir_roles as roles


# =============================================================================
# SETTINGS
# =============================================================================
AUTO_UPDATE = 1                    # 0 = the app never pulls; use notebook 02 instead
UPDATE_EVERY_HOURS = 4             # time between pulls while the app is running
FIRST_CHECK_DELAY_SECONDS = 30     # let the app finish loading before the first pull
CHECK_EVERY_SECONDS = 300          # the thread wakes up this often to see if a pull is due

# Same values as 02_Jobicy_Data_Collection.ipynb
API_URL = "https://jobicy.com/api/jobs"
GEO = "usa"
INDUSTRY_SLUGS = [
    "engineering", "data-science", "cybersecurity", "admin", "supporting",
    "management", "project-management", "design-multimedia", "marketing",
    "copywriting", "admin-support", "accounting-finance", "hr", "legal",
    "education", "healthcare",
]
MIN_MINUTES_BETWEEN_PULLS = 60     # Jobicy asks for at most one pull per hour
PAUSE_SECONDS = 3                  # wait between requests inside a pull
PAGE_SIZE = 100                    # postings per request (the API maximum)

# Same 10-keyword dictionary as the notebook (Step 3)
SKILL_PATTERNS = {
    "Python": r"\bpython\b",
    "SQL": r"\bsql\b",
    "Tableau": r"\btableau\b",
    "Power BI": r"\bpower\s*bi\b",
    "Microsoft Excel": r"\b(?:microsoft excel|ms excel)\b",
    "AWS": r"\b(?:aws|amazon web services)\b",
    "PostgreSQL": r"\b(?:postgresql|postgres)\b",
    "Snowflake": r"\bsnowflake\b",
    "Docker": r"\bdocker\b",
    "Java": r"\bjava\b",
}

PROJECT_FOLDER = Path(__file__).resolve().parent
RAW_FOLDER = PROJECT_FOLDER / "data" / "jobicy" / "raw"
FOLDER_TIME_FORMAT = "%Y-%m-%dT%H%MZ"     # e.g. 2026-11-06T0134Z
THREAD_NAME = "jobavenir-jobicy-updater"

# Columns of stg_jobicy_postings, in the order the notebook writes them
POSTING_COLUMNS = [
    "job_id", "job_title", "company_name", "location", "description_clean",
    "publication_date", "job_url", "job_level", "job_industry",
    "salary_min", "salary_max", "salary_currency", "salary_period",
    "searched_role", "collected_at", "last_seen_at",
]

# Shared with the sidebar. Written by the thread, read by the page.
STATUS = {
    "last_pull": None,       # UTC datetime of the newest raw folder
    "next_pull": None,       # UTC datetime of the next planned pull
    "running": False,
    "message": "",
    "error": "",
}
_STATUS_LOCK = threading.Lock()


def _set_status(**values) -> None:
    with _STATUS_LOCK:
        for key, value in values.items():
            STATUS[key] = value


def _log(message: str) -> None:
    # Shows in the terminal that runs "streamlit run"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"{stamp} [JobAvenir updater] {message}", flush=True)


# =============================================================================
# 1. PULL FROM JOBICY (notebook Step 0)
# =============================================================================
def last_pull_time() -> Optional[datetime]:
    """UTC time of the newest folder in data/jobicy/raw, or None."""
    newest = None
    if not RAW_FOLDER.exists():
        return None
    for folder in RAW_FOLDER.iterdir():
        if not folder.is_dir():
            continue
        try:
            folder_time = datetime.strptime(folder.name, FOLDER_TIME_FORMAT).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if newest is None or folder_time > newest:
            newest = folder_time
    return newest


def collect_new_pull(now: datetime) -> Optional[Path]:
    """Run every search, save each response unchanged, return the new folder."""
    pull_folder = RAW_FOLDER / now.strftime(FOLDER_TIME_FORMAT)
    pull_folder.mkdir(parents=True, exist_ok=True)

    searches = [["all_us_jobs", {}]]
    for slug in INDUSTRY_SLUGS:
        searches.append(["industry_" + slug, {"industry": slug}])

    files_saved = 0
    for name, filters in searches:
        cursor = None
        page = 1
        while True:
            params = {"geo": GEO, "count": PAGE_SIZE}
            for key in filters:
                params[key] = filters[key]
            if cursor is not None:
                params["cursor"] = cursor

            try:
                response = requests.get(API_URL, params=params, timeout=30)
                response.raise_for_status()
                data = response.json()
            except (requests.RequestException, ValueError) as error:
                _log(f"{name}: request failed ({error})")
                break
            if data.get("success") is False:
                _log(f"{name}: API error ({data.get('error')})")
                break

            if page == 1:
                out_file = pull_folder / f"{name}.json"
            else:
                out_file = pull_folder / f"{name}_page{page}.json"
            with open(out_file, "w", encoding="utf-8") as file:
                json.dump(data, file, indent=2)
            files_saved = files_saved + 1

            time.sleep(PAUSE_SECONDS)
            if data.get("hasMore") and data.get("nextCursor"):
                cursor = data["nextCursor"]
                page = page + 1
            else:
                break

    if files_saved == 0:
        # Nothing came back (no internet, Jobicy down): leave no empty folder behind
        try:
            pull_folder.rmdir()
        except OSError:
            pass
        return None
    _log(f"saved {files_saved} responses in data/jobicy/raw/{pull_folder.name}")
    return pull_folder


# =============================================================================
# 2. CLEAN ONE PULL (notebook Steps 1 to 4)
# =============================================================================
def _clean_html(value) -> str:
    if pd.isna(value):
        return ""
    soup = BeautifulSoup(str(value), "html.parser")
    return " ".join(soup.stripped_strings)


def _industry_text(value) -> str:
    if isinstance(value, list):
        return "; ".join(value)
    if pd.isna(value):
        return ""
    return str(value)


def _extract_skills(description: str) -> list:
    found = []
    for skill, pattern in SKILL_PATTERNS.items():
        if re.search(pattern, description, flags=re.IGNORECASE):
            found.append(skill)
    return found


def clean_pull(pull_folder: Path):
    """Return (postings, job_skills) as text tables shaped like the staging tables."""
    collected_at = datetime.strptime(pull_folder.name, FOLDER_TIME_FORMAT).replace(tzinfo=timezone.utc)

    # Search order inside a pull, so "first search that returned it" is well defined
    search_order = {"All US jobs": 0}
    for slug in INDUSTRY_SLUGS:
        search_order["Industry: " + slug] = len(search_order)

    records = []
    for raw_file in sorted(pull_folder.glob("*.json")):
        with open(raw_file, encoding="utf-8") as file:
            data = json.load(file)
        search_name = raw_file.stem.split("_page")[0]
        if search_name.startswith("industry_"):
            searched_role = "Industry: " + search_name[len("industry_"):]
        else:
            searched_role = "All US jobs"
        for job in data.get("jobs", []):
            record = job.copy()
            record["searched_role"] = searched_role
            record["collected_at"] = collected_at
            records.append(record)

    if not records:
        return pd.DataFrame(columns=POSTING_COLUMNS), pd.DataFrame(columns=["job_id", "skill_name"])

    jobs = pd.DataFrame(records)
    jobs["search_order"] = jobs["searched_role"].map(search_order).fillna(len(search_order))
    jobs = jobs.sort_values(["search_order"], kind="stable")
    first_role = jobs.drop_duplicates(subset=["id"], keep="first").set_index("id")["searched_role"]
    clean = jobs.drop_duplicates(subset=["id"], keep="last").copy()
    clean["searched_role"] = clean["id"].map(first_role)
    clean["last_seen_at"] = collected_at

    for column in ["salaryMin", "salaryMax", "salaryCurrency", "salaryPeriod",
                   "jobLevel", "jobIndustry", "url", "jobGeo", "jobDescription", "pubDate"]:
        if column not in clean.columns:
            clean[column] = pd.NA

    clean = clean.rename(columns={
        "id": "job_id", "jobTitle": "job_title", "companyName": "company_name",
        "jobGeo": "location", "jobDescription": "description", "pubDate": "publication_date",
        "url": "job_url", "jobLevel": "job_level", "jobIndustry": "job_industry",
        "salaryMin": "salary_min", "salaryMax": "salary_max",
        "salaryCurrency": "salary_currency", "salaryPeriod": "salary_period",
    })
    clean["description_clean"] = clean["description"].apply(_clean_html)
    clean["job_industry"] = clean["job_industry"].apply(_industry_text)
    for column in ["job_title", "company_name", "location", "job_level", "job_url"]:
        clean[column] = (
            clean[column].astype("string").str.replace(r"\s+", " ", regex=True).str.strip()
        )
    clean["salary_min"] = pd.to_numeric(clean["salary_min"], errors="coerce")
    clean["salary_max"] = pd.to_numeric(clean["salary_max"], errors="coerce")
    clean["publication_date"] = pd.to_datetime(clean["publication_date"], errors="coerce", utc=True)

    clean["skills"] = clean["description_clean"].apply(_extract_skills)
    job_skills = clean[["job_id", "skills"]].explode("skills").rename(columns={"skills": "skill_name"})
    job_skills = job_skills.dropna(subset=["skill_name"]).drop_duplicates(subset=["job_id", "skill_name"])

    # Write to CSV text and read it back, so every value has exactly the form the
    # notebook's CSV files give the staging tables (dates, salaries such as 145000.0)
    postings_csv = clean[POSTING_COLUMNS].to_csv(index=False)
    skills_csv = job_skills[["job_id", "skill_name"]].to_csv(index=False)
    postings = pd.read_csv(io.StringIO(postings_csv), dtype=str)
    skills = pd.read_csv(io.StringIO(skills_csv), dtype=str)
    return postings, skills


# =============================================================================
# 3. LOAD INTO MYSQL (File 2 Steps 2e, 6, 7, 8, 9 on temporary tables)
# =============================================================================
LOAD_STATEMENTS = [
    # Step 2e: a keyword with no O*NET name and no alias becomes a Jobicy-only skill
    """
    INSERT INTO skills (skill_name, skill_category, skill_source)
    SELECT DISTINCT TRIM(j.skill_name), 'Technology', 'Jobicy'
    FROM tmp_new_job_skills j
    LEFT JOIN skill_aliases a ON a.alias_name = TRIM(j.skill_name)
    WHERE NULLIF(TRIM(j.skill_name), '') IS NOT NULL
      AND a.alias_name IS NULL
    ON DUPLICATE KEY UPDATE skill_source = skills.skill_source
    """,
    # Step 6: companies
    """
    INSERT INTO companies (company_name)
    SELECT DISTINCT TRIM(s.company_name)
    FROM tmp_new_postings s
    WHERE NULLIF(TRIM(s.company_name), '') IS NOT NULL
    ON DUPLICATE KEY UPDATE company_name = VALUES(company_name)
    """,
    # Step 7: job_postings. Same parsing as File 2; role_category uses the
    # rules in jobavenir_roles.py. One difference: searched_role keeps the
    # value of the first pull that saw the posting, as the notebook does when
    # it combines all pulls.
    """
    INSERT INTO job_postings
      (job_id, job_title, company_id, occupation_id, role_category,
       job_geo, job_description, published_at,
       job_url, job_level, job_industry,
       salary_min, salary_max, salary_currency, salary_period,
       searched_role, collected_at, last_seen_at)
    SELECT TRIM(j.job_id),
           TRIM(j.job_title),
           c.company_id,
           NULL,
           __ROLE_CASE__,
           NULLIF(TRIM(j.location), ''),
           NULLIF(j.description_clean, ''),
           CASE
             WHEN TRIM(COALESCE(j.publication_date, ''))
                  REGEXP '^[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}:[0-9]{2}'
             THEN STR_TO_DATE(REPLACE(LEFT(TRIM(j.publication_date), 19), 'T', ' '), '%Y-%m-%d %H:%i:%s')
             ELSE NULL
           END,
           NULLIF(TRIM(j.job_url), ''),
           NULLIF(TRIM(j.job_level), ''),
           NULLIF(TRIM(j.job_industry), ''),
           CASE
             WHEN TRIM(COALESCE(j.salary_min, '')) REGEXP '^[0-9]+([.][0-9]+)?$'
             THEN CAST(TRIM(j.salary_min) AS DECIMAL(12,2))
             ELSE NULL
           END,
           CASE
             WHEN TRIM(COALESCE(j.salary_max, '')) REGEXP '^[0-9]+([.][0-9]+)?$'
             THEN CAST(TRIM(j.salary_max) AS DECIMAL(12,2))
             ELSE NULL
           END,
           NULLIF(UPPER(TRIM(j.salary_currency)), ''),
           NULLIF(LOWER(TRIM(j.salary_period)), ''),
           NULLIF(TRIM(j.searched_role), ''),
           COALESCE(CASE
             WHEN TRIM(COALESCE(j.collected_at, ''))
                  REGEXP '^[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}:[0-9]{2}'
             THEN STR_TO_DATE(REPLACE(LEFT(TRIM(j.collected_at), 19), 'T', ' '), '%Y-%m-%d %H:%i:%s')
             ELSE NULL
           END, CURRENT_TIMESTAMP),
           COALESCE(CASE
             WHEN TRIM(COALESCE(j.last_seen_at, ''))
                  REGEXP '^[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}:[0-9]{2}'
             THEN STR_TO_DATE(REPLACE(LEFT(TRIM(j.last_seen_at), 19), 'T', ' '), '%Y-%m-%d %H:%i:%s')
             ELSE NULL
           END, CURRENT_TIMESTAMP)
    FROM tmp_new_postings j
    LEFT JOIN companies c ON c.company_name = TRIM(j.company_name)
    WHERE NULLIF(TRIM(j.job_id), '') IS NOT NULL
      AND NULLIF(TRIM(j.job_title), '') IS NOT NULL
    ON DUPLICATE KEY UPDATE
      job_title = VALUES(job_title),
      company_id = VALUES(company_id),
      role_category = VALUES(role_category),
      job_geo = VALUES(job_geo),
      job_description = VALUES(job_description),
      published_at = VALUES(published_at),
      job_url = VALUES(job_url),
      job_level = VALUES(job_level),
      job_industry = VALUES(job_industry),
      salary_min = VALUES(salary_min),
      salary_max = VALUES(salary_max),
      salary_currency = VALUES(salary_currency),
      salary_period = VALUES(salary_period),
      searched_role = COALESCE(job_postings.searched_role, VALUES(searched_role)),
      collected_at = LEAST(job_postings.collected_at, VALUES(collected_at)),
      last_seen_at = GREATEST(job_postings.last_seen_at, VALUES(last_seen_at))
    """,
    # Step 8: exact, unambiguous Jobicy title -> O*NET occupation
    """
    UPDATE job_postings jp
    JOIN (
      SELECT LOWER(TRIM(a.job_title)) AS normalized_title,
             MIN(a.occupation_id) AS occupation_id
      FROM (
        SELECT jt.job_title, jt.occupation_id FROM job_titles jt
        UNION ALL
        SELECT o.occupation_title AS job_title, o.occupation_id FROM occupations o
      ) a
      GROUP BY LOWER(TRIM(a.job_title))
      HAVING COUNT(DISTINCT a.occupation_id) = 1
    ) exact_match
      ON LOWER(TRIM(jp.job_title)) = exact_match.normalized_title
    -- last_seen_at is set to itself so its ON UPDATE CURRENT_TIMESTAMP does
    -- not replace the pull time with the time of this update
    SET jp.occupation_id = exact_match.occupation_id,
        jp.last_seen_at = jp.last_seen_at
    WHERE jp.occupation_id IS NULL
    """,
    # Step 9: job_skills, matched through skill_aliases first
    """
    INSERT INTO job_skills (job_id, skill_id, extraction_method)
    SELECT DISTINCT p.job_id, COALESCE(a.skill_id, k.skill_id), 'keyword_match'
    FROM tmp_new_job_skills s
    JOIN job_postings p ON p.job_id = TRIM(s.job_id)
    LEFT JOIN skill_aliases a ON a.alias_name = TRIM(s.skill_name)
    LEFT JOIN skills k ON k.skill_name = TRIM(s.skill_name)
                      AND k.skill_category = 'Technology'
    WHERE NULLIF(TRIM(s.skill_name), '') IS NOT NULL
      AND COALESCE(a.skill_id, k.skill_id) IS NOT NULL
    ON DUPLICATE KEY UPDATE extraction_method = VALUES(extraction_method)
    """,
]


# Step 7's role CASE is built from jobavenir_roles.py, the one place the role rules live
_built_statements = []
for _statement in LOAD_STATEMENTS:
    _built_statements.append(
        _statement.replace("__ROLE_CASE__", roles.role_case_sql("j.job_title", "j.job_industry", indent="           "))
    )
LOAD_STATEMENTS = _built_statements


def _rows_for_insert(table: pd.DataFrame, columns: list) -> list:
    rows = []
    for values in table[columns].itertuples(index=False, name=None):
        row = {}
        for column, value in zip(columns, values):
            row[column] = None if pd.isna(value) else value
        rows.append(row)
    return rows


def load_into_mysql(engine, postings: pd.DataFrame, job_skills: pd.DataFrame) -> dict:
    """Load one cleaned pull. Returns counts for the log and the sidebar."""
    with engine.begin() as connection:     # one transaction; rolls back on any error
        # Same as the top of File 2: the pull times are UTC, so read them as UTC
        connection.exec_driver_sql("SET time_zone = '+00:00'")
        connection.exec_driver_sql("DROP TEMPORARY TABLE IF EXISTS tmp_new_postings")
        connection.exec_driver_sql("DROP TEMPORARY TABLE IF EXISTS tmp_new_job_skills")
        connection.exec_driver_sql("CREATE TEMPORARY TABLE tmp_new_postings LIKE stg_jobicy_postings")
        connection.exec_driver_sql("CREATE TEMPORARY TABLE tmp_new_job_skills LIKE stg_job_skills")

        if len(postings):
            placeholders = ", ".join(":" + column for column in POSTING_COLUMNS)
            connection.execute(
                text(f"INSERT INTO tmp_new_postings ({', '.join(POSTING_COLUMNS)}) VALUES ({placeholders})"),
                _rows_for_insert(postings, POSTING_COLUMNS),
            )
        if len(job_skills):
            connection.execute(
                text("INSERT INTO tmp_new_job_skills (job_id, skill_name) VALUES (:job_id, :skill_name)"),
                _rows_for_insert(job_skills, ["job_id", "skill_name"]),
            )

        before_postings = connection.exec_driver_sql("SELECT COUNT(*) FROM job_postings").scalar()
        before_links = connection.exec_driver_sql("SELECT COUNT(*) FROM job_skills").scalar()
        for statement in LOAD_STATEMENTS:
            connection.execute(text(statement))
        after_postings = connection.exec_driver_sql("SELECT COUNT(*) FROM job_postings").scalar()
        after_links = connection.exec_driver_sql("SELECT COUNT(*) FROM job_skills").scalar()

        connection.exec_driver_sql("DROP TEMPORARY TABLE tmp_new_postings")
        connection.exec_driver_sql("DROP TEMPORARY TABLE tmp_new_job_skills")

    return {
        "postings_in_pull": int(len(postings)),
        "new_postings": int(after_postings - before_postings),
        "new_skill_links": int(after_links - before_links),
        "total_postings": int(after_postings),
    }


# =============================================================================
# 4. THE BACKGROUND THREAD
# =============================================================================
def _make_engine(settings: dict):
    url = URL.create(
        drivername=f"{settings.get('dialect', 'mysql')}+{settings.get('driver', 'pymysql')}",
        username=settings.get("username"),
        password=settings.get("password"),
        host=settings.get("host", "127.0.0.1"),
        port=int(settings.get("port", 3306)),
        database=settings.get("database", "jobavenir_db"),
    )
    return create_engine(url, pool_pre_ping=True, pool_recycle=3600)


def run_update_once(engine) -> str:
    """Pull, clean and load once. Returns a one-line summary."""
    now = datetime.now(timezone.utc)
    pull_folder = collect_new_pull(now)
    if pull_folder is None:
        raise RuntimeError("Jobicy did not answer (no internet, or the API is down)")
    postings, job_skills = clean_pull(pull_folder)
    counts = load_into_mysql(engine, postings, job_skills)
    # Drop the app's cached reads so the next page view shows the new rows
    st.cache_data.clear()
    return (
        f"{counts['postings_in_pull']} postings in the pull, {counts['new_postings']} new, "
        f"{counts['new_skill_links']} new skill links, {counts['total_postings']} in total"
    )


def _next_pull_due(last_pull: Optional[datetime], last_attempt: Optional[datetime]) -> datetime:
    """UPDATE_EVERY_HOURS after the last saved pull, and never sooner than an
    hour after the last attempt, so a failed try is not repeated every few minutes."""
    due = datetime.now(timezone.utc)
    if last_pull is not None:
        due = last_pull + timedelta(hours=UPDATE_EVERY_HOURS)
    if last_attempt is not None:
        due = max(due, last_attempt + timedelta(minutes=MIN_MINUTES_BETWEEN_PULLS))
    return due


def _updater_loop(settings: dict) -> None:
    engine = _make_engine(settings)
    last_attempt = None
    _set_status(last_pull=last_pull_time())
    time.sleep(FIRST_CHECK_DELAY_SECONDS)
    while True:
        last_pull = last_pull_time()        # the notebook may have pulled meanwhile
        due = _next_pull_due(last_pull, last_attempt)
        _set_status(last_pull=last_pull, next_pull=due)
        if datetime.now(timezone.utc) >= due:
            last_attempt = datetime.now(timezone.utc)
            _set_status(running=True)
            _log("pulling new postings from Jobicy")
            try:
                summary = run_update_once(engine)
                _log(summary)
                _set_status(message=summary, error="")
            except Exception as error:
                _log("update failed:\n" + traceback.format_exc())
                _set_status(error=f"{type(error).__name__}: {error}")
            last_pull = last_pull_time()
            _set_status(running=False, last_pull=last_pull, next_pull=_next_pull_due(last_pull, last_attempt))
        time.sleep(CHECK_EVERY_SECONDS)


def start_background_updates(mysql_settings) -> None:
    """Start the updater thread once per Streamlit server (safe to call every run)."""
    if not AUTO_UPDATE:
        return
    for thread in threading.enumerate():
        if thread.name == THREAD_NAME and thread.is_alive():
            return
    settings = dict(mysql_settings)        # plain copy of st.secrets values
    thread = threading.Thread(target=_updater_loop, args=(settings,), name=THREAD_NAME, daemon=True)
    thread.start()
    _log(f"started; pulls from Jobicy every {UPDATE_EVERY_HOURS} hours while the app runs")


def status_text() -> str:
    """One line for the sidebar, e.g. 'Jobs updated: Dec 6, 2:10 PM · next about 6:10 PM'."""
    if not AUTO_UPDATE:
        return "Automatic job updates are off"
    with _STATUS_LOCK:
        last_pull = STATUS["last_pull"]
        next_pull = STATUS["next_pull"]
        running = STATUS["running"]
        error = STATUS["error"]
    if last_pull is None:
        last_pull = last_pull_time()
    if running:
        return "Collecting new jobs from Jobicy…"

    def local(moment: datetime) -> str:
        return moment.astimezone().strftime("%b %d, %I:%M %p").replace(" 0", " ")

    parts = []
    if last_pull is not None:
        parts.append("Jobs updated " + local(last_pull))
    if next_pull is not None and next_pull > datetime.now(timezone.utc):
        parts.append("next about " + local(next_pull).split(", ")[1])
    elif next_pull is not None:
        parts.append("next update in a few minutes")
    if error:
        parts.append("last try failed")
    return " · ".join(parts) if parts else f"Jobs update every {UPDATE_EVERY_HOURS} hours"
