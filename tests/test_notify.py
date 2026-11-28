import sqlite3

import pytest

import job_store
from notify import send_email
from pipeline import build_email_html

COLUMNS = [
    "title",
    "company",
    "location",
    "salary",
    "posted_date",
    "url",
    "category",
    "fit_score",
    "fit_reason",
]
EXAMPLE_JOBS = [
    {
        "title": "Data Scientist <Forecasting>",
        "company": "Example AG",
        "location": "Berlin",
        "salary": None,
        "posted_date": "2026-11-27",
        "url": "https://example.com/jobs/1?a=1&b=2",
        "category": "data",
        "fit_score": 8,
        "fit_reason": "Strong match",
    },
    {
        "title": "Product Manager",
        "company": "Example GmbH",
        "location": None,
        "salary": "70,000 - 90,000 EUR",
        "posted_date": None,
        "url": "https://example.com/jobs/2",
        "category": "product",
        "fit_score": 6,
        "fit_reason": "",
    },
]


def test_build_email_html():
    text = build_email_html(EXAMPLE_JOBS)
    assert "<h2>New: Data</h2>" in text
    assert "<h2>New: Product</h2>" in text
    # Titles and links are escaped
    assert "Data Scientist &lt;Forecasting&gt;" in text
    assert 'href="https://example.com/jobs/1?a=1&amp;b=2"' in text
    assert "location unknown" in text
    assert "salary not stated" in text
    # Higher score first within a track
    assert text.index("Data Scientist") < text.index("Product Manager")


def test_build_email_html_without_jobs():
    assert "No new matching jobs in this run." in build_email_html([])


@pytest.mark.live
def test_send_email_with_stored_jobs():
    with sqlite3.connect(job_store.DB_PATH) as connection:
        rows = connection.execute(
            f"SELECT {', '.join(COLUMNS)} FROM jobs WHERE status = 'new' AND fit_score >= 7"
        ).fetchall()
    jobs = [dict(zip(COLUMNS, row)) for row in rows]
    send_email(f"job-agent test: {len(jobs)} jobs", build_email_html(jobs))
    print(f"Test email with {len(jobs)} jobs sent.")


def test_reminders_skip_removed_from_notion(monkeypatch):
    import pipeline
    from job_store import add_job

    monkeypatch.setattr(pipeline, "notion_enabled", lambda: False)
    score = pipeline.load_search_config().min_score_to_remind
    for status in ("new", "watch", "removed_from_notion", "duplicate"):
        add_job(f"https://example.com/{status}", status, "Example AG", status=status, fit_score=score)
    reminded = {job["url"] for job in pipeline.fetch_open_top_jobs(set())}
    assert reminded == {"https://example.com/new", "https://example.com/watch"}
