import pytest

from extract import extract_details
from search import search_jobs

pytestmark = pytest.mark.live


def test_extract_details_from_search_results():
    jobs = search_jobs(
        "Job posting: we are hiring a Computational Chemist in Munich, apply now",
        num_results=3,
    )
    assert jobs
    for job in jobs:
        details = extract_details(job)
        print(job["url"])
        print("   ", details)
        assert "is_job_posting" in details
