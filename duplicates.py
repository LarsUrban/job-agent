import re
import sqlite3

from extract import ask_model, parse_json
from job_store import DB_PATH, normalize_title

GENDER_MARKERS = re.compile(
    r"\(?\b(?:[mwfdx]\s*/\s*[mwfdx](?:\s*/\s*[mwfdx])?|all genders|gn\*?)\)?",
    re.IGNORECASE,
)

SAME_POSITION_PROMPT = """Job postings from the same employer are listed below.
Decide which of the numbered candidate titles name exactly the same open position as the new title.

Count a candidate only for the same role written differently, for example a direct translation between German and English, or the same title with added gender markers, location or company name.
Do not count a candidate if one of the two titles names a team, product, client segment, specialization, practice area, topic or focus that the other title does not name. Also do not count it if the seniority level or the location differs. This holds even when the roles are related.
When in doubt, do not count it.

Return only a JSON object with one key:
- "matches": a list with the numbers of all matching candidates, or [] if none match

New title: {title}
New location: {location}

Candidates:
{candidates}"""


def clean_title(title):
    return normalize_title(GENDER_MARKERS.sub(" ", title or ""))


def init_pair_cache():
    with sqlite3.connect(DB_PATH) as connection:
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


def position_key(job):
    location = normalize_title(job.get("location") or "")
    return f"{clean_title(job['title'])}|{location}"


def cached_answer(first_key, second_key):
    with sqlite3.connect(DB_PATH) as connection:
        row = connection.execute(
            "SELECT same_position FROM position_pairs "
            "WHERE first_key = ? AND second_key = ?",
            (first_key, second_key),
        ).fetchone()
    return None if row is None else bool(row[0])


def store_answer(first_key, second_key, answer):
    with sqlite3.connect(DB_PATH) as connection:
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
        for number, candidate in enumerate(unknown, start=1)
    )
    prompt = SAME_POSITION_PROMPT.format(
        title=job["title"],
        location=job.get("location") or "unknown",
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
