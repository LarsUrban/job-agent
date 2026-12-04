import html
import os
import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import date

from careers import fetch_career_jobs
from duplicates import find_stored_same_position, init_pair_cache
from extract import NO_TRACK, extract_details
from job_store import (
    CLOSED_STATUSES,
    DB_PATH,
    add_job,
    find_closed_posting,
    find_known_job,
    init_db,
    is_known,
)
from linkedin_alerts import fetch_alert_jobs, find_original
from notify import send_email
from score import load_profile, score_job
from search import search_jobs
from search_config import load_search_config
from notion_store import add_job_page, earlier_posting_note, fetch_all_pages
from notion_sync import read_page, sync_from_notion

SECONDS_BETWEEN_MODEL_CALLS = 1
# The first email of each day also lists open jobs with at least the remind
# score from the search settings that are still marked New or Watch.
REMIND_STATUSES = {"new", "watch"}

# Status of the bookkeeping row that marks a LinkedIn job as already handled,
# so that Exa is not asked again for it in later runs.
LINKEDIN_SEEN_STATUS = "linkedin_seen"

# The pipeline stops starting new jobs after this many minutes, so that the
# run ends, and the database is saved, before the time limit of the GitHub
# workflow (90 minutes). Jobs not reached are handled in the next run.
DEFAULT_MAX_MINUTES = 70

# Jobs that fit none of the tracks are stored with this status and not scored.
NO_TRACK_STATUS = "no_track"
# Scored jobs that stay below the board thresholds of the search settings are
# stored with this status and not written to Notion or sent by email.
BELOW_BOARD_STATUS = "below_board"


@dataclass
class RunStats:
    """Counts for the summary at the end of a run. Only numbers, because the
    summary is shown in the public GitHub Actions log."""

    duplicates: int = 0
    reopened_after_closed: int = 0
    linkedin_alerts: int = 0
    linkedin_alerts_processed: int = 0
    notion_removed: int | str = "skipped"


run_stats = RunStats()

# Titles matching this pattern are skipped before any model call, because they
# are internships, student jobs, apprenticeships, theses or recruiting events.
EXCLUDED_TITLE_PATTERN = re.compile(
    r"\b("
    r"praktik\w*|intern|interns|internships?|werkstudent\w*|working students?|"
    r"ausbildung\w*|apprentice\w*|duales studium|dual stud\w*|"
    r"abschlussarbeit\w*|bachelorarbeit\w*|masterarbeit\w*|thesis|"
    r"summer associates?|minijob\w*|aushilfe\w*|"
    r"livestream|workshop|recruiting-event"
    r")\b",
    re.IGNORECASE,
)


def notion_enabled():
    return bool(
        os.environ.get("NOTION_TOKEN") and os.environ.get("NOTION_DATA_SOURCE_ID")
    )


def find_repeat(url, title, company, location, salary):
    """Returns (is_duplicate, related_url). A posting that repeats a stored
    open job is a duplicate of it. One that only repeats a closed job is kept,
    and related_url points to the earlier posting."""
    known_url = find_known_job(url, title, company, location, salary)
    if known_url:
        return True, known_url
    job = {"title": title, "company": company, "location": location, "salary": salary}
    try:
        match = find_stored_same_position(job)
    except Exception as error:
        print(f"   ! duplicate check failed, keeping job: {error}")
        match = None
    if match and match["status"] not in CLOSED_STATUSES:
        return True, match["url"]
    if match:
        return False, match["url"]
    return False, find_closed_posting(title, company, location, salary)


def process_job(job, category):
    if is_known(job["url"]):
        return None

    if EXCLUDED_TITLE_PATTERN.search(job["title"]):
        # Store the job so it is skipped right away in later runs.
        add_job(
            job["url"],
            job["title"],
            "",
            job["posted_date"] or None,
            "excluded_title",
            category=category,
        )
        print(f"   excluded_title     -  {job['title'][:60]}")
        return None

    try:
        details = extract_details(job)
        time.sleep(SECONDS_BETWEEN_MODEL_CALLS)
    except Exception as error:
        print(f"   ! extraction failed: {error}")
        return None

    config = load_search_config()
    track = details.get("track")
    if track and track != NO_TRACK:
        category = track

    title = details.get("title") or job["title"]
    company = details.get("company") or ""
    location = details.get("location") or None
    salary = details.get("salary") or None
    posted_date = job["posted_date"] or None

    related_url = None
    if not details.get("is_job_posting"):
        status = "not_a_job"
    elif details.get("country") not in config.accepted_countries:
        status = "wrong_country"
    elif track == NO_TRACK:
        status = NO_TRACK_STATUS
    else:
        is_duplicate, related_url = find_repeat(job["url"], title, company, location, salary)
        status = "duplicate" if is_duplicate else "new"

    fit_score = None
    fit_reason = None
    if status == "new":
        try:
            rating = score_job(job, details)
            fit_score = int(rating.get("fit_score") or 0)
            fit_reason = rating.get("reason") or ""
            time.sleep(SECONDS_BETWEEN_MODEL_CALLS)
        except Exception as error:
            print(f"   ! scoring failed: {error}")
        if fit_score is not None and not config.is_on_board(fit_score, details.get("country")):
            status = BELOW_BOARD_STATUS

    add_job(
        job["url"],
        title,
        company,
        posted_date,
        status,
        location,
        salary,
        category,
        fit_score,
        fit_reason,
        related_url,
    )
    if status == "duplicate":
        run_stats.duplicates += 1
    score_text = f"{fit_score}/10" if fit_score is not None else "-"
    print(f"   {status:<13} {score_text:>5}  {title[:60]} | {company}")

    if status != "new":
        return None

    new_job = {
        "title": title,
        "company": company,
        "location": location,
        "salary": salary,
        "posted_date": posted_date,
        "first_seen": time.strftime("%Y-%m-%d"),
        "status": "new",
        "url": job["url"],
        "category": category,
        "fit_score": fit_score or 0,
        "fit_reason": fit_reason or "",
        "notes": earlier_posting_note(related_url) if related_url else "",
    }
    if related_url:
        run_stats.reopened_after_closed += 1
        print(f"   earlier posting was closed: {related_url}")

    if notion_enabled():
        try:
            add_job_page(new_job)
        except Exception as error:
            print(f"   ! notion failed: {error}")

    return new_job


def process_linkedin_alerts():
    linkedin_track = load_search_config().linkedin_track
    new_jobs = []
    for alert_job in fetch_alert_jobs():
        run_stats.linkedin_alerts += 1
        if is_known(alert_job.url, alert_job.title, alert_job.company, alert_job.location):
            continue
        run_stats.linkedin_alerts_processed += 1
        if EXCLUDED_TITLE_PATTERN.search(alert_job.title):
            job = {"title": alert_job.title, "url": alert_job.url, "posted_date": ""}
        else:
            try:
                job = find_original(alert_job)
            except Exception as error:
                print(f"   ! exa lookup failed: {error}")
                continue
            print(
                f"   linkedin {job['source']:<10} {alert_job.title[:50]} | {alert_job.company}"
            )
        result = process_job(job, linkedin_track)
        if result:
            new_jobs.append(result)
        # Points the alert to the stored job it led to, if that is another row
        related_url = job["url"] if job["url"] != alert_job.url and is_known(job["url"]) else None
        add_job(
            alert_job.url,
            alert_job.title,
            alert_job.company,
            status=LINKEDIN_SEEN_STATUS,
            location=alert_job.location,
            category=linkedin_track,
            related_url=related_url,
        )
    return new_jobs


def print_report(new_jobs):
    config = load_search_config()
    for category in config.track_names:
        jobs = [job for job in new_jobs if job["category"] == category]
        shown = sorted(
            [job for job in jobs if job["fit_score"] >= config.min_score_to_show],
            key=lambda job: job["fit_score"],
            reverse=True,
        )
        hidden_count = len(jobs) - len(shown)
        print(
            f"\n===== {category.upper()}: {len(shown)} jobs with score >= {config.min_score_to_show} ({hidden_count} lower) ====="
        )
        for job in shown:
            print(f"\n{job['fit_score']}/10  {job['title']} | {job['company']}")
            print(
                f"   {job['location'] or 'location unknown'} | {job['salary'] or 'salary not stated'} | posted {job['posted_date'] or 'unknown'}"
            )
            print(f"   {job['fit_reason']}")
            print(f"   {job['url']}")


def job_html(job):
    status_note = " &nbsp; <i>(Watch)</i>" if job.get("status") == "watch" else ""
    return (
        "<p>"
        f"<b>{job['fit_score']}/10 &nbsp; "
        f'<a href="{html.escape(job["url"])}">{html.escape(job["title"])}</a></b>{status_note}<br>'
        f"{html.escape(job['company'] or '')} | {html.escape(job['location'] or 'location unknown')} | "
        f"{html.escape(job['salary'] or 'salary not stated')} | posted {html.escape(job['posted_date'] or 'unknown')}<br>"
        f"<i>{html.escape(job['fit_reason'] or '')}</i>"
        "</p>"
    )


def build_email_html(new_jobs, open_top_jobs=None):
    config = load_search_config()
    parts = []
    notion_url = os.environ.get("NOTION_DATABASE_URL")
    if notion_url:
        parts.append(
            f'<p><a href="{html.escape(notion_url)}"><b>Open all jobs in Notion</b></a></p>'
        )
    if not new_jobs:
        parts.append("<p>No new matching jobs in this run.</p>")
    for category in config.track_names:
        category_jobs = sorted(
            [job for job in new_jobs if job["category"] == category],
            key=lambda job: job["fit_score"],
            reverse=True,
        )
        if not category_jobs:
            continue
        parts.append(f"<h2>New: {html.escape(category.capitalize())}</h2>")
        parts.extend(job_html(job) for job in category_jobs)
    if open_top_jobs:
        parts.append(
            f"<h2>Still open: top picks you have not applied to yet</h2>"
            f"<p>Score {config.min_score_to_remind} or higher, status New or Watch in Notion. "
            "Set the status to Applied, Not interested or Closed to remove a job from this list.</p>"
        )
        parts.extend(job_html(job) for job in open_top_jobs)
    return "\n".join(parts)


def fetch_open_top_jobs(exclude_urls):
    """Open jobs with a high score, taken from Notion if it is connected."""
    min_score = load_search_config().min_score_to_remind
    if notion_enabled():
        rows = [read_page(page) for page in fetch_all_pages()]
    else:
        with sqlite3.connect(DB_PATH) as connection:
            connection.row_factory = sqlite3.Row
            rows = [dict(row) for row in connection.execute("SELECT * FROM jobs")]
    open_jobs = [
        row
        for row in rows
        if row.get("status") in REMIND_STATUSES
        and (row.get("fit_score") or 0) >= min_score
        and row.get("url")
        and row["url"] not in exclude_urls
    ]
    return sorted(open_jobs, key=lambda job: job["fit_score"], reverse=True)


def reminder_sent_today():
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS email_log (day TEXT PRIMARY KEY)")
        row = connection.execute(
            "SELECT 1 FROM email_log WHERE day = ?", (date.today().isoformat(),)
        ).fetchone()
    return row is not None


def mark_reminder_sent():
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            "INSERT OR IGNORE INTO email_log VALUES (?)", (date.today().isoformat(),)
        )


def notify(new_jobs):
    """Send the first email of the day always, with new jobs and open top picks.

    Later runs of the same day only send an email if there are new good jobs,
    so that the reminder does not arrive twice.
    """
    if not os.environ.get("RESEND_API_KEY") or not os.environ.get("NOTIFY_EMAIL"):
        print("\nNo email settings found, skipping notification.")
        return
    min_score = load_search_config().min_score_to_notify
    good_jobs = [job for job in new_jobs if job["fit_score"] >= min_score]
    first_email_of_day = not reminder_sent_today()
    if not first_email_of_day and not good_jobs:
        print("\nNo new jobs above the notification threshold, no email sent.")
        return

    open_top_jobs = []
    if first_email_of_day:
        try:
            open_top_jobs = fetch_open_top_jobs({job["url"] for job in good_jobs})
        except Exception as error:
            print(f"\n! could not load open top picks: {error}")

    subject = f"job-agent: {len(good_jobs)} new matching job{'s' if len(good_jobs) != 1 else ''}"
    if first_email_of_day:
        subject += f", {len(open_top_jobs)} open top pick{'s' if len(open_top_jobs) != 1 else ''}"
    send_email(subject, build_email_html(good_jobs, open_top_jobs))
    if first_email_of_day:
        mark_reminder_sent()
    print(f"\nEmail sent with {len(good_jobs)} new jobs and {len(open_top_jobs)} open top picks.")


def summary_markdown(stats, new_jobs, min_score_to_notify):
    """A table with numbers only, no titles, companies or links."""
    above_threshold = sum(1 for job in new_jobs if job["fit_score"] >= min_score_to_notify)
    rows = [
        ("New jobs", len(new_jobs)),
        (f"New jobs with score {min_score_to_notify} or higher", above_threshold),
        ("Duplicates", stats.duplicates),
        ("New postings of a closed position", stats.reopened_after_closed),
        ("LinkedIn alerts in emails", stats.linkedin_alerts),
        ("LinkedIn alerts processed (not seen before)", stats.linkedin_alerts_processed),
        ("Removed from Notion as duplicates", stats.notion_removed),
    ]
    lines = ["## job-agent run", "", "| | Count |", "|---|---:|"]
    lines += [f"| {label} | {value} |" for label, value in rows]
    return "\n".join(lines) + "\n"


def write_summary(stats, new_jobs, min_score_to_notify):
    text = summary_markdown(stats, new_jobs, min_score_to_notify)
    print("\n" + text)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as summary_file:
            summary_file.write(text)


class Deadline:
    """Tells when the run has used up its time budget."""

    def __init__(self, minutes):
        self.end = time.monotonic() + minutes * 60
        self.reported = False

    def passed(self):
        if time.monotonic() < self.end:
            return False
        if not self.reported:
            print("\n! Time budget used up, the remaining jobs follow in the next run")
            self.reported = True
        return True


def max_minutes():
    try:
        return float(os.environ.get("MAX_RUN_MINUTES", DEFAULT_MAX_MINUTES))
    except ValueError:
        return DEFAULT_MAX_MINUTES


def main():
    global run_stats
    run_stats = RunStats()
    deadline = Deadline(max_minutes())
    config = load_search_config()
    # Stop right away without a profile, instead of failing on every job
    load_profile()
    init_db()
    init_pair_cache()
    run_stats.notion_removed = sync_from_notion()
    new_jobs = []
    for track in config.tracks:
        if not track.is_due():
            print(f"\n[{track.name}] Not due today, searched every {track.every_days} days")
            continue
        for query in track.queries:
            if deadline.passed():
                break
            print(f"\n[{track.name}] Searching: {query}")
            for job in search_jobs(query):
                if deadline.passed():
                    break
                result = process_job(job, track.name)
                if result:
                    new_jobs.append(result)
    if not deadline.passed():
        print("\n[career boards] Fetching jobs directly from company career pages")
        for category, job in fetch_career_jobs():
            if deadline.passed():
                break
            result = process_job(job, category)
            if result:
                new_jobs.append(result)
    if not deadline.passed():
        print("\n[linkedin] Reading LinkedIn job alerts from Gmail")
        new_jobs.extend(process_linkedin_alerts())
    try:
        print_report(new_jobs)
        notify(new_jobs)
    finally:
        write_summary(run_stats, new_jobs, config.min_score_to_notify)


if __name__ == "__main__":
    main()
