"""Score jobs again and update both jobs.db and the Notion board.

Without options, all open jobs with no usable score or no reason are scored.
With --category, all open jobs in that track are scored again, and with --all
every open job, for example after a change of the candidate profile. With
--url, exactly the given jobs are scored again, whatever their status. Open
jobs are those with status new, below_board or no_track.

With --retriage, the model first sorts each job into a track again (and reads
its country), as after a change of the tracks in the search settings. Jobs
with status no_track are only scored again together with --retriage.

Afterwards each job is placed by the board thresholds of the search settings.
Jobs that reach the board are updated in Notion or added to it. Jobs below the
thresholds or without a track are kept in jobs.db only, and their Notion page
is moved to the trash if its status there is still New. Pages you have moved
to Watch, Applied or another status are never removed.
"""

import argparse
import os
import sqlite3
import time

import requests

import job_store
from extract import NO_TRACK, extract_details
from notion_store import (
    STATUS_FROM_NOTION,
    add_job_page,
    fetch_all_pages,
    notion_request,
    text_value,
)
from notion_sync import sync_from_notion
from pipeline import (
    BELOW_BOARD_STATUS,
    EXCLUDED_TITLE_PATTERN,
    NO_TRACK_STATUS,
    notion_enabled,
)
from score import load_profile, score_job
from search_config import load_search_config

SECONDS_BETWEEN_MODEL_CALLS = 4
MAX_TEXT_CHARACTERS = 3000
OPEN_STATUSES = ("new", BELOW_BOARD_STATUS, NO_TRACK_STATUS)
COLUMNS = "url, title, company, location, salary, posted_date, first_seen, status, category"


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


def select_rows(category, urls=None, all_open=False, retriage=False):
    """Return the stored jobs to score again as dicts."""
    statuses = OPEN_STATUSES if retriage else ("new", BELOW_BOARD_STATUS)
    status_placeholders = ", ".join("?" for _ in statuses)
    if urls:
        placeholders = ", ".join("?" for _ in urls)
        query = f"SELECT {COLUMNS} FROM jobs WHERE url IN ({placeholders})"
        parameters = tuple(urls)
    elif all_open:
        query = f"SELECT {COLUMNS} FROM jobs WHERE status IN ({status_placeholders})"
        parameters = statuses
    elif category:
        query = (
            f"SELECT {COLUMNS} FROM jobs WHERE status IN ({status_placeholders}) "
            "AND category = ?"
        )
        parameters = (*statuses, category)
    else:
        query = (
            f"SELECT {COLUMNS} FROM jobs WHERE status = 'new' AND "
            "(fit_score IS NULL OR fit_reason IS NULL OR fit_reason = '')"
        )
        parameters = ()
    with sqlite3.connect(job_store.DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(query, parameters)]


def notion_pages_by_link():
    """Map each job link on the board to (page id, status)."""
    pages = {}
    for page in fetch_all_pages():
        properties = page["properties"]
        link = properties["Link"].get("url")
        status_option = (properties.get("Status") or {}).get("select") or {}
        if link:
            pages[link] = (page["id"], STATUS_FROM_NOTION.get(status_option.get("name"), "new"))
    return pages


def update_notion(page_id, fit_score, fit_reason, category):
    properties = {
        "Score": {"number": fit_score},
        "Reason": text_value(fit_reason),
    }
    if category:
        properties["Track"] = {"select": {"name": category}}
    notion_request("PATCH", f"/pages/{page_id}", {"properties": properties})


def trash_notion_page(page_id):
    notion_request("PATCH", f"/pages/{page_id}", {"in_trash": True})


def rate(row, retriage):
    """Return (status, category, fit_score, fit_reason) for one stored job."""
    config = load_search_config()
    text = fetch_text(row["url"])
    category = row["category"]
    # Jobs stored before other_countries existed were all in a preferred country
    country = next(iter(sorted(config.countries)))
    details = {
        "title": row["title"],
        "company": row["company"],
        "location": row["location"],
        "salary": row["salary"],
    }
    if retriage or row["status"] == NO_TRACK_STATUS:
        extracted = extract_details({"title": row["title"] or "", "text": text})
        time.sleep(SECONDS_BETWEEN_MODEL_CALLS)
        country = extracted.get("country") or country
        if extracted.get("track") == NO_TRACK:
            return NO_TRACK_STATUS, category, None, None
        category = extracted.get("track") or category
    rating = score_job({"title": row["title"], "text": text}, details)
    fit_score = int(rating.get("fit_score") or 0)
    fit_reason = rating.get("reason") or ""
    status = "new" if config.is_on_board(fit_score, country) else BELOW_BOARD_STATUS
    return status, category, fit_score, fit_reason


def store(row, status, category, fit_score, fit_reason):
    """Write the new rating to jobs.db. Only open statuses are changed, so a
    job you have marked in Notion keeps its status."""
    with sqlite3.connect(job_store.DB_PATH) as connection:
        connection.execute(
            "UPDATE jobs SET fit_score = ?, fit_reason = ?, category = ? WHERE url = ?",
            (fit_score, fit_reason, category, row["url"]),
        )
        if row["status"] in OPEN_STATUSES:
            connection.execute(
                "UPDATE jobs SET status = ? WHERE url = ?", (status, row["url"])
            )


def update_board(row, status, category, fit_score, fit_reason, pages):
    """Bring the Notion board in line with the new rating. Returns a short note."""
    page_id, notion_status = pages.get(row["url"], (None, None))
    if status == "new" or (page_id and notion_status != "new"):
        if page_id:
            update_notion(page_id, fit_score, fit_reason, category)
            return ""
        add_job_page(
            {
                "title": row["title"],
                "company": row["company"],
                "location": row["location"],
                "salary": row["salary"],
                "posted_date": row["posted_date"],
                "first_seen": row["first_seen"],
                "status": "new",
                "url": row["url"],
                "category": category,
                "fit_score": fit_score,
                "fit_reason": fit_reason,
            }
        )
        return "  (added to Notion)"
    if page_id:
        trash_notion_page(page_id)
        return "  (removed from Notion)"
    return ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--category", help="score all open jobs of this track again")
    parser.add_argument("--all", action="store_true", help="score all open jobs again")
    parser.add_argument(
        "--url", action="append", help="score this job again, can be given several times"
    )
    parser.add_argument(
        "--retriage", action="store_true", help="sort the jobs into tracks again first"
    )
    parser.add_argument("--dry-run", action="store_true", help="only count the jobs")
    arguments = parser.parse_args()
    job_store.init_db()
    if not arguments.dry_run:
        # Stop right away without a profile, instead of failing on every job
        load_profile()
        # Take over status changes made in Notion, so they are respected
        sync_from_notion()

    rows = [
        row
        for row in select_rows(arguments.category, arguments.url, arguments.all, arguments.retriage)
        if not EXCLUDED_TITLE_PATTERN.search(row["title"] or "")
    ]
    print(f"{len(rows)} jobs to score")
    if arguments.dry_run:
        for row in rows:
            print(f"   {(row['title'] or '')[:60]} | {row['company']}")
        return

    pages = notion_pages_by_link() if notion_enabled() else {}

    for row in rows:
        title = (row["title"] or "")[:60]
        try:
            status, category, fit_score, fit_reason = rate(row, arguments.retriage)
        except Exception as error:
            print(f"   ! failed for {title}: {error}")
            continue
        store(row, status, category, fit_score, fit_reason)
        note = ""
        if pages or notion_enabled():
            try:
                note = update_board(row, status, category, fit_score, fit_reason, pages)
            except Exception as error:
                note = f"  ! notion failed: {error}"
        score_text = f"{fit_score}/10" if fit_score is not None else "  -  "
        print(f"   {score_text:>5}  {category or '-':<10} {title} | {row['company']}{note}")
        time.sleep(SECONDS_BETWEEN_MODEL_CALLS)


if __name__ == "__main__":
    main()
