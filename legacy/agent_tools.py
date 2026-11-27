import re
from datetime import date

import requests
from smolagents import tool

from job_store import add_job, init_db, is_known

MAX_AGE_DAYS = 60

init_db()


@tool
def check_known_job(url: str, title: str, company: str) -> bool:
    """
    Checks whether a job posting is already stored in the database, either by its link
    or by the same company and job title (the same job is often listed on several job boards).
    Use this before reporting a job, and skip jobs that are already known.

    Args:
        url: The link to the job posting.
        title: The job title.
        company: The company name.
    """
    return is_known(url, title, company)


@tool
def save_job(
    url: str,
    title: str,
    company: str,
    posted_date: str = "",
    location: str = "",
    salary: str = "",
) -> str:
    """
    Saves a job posting to the database and decides whether it may be reported.
    Only report a job to the user if this tool returns a message starting with 'ACCEPTED'.
    Never guess or invent a posted_date or a salary. If the page shows no value, pass an empty string.

    Args:
        url: The link to the job posting.
        title: The job title.
        company: The company name.
        posted_date: The publication date exactly as found, in the format YYYY-MM-DD, or an empty string if no date was found.
        location: The work location as stated in the posting, e.g. 'Munich' or 'Remote (Germany)', or an empty string if unknown.
        salary: The salary exactly as stated in the posting, e.g. 'EUR 80,000 - 95,000 per year', or an empty string if not stated. Ignore salaries marked as estimated by a job board.
    """
    location = location or None
    salary = salary or None
    details = f"{title} at {company} | Location: {location or 'unknown'} | Salary: {salary or 'not stated'}"

    if is_known(url, title, company):
        return f"REJECTED (already known): {details}"

    if not posted_date:
        add_job(url, title, company, None, "date_unknown", location, salary)
        return f"ACCEPTED (date unknown): {details}"

    try:
        age_days = (date.today() - date.fromisoformat(posted_date)).days
    except ValueError:
        add_job(url, title, company, None, "date_unknown", location, salary)
        return f"ACCEPTED (date unreadable): {details}"

    if age_days > MAX_AGE_DAYS:
        add_job(url, title, company, posted_date, "too_old", location, salary)
        return f"REJECTED (posted {age_days} days ago): {details}"

    add_job(url, title, company, posted_date, "new", location, salary)
    return f"ACCEPTED (posted {age_days} days ago): {details}"


@tool
def get_greenhouse_posting_date(url: str) -> str:
    """
    Returns the first publication date (YYYY-MM-DD) of a job posting hosted on Greenhouse.
    Only works for links containing 'greenhouse.io/<board>/jobs/<id>'.

    Args:
        url: The link to the Greenhouse job posting.
    """
    match = re.search(r"greenhouse\.io/([^/]+)/jobs/(\d+)", url)
    if not match:
        return "Not a Greenhouse job link."
    board, job_id = match.groups()
    api_url = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}"
    response = requests.get(api_url, timeout=20)
    if response.status_code != 200:
        return "Job not found on Greenhouse, it is probably closed."
    return response.json()["first_published"][:10]


@tool
def search_recent_jobs(query: str) -> str:
    """
    Searches the web for job postings published within the last MAX_AGE_DAYS days.
    Returns title, link, publication date and a short excerpt for each result.
    Phrase the query as a description of the page you are looking for,
    e.g. 'Job posting: we are hiring a Computational Chemist in Munich, apply now'.

    Args:
        query: The search query in English.
    """
    import os
    from datetime import timedelta

    start_date = (date.today() - timedelta(days=MAX_AGE_DAYS)).isoformat()
    response = requests.post(
        "https://api.exa.ai/search",
        headers={
            "x-api-key": os.environ["EXA_API_KEY"],
            "Content-Type": "application/json",
        },
        json={
            "query": query,
            "numResults": 10,
            "startPublishedDate": start_date,
            "contents": {"highlights": True},
        },
        timeout=30,
    )
    response.raise_for_status()
    results = response.json().get("results", [])
    if not results:
        return "No recent results found."
    lines = []
    for result in results:
        published = (result.get("publishedDate") or "unknown")[:10]
        excerpt = " ".join(result.get("highlights") or [])[:300]
        lines.append(
            f"[{result.get('title', '')}]({result['url']})\nPublished: {published}\n{excerpt}"
        )
    return "\n\n".join(lines)
