import os
import sqlite3
import time

import requests

from job_store import DB_PATH
from score import score_job

SECONDS_BETWEEN_MODEL_CALLS = 4


def fetch_text(url):
    response = requests.post(
        "https://api.exa.ai/contents",
        headers={
            "x-api-key": os.environ["EXA_API_KEY"],
            "Content-Type": "application/json",
        },
        json={"urls": [url], "text": {"maxCharacters": 3000}},
        timeout=30,
    )
    response.raise_for_status()
    results = response.json().get("results", [])
    return results[0].get("text", "") if results else ""


with sqlite3.connect(DB_PATH) as connection:
    rows = connection.execute(
        "SELECT url, title, company, location, salary FROM jobs WHERE status = 'new' AND fit_score IS NULL"
    ).fetchall()

print(f"{len(rows)} jobs to score")

for url, title, company, location, salary in rows:
    try:
        text = fetch_text(url)
        job = {"title": title, "text": text}
        details = {
            "title": title,
            "company": company,
            "location": location,
            "salary": salary,
        }
        rating = score_job(job, details)
        fit_score = int(rating.get("fit_score") or 0)
        fit_reason = rating.get("reason") or ""
    except Exception as error:
        print(f"   ! failed for {title}: {error}")
        continue

    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            "UPDATE jobs SET fit_score = ?, fit_reason = ?, category = COALESCE(category, 'science') WHERE url = ?",
            (fit_score, fit_reason, url),
        )
    print(f"   {fit_score}/10  {title[:60]} | {company}")
    time.sleep(SECONDS_BETWEEN_MODEL_CALLS)
