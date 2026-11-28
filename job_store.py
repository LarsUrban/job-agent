import os
import re
import sqlite3
import unicodedata
from datetime import date
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "job-agent-data" / "jobs.db"
DB_PATH = os.environ.get("JOB_DB_PATH", str(DEFAULT_DB_PATH))

LEGAL_SUFFIXES = ["gmbh", "ag", "se", "inc", "ltd", "llc", "co", "kg"]
FILLER_WORDS = ["und", "and", "fuer", "for", "of", "the", "der", "die", "das"]
UMLAUTS = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}

EXTRA_COLUMNS = {
    "location": "TEXT",
    "salary": "TEXT",
    "category": "TEXT",
    "fit_score": "INTEGER",
    "fit_reason": "TEXT",
    # Link of the stored job this one refers to. For status duplicate the
    # original posting, for a new job an earlier posting that was closed.
    "related_url": "TEXT",
}

# Old status names and their current names. Databases created before a
# rename are updated once when init_db runs.
RENAMED_STATUSES = {
    "outside_dach": "wrong_country",
}


def init_db():
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                url TEXT PRIMARY KEY,
                title TEXT,
                company TEXT,
                posted_date TEXT,
                first_seen TEXT,
                status TEXT
            )
            """
        )
        existing_columns = [
            row[1] for row in connection.execute("PRAGMA table_info(jobs)")
        ]
        for column, column_type in EXTRA_COLUMNS.items():
            if column not in existing_columns:
                connection.execute(
                    f"ALTER TABLE jobs ADD COLUMN {column} {column_type}"
                )
        for old_status, new_status in RENAMED_STATUSES.items():
            connection.execute(
                "UPDATE jobs SET status = ? WHERE status = ?",
                (new_status, old_status),
            )


def company_words(company):
    text = (company or "").lower()
    for umlaut, replacement in UMLAUTS.items():
        text = text.replace(umlaut, replacement)
    words = re.findall(r"[a-z0-9]+", text)
    return [
        word
        for word in words
        if word not in LEGAL_SUFFIXES and word not in FILLER_WORDS
    ]


def normalize_company(company):
    return "".join(company_words(company))


def same_company(first, second):
    # Equal word lists match. A longer name also matches when it only adds
    # words after a shorter name of at least two words, e.g.
    # "Helmholtz Zentrum Berlin" and
    # "Helmholtz-Zentrum Berlin für Materialien und Energie".
    first_words = company_words(first)
    second_words = company_words(second)
    if not first_words or not second_words:
        return False
    if first_words == second_words:
        return True
    shorter, longer = sorted([first_words, second_words], key=len)
    return len(shorter) >= 2 and longer[: len(shorter)] == shorter


CURRENCIES = {
    "chf": "CHF",
    "eur": "EUR",
    "€": "EUR",
    "usd": "USD",
    "$": "USD",
    "gbp": "GBP",
    "£": "GBP",
    "czk": "CZK",
    "kč": "CZK",
}
CURRENCY_PATTERN = re.compile(
    "|".join(re.escape(symbol) for symbol in CURRENCIES), re.IGNORECASE
)
# A number with thousands groups ("99,000", "66.900,00", "90'000", "29 662")
# or a plain number ("99", "99.5"), optionally followed by k. Numbers
# followed by % are bonus shares, not salary.
SALARY_NUMBER_PATTERN = re.compile(
    r"(\d{1,3}(?:[.,'’  ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
    r"(\s*k)?(?!\s*%)",
    re.IGNORECASE,
)
# Values below this are read as thousands, e.g. "99 - 154 CHF".
THOUSANDS_THRESHOLD = 1000

CITY_SEPARATORS = re.compile(r",|·|/|\bor\b|\boder\b|\(")
CITY_ALIASES = {
    "munchen": "munich",
    "koln": "cologne",
    "zurich": "zurich",
    "zuerich": "zurich",
    "genf": "geneva",
    "geneve": "geneva",
    "wien": "vienna",
    "nurnberg": "nuremberg",
}


def salary_number(text, has_k):
    # Drops cents and thousands separators: "66.900,00" -> 66900, "99.5" -> 99.5
    if re.fullmatch(r"\d+[.,]\d{1,2}", text):
        value = float(text.replace(",", "."))
    else:
        value = float(re.sub(r"\D", "", re.sub(r"[.,]\d{1,2}$", "", text)))
    if has_k or value < THOUSANDS_THRESHOLD:
        value *= 1000
    return round(value)


def parse_salary_range(salary):
    """Returns (low, high, currency) or None when no amount with a currency is found."""
    text = salary or ""
    currency_match = CURRENCY_PATTERN.search(text)
    if not currency_match:
        return None
    numbers = [
        salary_number(match.group(1), bool(match.group(2)))
        for match in SALARY_NUMBER_PATTERN.finditer(text)
    ][:2]
    if not numbers:
        return None
    return min(numbers), max(numbers), CURRENCIES[currency_match.group(0).lower()]


def same_salary_range(first, second):
    first_range = parse_salary_range(first)
    second_range = parse_salary_range(second)
    return first_range is not None and first_range == second_range


def main_city(location):
    # First place named in the location, without accents and in English
    # where a common alias exists: "München, Bayern" -> "munich"
    first_part = CITY_SEPARATORS.split(location or "")[0]
    plain = unicodedata.normalize("NFKD", first_part.lower())
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    city = "".join(re.findall(r"[a-z0-9]+", plain.replace("ß", "ss")))
    return CITY_ALIASES.get(city, city)


def same_city(first, second):
    first_city = main_city(first)
    return bool(first_city) and first_city != "remote" and first_city == main_city(second)


def normalize_title(title):
    return "".join(re.findall(r"[a-z0-9]+", (title or "").lower()))


# Title words that say little about the actual position. A shared word from
# this list is not enough to call two postings the same position.
GENERIC_TITLE_WORDS = {
    "senior", "junior", "lead", "principal", "scientist", "engineer",
    "researcher", "ml", "machine", "learning", "ai", "data",
}
MIN_TITLE_WORD_LENGTH = 3


def specialist_words(title):
    # "Senior Quantum Chemistry ML Scientist (m/w/d)" -> {"quantum", "chemistry"}
    words = company_words(title)
    return {
        word
        for word in words
        if len(word) >= MIN_TITLE_WORD_LENGTH and word not in GENERIC_TITLE_WORDS
    }


def is_reposting(title, company, location, salary, stored):
    # Same company, city and salary range and at least one shared specialist
    # word in the title, e.g. a position posted again under a new title.
    stored_title, stored_company, stored_location, stored_salary = stored
    return (
        same_company(company, stored_company)
        and same_city(location, stored_location)
        and same_salary_range(salary, stored_salary)
        and bool(specialist_words(title) & specialist_words(stored_title))
    )


# A stored job with one of these statuses does not hide a new posting of the
# same position. The position may have opened again, so the new posting is
# kept and only points to the earlier one.
CLOSED_STATUSES = {"closed"}

# Rows with these statuses only stand for another stored row: a duplicate for
# its original, linkedin_seen for the job found from a LinkedIn alert. They
# count only by their link, never by title, so they cannot keep a position
# known after the row they stand for was closed.
LINK_ONLY_STATUSES = ("duplicate", "linkedin_seen")


def matching_jobs(title, company, location, salary):
    """Yields (url, status) of stored jobs that are the same position, oldest first."""
    if not title or not company:
        return
    title_key = normalize_title(title)
    with sqlite3.connect(DB_PATH) as connection:
        placeholders = ", ".join("?" for _ in LINK_ONLY_STATUSES)
        rows = connection.execute(
            "SELECT url, status, title, company, location, salary FROM jobs "
            f"WHERE status NOT IN ({placeholders}) ORDER BY first_seen",
            LINK_ONLY_STATUSES,
        ).fetchall()
    for stored_url, stored_status, *stored in rows:
        stored_title, stored_company = stored[0], stored[1]
        same_title = normalize_title(stored_title) == title_key
        if (same_title and same_company(company, stored_company)) or is_reposting(
            title, company, location, salary, stored
        ):
            yield stored_url, stored_status


def find_known_job(url, title="", company="", location=None, salary=None):
    """Returns the url of the stored job that this posting repeats, or None.
    The same link always counts. Otherwise jobs with a closed status are
    skipped, see find_closed_posting."""
    with sqlite3.connect(DB_PATH) as connection:
        if connection.execute("SELECT 1 FROM jobs WHERE url = ?", (url,)).fetchone():
            return url
    for stored_url, stored_status in matching_jobs(title, company, location, salary):
        if stored_status not in CLOSED_STATUSES:
            return stored_url
    return None


def find_closed_posting(title, company, location=None, salary=None):
    """Returns the url of a stored job with a closed status that is the same
    position, or None."""
    for stored_url, stored_status in matching_jobs(title, company, location, salary):
        if stored_status in CLOSED_STATUSES:
            return stored_url
    return None


def is_known(url, title="", company="", location=None, salary=None):
    return find_known_job(url, title, company, location, salary) is not None


def add_job(
    url,
    title,
    company,
    posted_date=None,
    status="new",
    location=None,
    salary=None,
    category=None,
    fit_score=None,
    fit_reason=None,
    related_url=None,
):
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO jobs
                (url, title, company, posted_date, first_seen, status,
                 location, salary, category, fit_score, fit_reason, related_url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                url,
                title,
                company,
                posted_date,
                date.today().isoformat(),
                status,
                location,
                salary,
                category,
                fit_score,
                fit_reason,
                related_url,
            ),
        )


def mark_duplicate(url, original_url):
    """Sets a stored job to status duplicate of original_url. Returns the
    number of changed rows, 0 when the job is not stored."""
    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            "UPDATE jobs SET status = 'duplicate', related_url = ? WHERE url = ?",
            (original_url, url),
        )
        return cursor.rowcount


def set_job_status(url, status):
    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            "UPDATE jobs SET status = ? WHERE url = ? AND status != ?",
            (status, url, status),
        )
        return cursor.rowcount
