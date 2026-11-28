import re
import sqlite3

import job_store
from extract import ask_model, parse_json
from job_store import (
    CLOSED_STATUSES,
    LINK_ONLY_STATUSES,
    main_city,
    normalize_title,
    parse_salary_range,
    same_company,
)

GENDER_MARKERS = re.compile(
    r"\(?\b(?:[mwfdx]\s*/\s*[mwfdx](?:\s*/\s*[mwfdx])?|all genders|gn\*?)\)?",
    re.IGNORECASE,
)

SAME_POSITION_PROMPT = """Job postings from the same employer are listed below.
Decide which of the numbered candidates are exactly the same open position as the new posting.

Count a candidate for the same role written differently, for example a direct translation between German and English, or the same title with added gender markers, location or company name.
Do not count a candidate if one of the two titles names a team, product, client segment, specialization, practice area, topic or focus that the other title does not name. Also do not count it if the seniority level, the location or the salary range differs. This holds even when the roles are related. A location or salary given as unknown is not a difference.
When in doubt, do not count it.

Return only a JSON object with one key:
- "matches": a list with the numbers of all matching candidates, or [] if none match

New title: {title}
New location: {location}
New salary: {salary}

Candidates:
{candidates}"""


def clean_title(title):
    return normalize_title(GENDER_MARKERS.sub(" ", title or ""))


def init_pair_cache():
    with sqlite3.connect(job_store.DB_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS position_pairs (
                first_key TEXT,
                second_key TEXT,
                same_position INTEGER,
                PRIMARY KEY (first_key, second_key)
            )
            """
        )


# Raise this when SAME_POSITION_PROMPT changes, so answers to the old prompt
# are not reused.
PROMPT_VERSION = 3


def position_key(job):
    location = normalize_title(job.get("location") or "")
    salary = normalize_title(job.get("salary") or "")
    return f"v{PROMPT_VERSION}|{clean_title(job['title'])}|{location}|{salary}"


def cached_answer(first_key, second_key):
    with sqlite3.connect(job_store.DB_PATH) as connection:
        row = connection.execute(
            "SELECT same_position FROM position_pairs "
            "WHERE first_key = ? AND second_key = ?",
            (first_key, second_key),
        ).fetchone()
    return None if row is None else bool(row[0])


def store_answer(first_key, second_key, answer):
    with sqlite3.connect(job_store.DB_PATH) as connection:
        connection.execute(
            "INSERT OR REPLACE INTO position_pairs VALUES (?, ?, ?)",
            (first_key, second_key, int(answer)),
        )


def find_same_position(job, candidates):
    # job and candidates are dicts with "title" and optionally "location".
    # Returns the first candidate that is the same position, or None.
    unknown = []
    for candidate in candidates:
        if clean_title(job["title"]) == clean_title(candidate["title"]):
            return candidate
        first_key, second_key = sorted([position_key(job), position_key(candidate)])
        answer = cached_answer(first_key, second_key)
        if answer:
            return candidate
        if answer is None:
            unknown.append(candidate)
    if not unknown:
        return None
    candidate_lines = "\n".join(
        f"{number}. {candidate['title']} | {candidate.get('location') or 'unknown'}"
        f" | {candidate.get('salary') or 'unknown'}"
        for number, candidate in enumerate(unknown, start=1)
    )
    prompt = SAME_POSITION_PROMPT.format(
        title=job["title"],
        location=job.get("location") or "unknown",
        salary=job.get("salary") or "unknown",
        candidates=candidate_lines,
    )
    matches = parse_json(ask_model(prompt, "claude")).get("matches") or []
    match = None
    for number, candidate in enumerate(unknown, start=1):
        answer = number in matches
        first_key, second_key = sorted([position_key(job), position_key(candidate)])
        store_answer(first_key, second_key, answer)
        if answer and match is None:
            match = candidate
    return match


def could_be_same_position(job, stored):
    # Skips stored jobs whose city or salary range is known on both sides and
    # differs. Those cannot be a reposting, so no model call is needed.
    first_city = main_city(job.get("location"))
    second_city = main_city(stored.get("location"))
    if first_city and second_city and first_city != second_city:
        return False
    first_salary = parse_salary_range(job.get("salary"))
    second_salary = parse_salary_range(stored.get("salary"))
    return not (first_salary and second_salary and first_salary != second_salary)


def find_stored_same_position(job):
    """Asks the model whether a stored job of the same company is the same
    position. job is a dict with title, company, location and salary.
    Returns the stored job as a dict with url and status, or None. Jobs with
    an open status are offered first, so they win over closed ones."""
    if not job.get("title") or not job.get("company"):
        return None
    with sqlite3.connect(job_store.DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        skipped = ("not_a_job", "excluded_title", *LINK_ONLY_STATUSES)
        placeholders = ", ".join("?" for _ in skipped)
        rows = connection.execute(
            "SELECT url, status, title, company, location, salary FROM jobs "
            f"WHERE title != '' AND status NOT IN ({placeholders}) "
            "ORDER BY first_seen",
            skipped,
        ).fetchall()
    candidates = [
        dict(row)
        for row in rows
        if same_company(job["company"], row["company"])
        and could_be_same_position(job, dict(row))
    ]
    candidates.sort(key=lambda candidate: candidate["status"] in CLOSED_STATUSES)
    if not candidates:
        return None
    return find_same_position(job, candidates)
