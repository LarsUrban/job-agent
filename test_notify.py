import sqlite3

from job_store import DB_PATH
from pipeline import build_email_html
from notify import send_email

with sqlite3.connect(DB_PATH) as connection:
    rows = connection.execute(
        """
        SELECT title, company, location, salary, posted_date, url, category, fit_score, fit_reason
        FROM jobs
        WHERE status = 'new' AND fit_score >= 7
        """
    ).fetchall()

columns = [
    "title",
    "company",
    "location",
    "salary",
    "posted_date",
    "url",
    "category",
    "fit_score",
    "fit_reason",
]
jobs = [dict(zip(columns, row)) for row in rows]

send_email(f"job-agent test: {len(jobs)} jobs", build_email_html(jobs))
print(f"Test email with {len(jobs)} jobs sent.")
