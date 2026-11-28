"""Score jobs again and update both jobs.db and the Notion board.

Without options, all jobs with status new and no usable score or no reason
are scored. With --category, all jobs with status new in that track are
scored again, for example after a change of the candidate profile. With
--url, exactly the given jobs are scored again, whatever their status.
"""

import argparse
import os
import sqlite3
import time

import requests

import job_store
from notion_store import fetch_all_pages, notion_request, text_value
from pipeline import EXCLUDED_TITLE_PATTERN, notion_enabled
from score import load_profile, score_job

SECONDS_BETWEEN_MODEL_CALLS = 4
MAX_TEXT_CHARACTERS = 3000


def fetch_text(url):
    response = requests.post(
        "https://api.exa.ai/contents",
        headers={
            "x-api-key": os.environ["EXA_API_KEY"],
            "Content-Type": "application/json",
        },
        json={"urls": [url], "text": {"maxCharacters": MAX_TEXT_CHARACTERS}},
        timeout=30,
    )
    response.raise_for_status()
    results = response.json().get("results", [])
    return results[0].get("text", "") if results else ""


def select_rows(category, urls=None):
    columns = "url, title, company, location, salary"
    if urls:
        placeholders = ", ".join("?" for _ in urls)
        query = f"SELECT {columns} FROM jobs WHERE url IN ({placeholders})"
        parameters = tuple(urls)
    elif category:
        query = f"SELECT {columns} FROM jobs WHERE status = 'new' AND category = ?"
        parameters = (category,)
    else:
        query = (
            f"SELECT {columns} FROM jobs WHERE status = 'new' AND "
            "(fit_score IS NULL OR fit_reason IS NULL OR fit_reason = '')"
        )
        parameters = ()
    with sqlite3.connect(job_store.DB_PATH) as connection:
        return connection.execute(query, parameters).fetchall()


def notion_page_ids_by_link():
    page_ids = {}
    for page in fetch_all_pages():
        link = page["properties"]["Link"].get("url")
        if link:
            page_ids[link] = page["id"]
    return page_ids


def update_notion(page_id, fit_score, fit_reason):
    notion_request(
        "PATCH",
        f"/pages/{page_id}",
        {
            "properties": {
                "Score": {"number": fit_score},
                "Reason": text_value(fit_reason),
            }
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--category", help="score all new jobs of this track again")
    parser.add_argument(
        "--url", action="append", help="score this job again, can be given several times"
    )
    parser.add_argument("--dry-run", action="store_true", help="only count the jobs")
    arguments = parser.parse_args()
    if not arguments.dry_run:
        # Stop right away without a profile, instead of failing on every job
        load_profile()

    rows = [
        row
        for row in select_rows(arguments.category, arguments.url)
        if not EXCLUDED_TITLE_PATTERN.search(row[1] or "")
    ]
    print(f"{len(rows)} jobs to score")
    if arguments.dry_run:
        for _, title, company, _, _ in rows:
            print(f"   {(title or '')[:60]} | {company}")
        return

    page_ids = notion_page_ids_by_link() if notion_enabled() else {}

    for url, title, company, location, salary in rows:
        try:
            job = {"title": title, "text": fetch_text(url)}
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

        with sqlite3.connect(job_store.DB_PATH) as connection:
            connection.execute(
                "UPDATE jobs SET fit_score = ?, fit_reason = ? WHERE url = ?",
                (fit_score, fit_reason, url),
            )
        notion_note = ""
        if url in page_ids:
            try:
                update_notion(page_ids[url], fit_score, fit_reason)
            except Exception as error:
                notion_note = f"  ! notion failed: {error}"
        else:
            notion_note = "  (not in Notion)"
        print(f"   {fit_score}/10  {(title or '')[:60]} | {company}{notion_note}")
        time.sleep(SECONDS_BETWEEN_MODEL_CALLS)


if __name__ == "__main__":
    main()
