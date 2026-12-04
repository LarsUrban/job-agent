"""Fetch open positions directly from the career boards of target companies.

Supported applicant tracking systems (ATS) are Greenhouse, Lever, Ashby,
Personio and SmartRecruiters. Every job is returned in the same format as
search.search_jobs, so the pipeline can process both sources the same way.
Postings with a known location outside the accepted countries from the search
settings (search_config.toml) are dropped here already, to save model calls
later.

For companies whose career site has no open API (for example Workday or SAP
SuccessFactors), the board type "exa" searches their career domains with Exa
instead. To save Exa credits, each of these boards is searched only every
EXA_ROTATION_DAYS days, in turns.

The list of companies is read from a TOML file (see
career_boards.example.toml). Its path is taken from the environment variable
CAREER_BOARDS_PATH, by default ../job-agent-data/career_boards.toml.

Usage for a quick test:
    uv run careers.py
"""

import os
import re
import tomllib
from datetime import UTC, date, datetime
from pathlib import Path
from xml.etree import ElementTree

import requests
from markdownify import markdownify

from job_store import is_known
from search import search_new_jobs
from search_config import load_search_config

TIMEOUT_SECONDS = 30
MAX_TEXT_CHARACTERS = 3000
SMARTRECRUITERS_PAGE_SIZE = 100
EXA_ROTATION_DAYS = int(os.environ.get("EXA_ROTATION_DAYS", "3"))
EXA_DEFAULT_DOMAINS = ["myworkdayjobs.com", "successfactors.com", "successfactors.eu"]
DEFAULT_BOARDS_PATH = (
    Path(__file__).resolve().parent.parent / "job-agent-data" / "career_boards.toml"
)
BOARDS_PATH = Path(os.environ.get("CAREER_BOARDS_PATH", str(DEFAULT_BOARDS_PATH)))


def is_accepted_location(location_text, country_code=""):
    """Return False only if the location is known and clearly not accepted.

    A country code is compared with the accepted countries, including the
    other_countries. A free-text location is checked against the location
    keywords, and if no keywords are configured, it is not filtered at all.
    """
    config = load_search_config()
    if country_code:
        return country_code.upper() in config.accepted_countries
    if not location_text or not config.location_keywords:
        return True
    location_lower = location_text.lower()
    return any(keyword in location_lower for keyword in config.location_keywords)


def html_to_text(html_text):
    text = markdownify(html_text or "")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def build_job(title, url, posted_date, company, location, description):
    """Return a job dict in the format used by search.search_jobs."""
    text = f"Company: {company}\nLocation: {location or 'unknown'}\n\n{description}"
    return {
        "title": title,
        "url": url,
        "posted_date": (posted_date or "")[:10],
        "text": text[:MAX_TEXT_CHARACTERS],
    }


def get_json(url, params=None):
    response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


def fetch_greenhouse(board):
    data = get_json(
        f"https://boards-api.greenhouse.io/v1/boards/{board['slug']}/jobs",
        params={"content": "true"},
    )
    jobs = []
    for posting in data.get("jobs", []):
        location = (posting.get("location") or {}).get("name") or ""
        if not is_accepted_location(location):
            continue
        jobs.append(
            build_job(
                posting.get("title") or "",
                posting["absolute_url"],
                posting.get("updated_at"),
                board["company"],
                location,
                html_to_text(posting.get("content")),
            )
        )
    return jobs


def fetch_lever(board):
    postings = get_json(
        f"https://api.lever.co/v0/postings/{board['slug']}",
        params={"mode": "json"},
    )
    jobs = []
    for posting in postings:
        location = (posting.get("categories") or {}).get("location") or ""
        if not is_accepted_location(location, posting.get("country") or ""):
            continue
        created_at = posting.get("createdAt")
        posted_date = (
            datetime.fromtimestamp(created_at / 1000, tz=UTC).date().isoformat()
            if created_at
            else ""
        )
        sections = [posting.get("descriptionPlain") or ""]
        for section in posting.get("lists") or []:
            sections.append(section.get("text") or "")
            sections.append(html_to_text(section.get("content")))
        sections.append(posting.get("additionalPlain") or "")
        jobs.append(
            build_job(
                posting.get("text") or "",
                posting["hostedUrl"],
                posted_date,
                board["company"],
                location,
                "\n".join(section for section in sections if section),
            )
        )
    return jobs


def fetch_ashby(board):
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{board['slug']}")
    jobs = []
    for posting in data.get("jobs", []):
        if posting.get("isListed") is False:
            continue
        location = posting.get("location") or ""
        postal_address = (posting.get("address") or {}).get("postalAddress") or {}
        country = postal_address.get("addressCountry") or ""
        # Ashby gives the country as a name (for example "Germany"), not as a code.
        if not is_accepted_location(f"{location} {country}".strip()):
            continue
        jobs.append(
            build_job(
                posting.get("title") or "",
                posting["jobUrl"],
                posting.get("publishedAt"),
                board["company"],
                location,
                posting.get("descriptionPlain") or "",
            )
        )
    return jobs


def fetch_personio(board):
    response = None
    for domain in ("de", "com"):
        candidate = requests.get(
            f"https://{board['slug']}.jobs.personio.{domain}/xml",
            timeout=TIMEOUT_SECONDS,
        )
        if candidate.status_code == 200 and "<workzag-jobs" in candidate.text:
            response = candidate
            break
    if response is None:
        raise RuntimeError(f"no Personio feed found for '{board['slug']}'")

    jobs = []
    for position in ElementTree.fromstring(response.content).findall("position"):
        location = position.findtext("office") or ""
        if not is_accepted_location(location):
            continue
        sections = []
        for description in position.iter("jobDescription"):
            sections.append(description.findtext("name") or "")
            sections.append(html_to_text(description.findtext("value")))
        job_id = position.findtext("id")
        jobs.append(
            build_job(
                position.findtext("name") or "",
                f"https://{board['slug']}.jobs.personio.{domain}/job/{job_id}",
                position.findtext("createdAt"),
                board["company"],
                location,
                "\n".join(section for section in sections if section),
            )
        )
    return jobs


def fetch_smartrecruiters(board):
    base_url = f"https://api.smartrecruiters.com/v1/companies/{board['slug']}/postings"
    postings = []
    offset = 0
    while True:
        data = get_json(
            base_url, params={"limit": SMARTRECRUITERS_PAGE_SIZE, "offset": offset}
        )
        page = data.get("content", [])
        postings.extend(page)
        offset += len(page)
        if not page or offset >= data.get("totalFound", 0):
            break

    jobs = []
    for posting in postings:
        location_data = posting.get("location") or {}
        location = ", ".join(
            part
            for part in (location_data.get("city"), location_data.get("country"))
            if part
        )
        if not is_accepted_location(location, location_data.get("country") or ""):
            continue
        # The list does not contain the description, so fetch it per posting.
        details = get_json(f"{base_url}/{posting['id']}")
        sections = ((details.get("jobAd") or {}).get("sections")) or {}
        description = "\n\n".join(
            html_to_text(section.get("text"))
            for section in sections.values()
            if isinstance(section, dict)
        )
        url = (
            details.get("postingUrl")
            or f"https://jobs.smartrecruiters.com/{board['slug']}/{posting['id']}"
        )
        jobs.append(
            build_job(
                posting.get("name") or "",
                url,
                posting.get("releasedDate"),
                board["company"],
                location,
                description,
            )
        )
    return jobs


def fetch_exa(board):
    config = load_search_config()
    roles = config.get_track(board["category"]).roles
    region_text = f" in {config.region}" if config.region else ""
    query = board.get("query") or (
        f"Job posting at {board['company']}{region_text} for {roles}"
    )
    return search_new_jobs(
        query,
        board.get("domains") or EXA_DEFAULT_DOMAINS,
        is_known,
    )


ATS_FETCHERS = {
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "ashby": fetch_ashby,
    "personio": fetch_personio,
    "smartrecruiters": fetch_smartrecruiters,
    "exa": fetch_exa,
}


def load_boards():
    """Return the list of career boards from the TOML file, or [] if missing."""
    if not BOARDS_PATH.exists():
        print(f"No career board file at {BOARDS_PATH}, skipping career boards.")
        return []
    with BOARDS_PATH.open("rb") as boards_file:
        boards = tomllib.load(boards_file).get("boards", [])
    track_names = load_search_config().track_names
    for board in boards:
        if board.get("ats") not in ATS_FETCHERS:
            raise ValueError(
                f"Unknown ats '{board.get('ats')}' for {board.get('company')} "
                f"in {BOARDS_PATH}"
            )
        if board.get("category") not in track_names:
            raise ValueError(
                f"Unknown category '{board.get('category')}' for {board.get('company')} "
                f"in {BOARDS_PATH}, it must be one of the tracks "
                f"{', '.join(track_names)} from the search settings"
            )
    return boards


def boards_for_today(boards, day=None):
    """Return all API boards and today's share of the Exa boards, leaving out
    boards whose track is not due today (see every_days in the search
    settings)."""
    day = day or date.today()
    today = day.toordinal()
    config = load_search_config()
    selected = []
    exa_index = 0
    for board in boards:
        if board["ats"] != "exa":
            selected.append(board)
            continue
        if exa_index % EXA_ROTATION_DAYS == today % EXA_ROTATION_DAYS:
            selected.append(board)
        exa_index += 1
    return [board for board in selected if config.get_track(board["category"]).is_due(day)]


def fetch_career_jobs():
    """Return a list of (category, job) pairs from all career boards."""
    results = []
    for board in boards_for_today(load_boards()):
        try:
            jobs = ATS_FETCHERS[board["ats"]](board)
        except Exception as error:
            print(f"! career board {board['company']} failed: {error}")
            continue
        print(f"Career board {board['company']}: {len(jobs)} job(s)")
        results.extend((board["category"], job) for job in jobs)
    return results


if __name__ == "__main__":
    for category, job in fetch_career_jobs():
        print(f"[{category}] {job['posted_date'] or '----------'}  {job['title']}")
        print(f"   {job['url']}")
