from job_store import add_job, init_db
from rescore import select_rows


def stored(rows):
    return sorted(row[0] for row in rows)


def test_default_selection():
    init_db()
    add_job("https://example.com/no-score", "A", "X", status="new")
    add_job("https://example.com/no-reason", "B", "X", status="new", fit_score=7)
    add_job("https://example.com/empty-reason", "C", "X", status="new", fit_score=7, fit_reason="")
    add_job("https://example.com/zero", "D", "X", status="new", fit_score=0)
    add_job("https://example.com/done", "E", "X", status="new", fit_score=7, fit_reason="Fits")
    add_job("https://example.com/applied", "F", "X", status="applied", fit_score=7)
    assert stored(select_rows(None)) == [
        "https://example.com/empty-reason",
        "https://example.com/no-reason",
        "https://example.com/no-score",
        "https://example.com/zero",
    ]


def test_selection_by_url():
    init_db()
    add_job("https://example.com/done", "E", "X", status="new", fit_score=7, fit_reason="Fits")
    add_job("https://example.com/applied", "F", "X", status="applied", fit_score=7, fit_reason="Fits")
    add_job("https://example.com/other", "G", "X", status="new")
    urls = ["https://example.com/done", "https://example.com/applied"]
    assert stored(select_rows(None, urls)) == sorted(urls)
