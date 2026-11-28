"""Read LinkedIn job alert emails from Gmail via IMAP and find the original postings.

Needs GMAIL_ADDRESS and GMAIL_APP_PASSWORD (a Google app password).
The mailbox is opened read-only, so no email is marked as read.
"""

import email
import imaplib
import os
import re
from dataclasses import dataclass
from datetime import date, timedelta
from email.message import Message
from urllib.parse import urlparse

from job_boards import JOB_BOARD_DOMAINS
from search import MAX_TEXT_CHARACTERS, exa_post

IMAP_HOST = "imap.gmail.com"
ALERT_SENDER = "jobalerts-noreply@linkedin.com"
LOOKBACK_DAYS = int(os.environ.get("LINKEDIN_LOOKBACK_DAYS", "3"))
JOB_ID_PATTERN = re.compile(r"linkedin\.com/comm/jobs/view/(\d+)")
BLOCK_SEPARATOR = re.compile(r"^-{10,}\s*$", re.MULTILINE)
IMAP_MONTHS = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]

# Matching of Exa results against the job from the alert email
SEARCH_RESULTS = 5
MIN_TITLE_COVERAGE = 0.8
GENDER_TAG = re.compile(
    r"\((?:[mwfdx/|,.\s]|divers|all genders|mensch)+\)", re.IGNORECASE
)
TITLE_FILLER_WORDS = {
    "in",
    "bei",
    "und",
    "and",
    "the",
    "für",
    "for",
    "at",
    "job",
    "als",
}
GENERIC_COMPANY_WORDS = {
    "gmbh",
    "mbh",
    "ag",
    "se",
    "kg",
    "co",
    "inc",
    "ltd",
    "company",
    "consulting",
    "partner",
    "group",
    "deutschland",
    "germany",
    "dach",
    "beratung",
    "services",
    "international",
    "und",
    "and",
    "the",
}
UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


@dataclass
class AlertJob:
    linkedin_id: str
    title: str
    company: str
    location: str

    @property
    def url(self) -> str:
        """Clean job link without the login token from the email."""
        return f"https://www.linkedin.com/jobs/view/{self.linkedin_id}/"

    def summary(self) -> str:
        return (
            "Job from a LinkedIn job alert\n"
            f"Title: {self.title}\nCompany: {self.company}\nLocation: {self.location}"
        )


# Reading the alert emails


def is_configured() -> bool:
    return bool(
        os.environ.get("GMAIL_ADDRESS") and os.environ.get("GMAIL_APP_PASSWORD")
    )


def connect() -> imaplib.IMAP4_SSL:
    connection = imaplib.IMAP4_SSL(IMAP_HOST)
    connection.login(os.environ["GMAIL_ADDRESS"], os.environ["GMAIL_APP_PASSWORD"])
    return connection


def imap_date(day: date) -> str:
    return f"{day.day:02d}-{IMAP_MONTHS[day.month - 1]}-{day.year}"


def find_alert_ids(connection: imaplib.IMAP4_SSL, lookback_days: int) -> list[bytes]:
    connection.select("INBOX", readonly=True)
    since = imap_date(date.today() - timedelta(days=lookback_days))
    status, data = connection.search(None, "FROM", f'"{ALERT_SENDER}"', "SINCE", since)
    if status != "OK":
        raise RuntimeError(f"IMAP search failed: {status}")
    return data[0].split()


def fetch_message(connection: imaplib.IMAP4_SSL, message_id: bytes) -> Message:
    status, data = connection.fetch(message_id, "(BODY.PEEK[])")
    if status != "OK":
        raise RuntimeError(f"IMAP fetch failed: {status}")
    return email.message_from_bytes(data[0][1])


def plain_text(message: Message) -> str:
    for part in message.walk():
        if part.get_content_type() == "text/plain":
            payload = part.get_payload(decode=True)
            charset = part.get_content_charset() or "utf-8"
            return payload.decode(charset, errors="replace")
    return ""


def paragraphs_before_link(block: str) -> tuple[str, list[list[str]]] | None:
    """Return the job id and the paragraphs of text before the job link line."""
    paragraphs: list[list[str]] = [[]]
    for line in block.splitlines():
        match = JOB_ID_PATTERN.search(line)
        if match:
            return match.group(1), [p for p in paragraphs if p]
        stripped = line.strip()
        if stripped:
            paragraphs[-1].append(stripped)
        elif paragraphs[-1]:
            paragraphs.append([])
    return None


def parse_block(block: str) -> AlertJob | None:
    """Title, company and location are the last three lines of the last
    paragraph with at least three lines before the job link."""
    result = paragraphs_before_link(block)
    if result is None:
        return None
    linkedin_id, paragraphs = result
    for paragraph in reversed(paragraphs):
        if len(paragraph) >= 3:
            title, company, location = paragraph[-3:]
            return AlertJob(linkedin_id, title, company, location)
    return None


def parse_alert(text: str) -> list[AlertJob]:
    jobs_by_id: dict[str, AlertJob] = {}
    for block in BLOCK_SEPARATOR.split(text):
        job = parse_block(block)
        if job and job.linkedin_id not in jobs_by_id:
            jobs_by_id[job.linkedin_id] = job
    return list(jobs_by_id.values())


def fetch_alert_jobs(lookback_days: int = LOOKBACK_DAYS) -> list[AlertJob]:
    """All unique jobs from LinkedIn alert emails of the last days."""
    if not is_configured():
        print("LinkedIn alerts skipped, GMAIL_ADDRESS or GMAIL_APP_PASSWORD not set")
        return []
    connection = connect()
    try:
        jobs_by_id: dict[str, AlertJob] = {}
        for message_id in find_alert_ids(connection, lookback_days):
            message = fetch_message(connection, message_id)
            for job in parse_alert(plain_text(message)):
                jobs_by_id.setdefault(job.linkedin_id, job)
        return list(jobs_by_id.values())
    finally:
        connection.logout()


# Finding the original posting with Exa


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def title_words(title: str, ignored_text: str = "") -> set[str]:
    cleaned = GENDER_TAG.sub(" ", title.lower())
    ignored = set(words(ignored_text)) | TITLE_FILLER_WORDS
    return {word for word in words(cleaned) if word not in ignored}


def match_quality(
    alert_title: str, result_title: str, ignored_text: str
) -> tuple[float, float]:
    """Share of the alert title found in the result title, and the reverse."""
    alert_words = title_words(alert_title, ignored_text)
    result_words = title_words(result_title, ignored_text)
    if not alert_words or not result_words:
        return 0.0, 0.0
    shared = alert_words & result_words
    return len(shared) / len(alert_words), len(shared) / len(result_words)


def company_words(company: str) -> set[str]:
    return {
        word
        for word in words(company.lower().translate(UMLAUTS))
        if word not in GENERIC_COMPANY_WORDS
    }


def is_employer_url(url: str, company: str) -> bool:
    """True if a word of the company name appears in the host, or in the first
    path part for hosted applicant systems such as jobs.ashbyhq.com/vogel."""
    parsed = urlparse(url)
    path_parts = [part for part in parsed.path.split("/") if part]
    first_path_part = path_parts[0] if path_parts else ""
    site_text = f"{parsed.netloc}/{first_path_part}".lower()
    site_labels = set(re.split(r"[./\-_]", site_text))
    return any(
        word in site_labels or (len(word) >= 4 and word in site_text)
        for word in company_words(company)
    )


def find_original(job: AlertJob) -> dict:
    """Return a job dict for pipeline.process_job.

    The link is the employer's posting if Exa finds one with a matching title,
    otherwise the LinkedIn link. The text comes from the employer page, or from
    a job board page with a matching title, or only from the alert email.
    """
    results = exa_post(
        "search",
        {
            "query": f"{job.title} {job.company} {job.location} job posting",
            "numResults": SEARCH_RESULTS,
            "excludeDomains": JOB_BOARD_DOMAINS,
            "contents": {"text": {"maxCharacters": MAX_TEXT_CHARACTERS}},
        },
    )
    ignored_text = f"{job.company} {job.location}"
    best_employer, best_other = None, None
    for result in results:
        if not result.get("text"):
            continue
        coverage, reverse = match_quality(
            job.title, result.get("title") or "", ignored_text
        )
        if coverage < MIN_TITLE_COVERAGE:
            continue
        if is_employer_url(result["url"], job.company):
            if best_employer is None or reverse > best_employer[0]:
                best_employer = (reverse, result)
        elif best_other is None or reverse > best_other[0]:
            best_other = (reverse, result)

    if best_employer:
        result = best_employer[1]
        source, url, page_text = "employer", result["url"], result["text"]
    elif best_other:
        result = best_other[1]
        source, url, page_text = "board text", job.url, result["text"]
    else:
        result = {}
        source, url, page_text = "alert only", job.url, ""

    return {
        "title": job.title,
        "url": url,
        "posted_date": (result.get("publishedDate") or "")[:10],
        "text": f"{job.summary()}\n\n{page_text}".strip(),
        "source": source,
    }


def main() -> None:
    sample_size = 5
    jobs = fetch_alert_jobs()
    print(
        f"{len(jobs)} unique jobs in the last {LOOKBACK_DAYS} days, "
        f"looking up the first {sample_size}"
    )
    for job in jobs[:sample_size]:
        original = find_original(job)
        print(f"\n{job.title} | {job.company}")
        print(f"   {original['source']:<10} {original['url']}")


if __name__ == "__main__":
    main()
