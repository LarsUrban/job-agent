import html
import os
import re
import time

from careers import fetch_career_jobs
from extract import extract_details
from job_store import add_job, init_db, is_known
from linkedin_alerts import fetch_alert_jobs, find_original
from notify import send_email
from score import score_job
from search import search_jobs
from notion_store import add_job_page
from notion_sync import sync_from_notion

QUERIES = {
    "science": [
        "Job posting: we are hiring a Computational Chemist in Germany, apply now",
        "Job posting: Simulation Scientist position in Munich, apply now",
        "Job posting: Quantum Chemistry Scientist or Electronic Structure Scientist in Switzerland or Germany",
        "Job posting: Scientific Software Engineer HPC C++ numerical simulation in Germany",
        "Job posting: Machine Learning Scientist for chemistry or materials in Germany, Austria or Switzerland",
    ],
    "consulting": [
        "Job posting: Consultant or Associate for PhD graduates at a strategy consulting firm in Germany",
        "Job posting: management consulting entry for PhDs and scientists in Munich, Zurich or Vienna",
    ],
}

DACH_COUNTRIES = {"DE", "AT", "CH"}
SECONDS_BETWEEN_MODEL_CALLS = 1
MIN_SCORE_TO_SHOW = 5
MIN_SCORE_TO_NOTIFY = 6

# Category under which jobs from LinkedIn job alerts are filed. The alerts
# are set up for consulting roles, so this is the default.
LINKEDIN_CATEGORY = os.environ.get("LINKEDIN_CATEGORY", "consulting")
# Status of the bookkeeping row that marks a LinkedIn job as already handled,
# so that Exa is not asked again for it in later runs.
LINKEDIN_SEEN_STATUS = "linkedin_seen"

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

    title = details.get("title") or job["title"]
    company = details.get("company") or ""
    location = details.get("location") or None
    salary = details.get("salary") or None
    posted_date = job["posted_date"] or None

    if not details.get("is_job_posting"):
        status = "not_a_job"
    elif details.get("country") not in DACH_COUNTRIES:
        status = "outside_dach"
    elif is_known(job["url"], title, company):
        status = "duplicate"
    else:
        status = "new"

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
    )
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
    }

    if notion_enabled():
        try:
            add_job_page(new_job)
        except Exception as error:
            print(f"   ! notion failed: {error}")

    return new_job


def process_linkedin_alerts():
    new_jobs = []
    for alert_job in fetch_alert_jobs():
        if is_known(alert_job.url, alert_job.title, alert_job.company):
            continue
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
        result = process_job(job, LINKEDIN_CATEGORY)
        if result:
            new_jobs.append(result)
        add_job(
            alert_job.url,
            alert_job.title,
            alert_job.company,
            status=LINKEDIN_SEEN_STATUS,
            location=alert_job.location,
            category=LINKEDIN_CATEGORY,
        )
    return new_jobs


def print_report(new_jobs):
    for category in QUERIES:
        jobs = [job for job in new_jobs if job["category"] == category]
        shown = sorted(
            [job for job in jobs if job["fit_score"] >= MIN_SCORE_TO_SHOW],
            key=lambda job: job["fit_score"],
            reverse=True,
        )
        hidden_count = len(jobs) - len(shown)
        print(
            f"\n===== {category.upper()}: {len(shown)} jobs with score >= {MIN_SCORE_TO_SHOW} ({hidden_count} lower) ====="
        )
        for job in shown:
            print(f"\n{job['fit_score']}/10  {job['title']} | {job['company']}")
            print(
                f"   {job['location'] or 'location unknown'} | {job['salary'] or 'salary not stated'} | posted {job['posted_date'] or 'unknown'}"
            )
            print(f"   {job['fit_reason']}")
            print(f"   {job['url']}")


def build_email_html(jobs):
    parts = []
    notion_url = os.environ.get("NOTION_DATABASE_URL")
    if notion_url:
        parts.append(
            f'<p><a href="{html.escape(notion_url)}"><b>Open all jobs in Notion</b></a></p>'
        )
    for category in QUERIES:
        category_jobs = sorted(
            [job for job in jobs if job["category"] == category],
            key=lambda job: job["fit_score"],
            reverse=True,
        )
        if not category_jobs:
            continue
        parts.append(f"<h2>{html.escape(category.capitalize())}</h2>")
        for job in category_jobs:
            parts.append(
                "<p>"
                f"<b>{job['fit_score']}/10 &nbsp; "
                f'<a href="{html.escape(job["url"])}">{html.escape(job["title"])}</a></b><br>'
                f"{html.escape(job['company'])} | {html.escape(job['location'] or 'location unknown')} | "
                f"{html.escape(job['salary'] or 'salary not stated')} | posted {html.escape(job['posted_date'] or 'unknown')}<br>"
                f"<i>{html.escape(job['fit_reason'])}</i>"
                "</p>"
            )
    return "\n".join(parts)


def notify(new_jobs):
    if not os.environ.get("RESEND_API_KEY") or not os.environ.get("NOTIFY_EMAIL"):
        print("\nNo email settings found, skipping notification.")
        return
    good_jobs = [job for job in new_jobs if job["fit_score"] >= MIN_SCORE_TO_NOTIFY]
    if not good_jobs:
        print("\nNo new jobs above the notification threshold, no email sent.")
        return
    subject = f"job-agent: {len(good_jobs)} new matching job{'s' if len(good_jobs) != 1 else ''}"
    send_email(subject, build_email_html(good_jobs))
    print(f"\nNotification sent for {len(good_jobs)} jobs.")


def main():
    init_db()
    sync_from_notion()
    new_jobs = []
    for category, queries in QUERIES.items():
        for query in queries:
            print(f"\n[{category}] Searching: {query}")
            for job in search_jobs(query):
                result = process_job(job, category)
                if result:
                    new_jobs.append(result)
    print("\n[career boards] Fetching jobs directly from company career pages")
    for category, job in fetch_career_jobs():
        result = process_job(job, category)
        if result:
            new_jobs.append(result)
    print("\n[linkedin] Reading LinkedIn job alerts from Gmail")
    new_jobs.extend(process_linkedin_alerts())
    print_report(new_jobs)
    notify(new_jobs)


if __name__ == "__main__":
    main()
