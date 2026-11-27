import sqlite3
import sys

from job_store import DB_PATH

min_score = int(sys.argv[1]) if len(sys.argv) > 1 else 0

with sqlite3.connect(DB_PATH) as connection:
    rows = connection.execute(
        """
        SELECT category, fit_score, title, company, location, salary, posted_date, url
        FROM jobs
        WHERE status = 'new'
        ORDER BY category, fit_score DESC
        """
    ).fetchall()

current_category = None
for category, fit_score, title, company, location, salary, posted_date, url in rows:
    if fit_score is not None and fit_score < min_score:
        continue
    if category != current_category:
        current_category = category
        print(f"\n===== {(category or 'uncategorized').upper()} =====")
    score_text = f"{fit_score}/10" if fit_score is not None else "not scored"
    print(f"\n{score_text}  {title} | {company}")
    print(
        f"   {location or 'location unknown'} | {salary or 'salary not stated'} | posted {posted_date or 'unknown'}"
    )
    print(f"   {url}")
