import os
import tempfile
from pathlib import Path

from pipeline import RunStats, summary_markdown, write_summary

NEW_JOBS = [
    {"title": "Senior Quantum Chemistry ML Scientist", "company": "F. Hoffmann-La Roche AG",
     "url": "https://careers.roche.com/job/1", "location": "Basel", "fit_score": 8},
    {"title": "Strategy Consultant", "company": "Siemens Advanta",
     "url": "https://jobs.siemens.com/2", "location": "München", "fit_score": 5},
]
STATS = RunStats(
    duplicates=3,
    reopened_after_closed=1,
    linkedin_alerts=73,
    linkedin_alerts_processed=6,
    notion_removed=2,
)


def test_summary_has_only_numbers():
    text = summary_markdown(STATS, NEW_JOBS, 7)
    for job in NEW_JOBS:
        for value in (job["title"], job["company"], job["url"], job["location"]):
            assert value not in text
    assert "http" not in text
    assert "| New jobs | 2 |" in text
    assert "| New jobs with score 7 or higher | 1 |" in text
    assert "| Duplicates | 3 |" in text
    assert "| New postings of a closed position | 1 |" in text
    assert "| LinkedIn alerts in emails | 73 |" in text
    assert "| LinkedIn alerts processed (not seen before) | 6 |" in text
    assert "| Removed from Notion as duplicates | 2 |" in text


def test_summary_shows_skipped_notion():
    text = summary_markdown(RunStats(), [], 7)
    assert "| Removed from Notion as duplicates | skipped |" in text
    assert "| New jobs | 0 |" in text


def test_write_summary_appends_to_step_summary():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "summary.md"
        path.write_text("earlier step\n")
        os.environ["GITHUB_STEP_SUMMARY"] = str(path)
        try:
            write_summary(STATS, NEW_JOBS, 7)
        finally:
            del os.environ["GITHUB_STEP_SUMMARY"]
        text = path.read_text()
        assert text.startswith("earlier step\n## job-agent run")
        assert "| New jobs | 2 |" in text


def test_write_summary_without_step_summary():
    os.environ.pop("GITHUB_STEP_SUMMARY", None)
    write_summary(STATS, NEW_JOBS, 7)


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print(f"ok  {name}")
