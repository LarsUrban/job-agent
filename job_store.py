import os
import re
import sqlite3
from datetime import date
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "job-agent-data" / "jobs.db"
DB_PATH = os.environ.get("JOB_DB_PATH", str(DEFAULT_DB_PATH))

LEGAL_SUFFIXES = ["gmbh", "ag", "se", "inc", "ltd", "llc", "co", "kg"]

EXTRA_COLUMNS = {
    "location": "TEXT",
    "salary": "TEXT",
    "category": "TEXT",
    "fit_score": "INTEGER",
    "fit_reason": "TEXT",
}


def init_db():
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                url TEXT PRIMARY KEY,
                title TEXT,
                company TEXT,
                posted_date TEXT,
                first_seen TEXT,
                status TEXT
            )
            """
        )
        existing_columns = [
            row[1] for row in connection.execute("PRAGMA table_info(jobs)")
        ]
        for column, column_type in EXTRA_COLUMNS.items():
            if column not in existing_columns:
                connection.execute(
                    f"ALTER TABLE jobs ADD COLUMN {column} {column_type}"
                )


def normalize_company(company):
    words = re.findall(r"[a-z0-9]+", (company or "").lower())
    words = [word for word in words if word not in LEGAL_SUFFIXES]
    return "".join(words)


def normalize_title(title):
    return "".join(re.findall(r"[a-z0-9]+", (title or "").lower()))


def is_known(url, title="", company=""):
    with sqlite3.connect(DB_PATH) as connection:
        if connection.execute("SELECT 1 FROM jobs WHERE url = ?", (url,)).fetchone():
            return True
        if not title or not company:
            return False
        key = (normalize_company(company), normalize_title(title))
        for stored_title, stored_company in connection.execute(
            "SELECT title, company FROM jobs"
        ):
            if (
                normalize_company(stored_company),
                normalize_title(stored_title),
            ) == key:
                return True
    return False


def add_job(
    url,
    title,
    company,
    posted_date=None,
    status="new",
    location=None,
    salary=None,
    category=None,
    fit_score=None,
    fit_reason=None,
):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO jobs
                (url, title, company, posted_date, first_seen, status,
                 location, salary, category, fit_score, fit_reason)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                url,
                title,
                company,
                posted_date,
                date.today().isoformat(),
                status,
                location,
                salary,
                category,
                fit_score,
                fit_reason,
            ),
        )


def set_job_status(url, status):
    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            "UPDATE jobs SET status = ? WHERE url = ? AND status != ?",
            (status, url, status),
        )
        return cursor.rowcount
