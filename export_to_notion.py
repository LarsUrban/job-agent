import sqlite3

from job_store import DB_PATH
from notion_store import add_job_page, fetch_statuses

columns = [
    "url",
    "title",
    "company",
    "posted_date",
    "first_seen",
    "status",
    "location",
    "salary",
    "category",
    "fit_score",
    "fit_reason",
]

with sqlite3.connect(DB_PATH) as connection:
    rows = connection.execute(
        f"""
        SELECT {", ".join(columns)} FROM jobs
        WHERE status IN ('new', 'applied', 'watch')
        ORDER BY fit_score DESC
        """
    ).fetchall()

already_in_notion = fetch_statuses()
print(
    f"{len(rows)} relevant jobs in the database, {len(already_in_notion)} already in Notion"
)

for row in rows:
    job = dict(zip(columns, row))
    if job["url"] in already_in_notion:
        continue
    add_job_page(job)
    print(f"   added: {job['title'][:60]} | {job['company']}")
