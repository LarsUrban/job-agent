"""Read LinkedIn job alert emails from Gmail via IMAP.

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

IMAP_HOST = "imap.gmail.com"
ALERT_SENDER = "jobalerts-noreply@linkedin.com"
LOOKBACK_DAYS = int(os.environ.get("LINKEDIN_LOOKBACK_DAYS", "3"))
JOB_ID_PATTERN = re.compile(r"linkedin\.com/comm/jobs/view/(\d+)")
BLOCK_SEPARATOR = re.compile(r"^-{10,}\s*$", re.MULTILINE)
IMAP_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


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


def is_configured() -> bool:
    return bool(os.environ.get("GMAIL_ADDRESS") and os.environ.get("GMAIL_APP_PASSWORD"))


def connect() -> imaplib.IMAP4_SSL:
    connection = imaplib.IMAP4_SSL(IMAP_HOST)
    connection.login(os.environ["GMAIL_ADDRESS"], os.environ["GMAIL_APP_PASSWORD"])
    return connection


def imap_date(day: date) -> str:
    return f"{day.day:02d}-{IMAP_MONTHS[day.month - 1]}-{day.year}"


def find_alert_ids(connection: imaplib.IMAP4_SSL, lookback_days: int) -> list[bytes]:
    connection.select("INBOX", readonly=True)
    since = imap_date(date.today() - timedelta(days=lookback_days))
    status, data = connection.search(
        None, "FROM", f'"{ALERT_SENDER}"', "SINCE", since
    )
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


def main() -> None:
    jobs = fetch_alert_jobs()
    print(f"{len(jobs)} unique jobs in the last {LOOKBACK_DAYS} days")
    for job in jobs:
        print(f"{job.title} | {job.company} | {job.location} | {job.url}")


if __name__ == "__main__":
    main()
