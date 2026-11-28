import pytest

from search import search_jobs

pytestmark = pytest.mark.live


def test_search_jobs_returns_jobs_with_text():
    jobs = search_jobs(
        "Job posting: we are hiring a Computational Chemist in Munich, apply now"
    )
    assert jobs
    for job in jobs:
        print(f"{job['posted_date']} | {job['title'][:70]}")
        print(f"           {job['url']}")
        print(f"           text length: {len(job['text'])} characters")
        assert job["url"].startswith("http")
        assert job["text"]
