import pytest

from extract import extract_details
from score import score_job
from search import search_jobs

pytestmark = pytest.mark.live


def test_score_jobs_from_search_results():
    jobs = search_jobs(
        "Job posting: Scientific Software Engineer HPC C++ numerical simulation in Germany",
        num_results=3,
    )
    assert jobs
    for job in jobs:
        details = extract_details(job)
        rating = score_job(job, details)
        print(
            f"{rating['fit_score']}/10 | {details.get('title')} | {details.get('company')}"
        )
        print(f"   {job['url']}")
        print(f"   Reason: {rating['reason']}")
        print(f"   Strengths: {rating['strengths']}")
        print(f"   Gaps: {rating['gaps']}")
        assert 0 <= int(rating["fit_score"]) <= 10
