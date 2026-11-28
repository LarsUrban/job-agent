import tempfile
from pathlib import Path

import duplicates
import job_store
from duplicates import (
    could_be_same_position,
    find_stored_same_position,
    init_pair_cache,
)
from job_store import add_job, init_db

ROCHE = "F. Hoffmann-La Roche AG"
STORED_URL = "https://jobborse.ch/machine-learning_basel-c118457/2026-10-f-hoffmann-la-roche-ag_i4244407502"
NEW_JOB = {
    "title": "Senior Quantum Chemistry ML Scientist",
    "company": ROCHE,
    "location": "Basel",
    "salary": None,
}


def test_could_be_same_position():
    stored = {"location": "Basel, Basel-Stadt", "salary": "99 - 154 CHF"}
    assert could_be_same_position(NEW_JOB, stored)
    assert could_be_same_position({**NEW_JOB, "salary": "99,000 - 154,000 CHF"}, stored)
    assert could_be_same_position({**NEW_JOB, "location": None}, stored)
    assert not could_be_same_position({**NEW_JOB, "location": "Zürich"}, stored)
    assert not could_be_same_position({**NEW_JOB, "salary": "120 - 180 CHF"}, stored)


def run_with_fake_model(answer, check):
    # Temporary database with one stored Roche job and one at another
    # company. The fake model records each prompt and returns answer.
    prompts = []
    original_path = job_store.DB_PATH
    original_ask = duplicates.ask_model
    with tempfile.TemporaryDirectory() as folder:
        job_store.DB_PATH = str(Path(folder) / "jobs.db")
        duplicates.ask_model = lambda prompt, group: prompts.append(prompt) or answer
        try:
            init_db()
            init_pair_cache()
            add_job(STORED_URL, "Machine Learning Scientist - Quantum Chemistry", ROCHE,
                    location="Basel, Basel-Stadt", salary="99 - 154 CHF")
            add_job("https://example.com/novartis", "Quantum Chemistry Scientist", "Novartis AG",
                    location="Basel")
            check(prompts)
        finally:
            job_store.DB_PATH = original_path
            duplicates.ask_model = original_ask


def test_find_stored_same_position_match():
    def check(prompts):
        assert find_stored_same_position(NEW_JOB)["url"] == STORED_URL
        assert len(prompts) == 1
        assert "Novartis" not in prompts[0]
        assert "Quantum Chemistry Scientist" not in prompts[0]
        # The second call uses the cached answer
        assert find_stored_same_position(NEW_JOB)["url"] == STORED_URL
        assert len(prompts) == 1

    run_with_fake_model('{"matches": [1]}', check)


def test_find_stored_same_position_no_match():
    def check(prompts):
        assert find_stored_same_position(NEW_JOB) is None
        assert find_stored_same_position({**NEW_JOB, "location": "Zürich"}) is None
        assert find_stored_same_position({**NEW_JOB, "company": "Bayer AG"}) is None
        assert len(prompts) == 1

    run_with_fake_model('{"matches": []}', check)


def test_find_repeat_in_pipeline():
    import pipeline

    def check(prompts):
        # Open stored job, the model match makes it a duplicate of it
        assert pipeline.find_repeat("https://example.com/a", NEW_JOB["title"], ROCHE, "Basel", None) == (True, STORED_URL)
        # Closed stored job, the new posting stays and points to it
        job_store.set_job_status(STORED_URL, "closed")
        duplicates.init_pair_cache()
        assert pipeline.find_repeat("https://example.com/a", NEW_JOB["title"], ROCHE, "Basel", None) == (False, STORED_URL)
        # Same salary rule without the model also only points to the closed job
        assert pipeline.find_repeat(
            "https://example.com/b", NEW_JOB["title"], ROCHE, "Basel", "99,000 - 154,000 CHF"
        ) == (False, STORED_URL)
        # Same link stays a duplicate
        assert pipeline.find_repeat(STORED_URL, NEW_JOB["title"], ROCHE, "Basel", None) == (True, STORED_URL)

    run_with_fake_model('{"matches": [1]}', check)


def test_process_job_stores_related_url():
    import sqlite3

    import pipeline

    def check(prompts):
        details = {
            "is_job_posting": True,
            "country": next(iter(pipeline.load_search_config().countries)),
            "title": NEW_JOB["title"],
            "company": ROCHE,
            "location": "Basel",
            "salary": None,
        }
        originals = (pipeline.extract_details, pipeline.score_job, pipeline.notion_enabled,
                     pipeline.SECONDS_BETWEEN_MODEL_CALLS)
        pipeline.extract_details = lambda job: details
        pipeline.score_job = lambda job, found_details: {"fit_score": 7, "reason": "fits"}
        pipeline.notion_enabled = lambda: False
        pipeline.SECONDS_BETWEEN_MODEL_CALLS = 0
        try:
            job = {"title": NEW_JOB["title"], "url": "https://example.com/a", "posted_date": ""}
            assert pipeline.process_job(job, "science") is None
            job_store.set_job_status(STORED_URL, "closed")
            duplicates.init_pair_cache()
            job = {"title": NEW_JOB["title"], "url": "https://example.com/b", "posted_date": ""}
            new_job = pipeline.process_job(job, "science")
            assert new_job["notes"].endswith(STORED_URL)
        finally:
            (pipeline.extract_details, pipeline.score_job, pipeline.notion_enabled,
             pipeline.SECONDS_BETWEEN_MODEL_CALLS) = originals
        with sqlite3.connect(job_store.DB_PATH) as connection:
            rows = {
                url: (status, related_url)
                for url, status, related_url in connection.execute(
                    "SELECT url, status, related_url FROM jobs"
                )
            }
        assert rows["https://example.com/a"] == ("duplicate", STORED_URL)
        assert rows["https://example.com/b"] == ("new", STORED_URL)
        assert rows[STORED_URL] == ("closed", None)

    run_with_fake_model('{"matches": [1]}', check)


def run_linkedin_alerts(alert_jobs, found_urls):
    """Runs process_linkedin_alerts with fake alerts, Exa and extraction.
    found_urls maps a LinkedIn id to the employer link Exa finds.
    Returns the new jobs and the ids that were looked up with Exa."""
    import pipeline

    looked_up = []

    def fake_find_original(alert_job):
        looked_up.append(alert_job.linkedin_id)
        return {"title": alert_job.title, "url": found_urls[alert_job.linkedin_id],
                "posted_date": "", "text": alert_job.summary(), "source": "employer"}

    def fake_details(job):
        return {
            "is_job_posting": True,
            "country": next(iter(pipeline.load_search_config().countries)),
            "title": job["title"],
            "company": ROCHE,
            "location": "Basel",
            "salary": None,
        }

    names = ["fetch_alert_jobs", "find_original", "extract_details", "score_job",
             "notion_enabled", "SECONDS_BETWEEN_MODEL_CALLS"]
    originals = {name: getattr(pipeline, name) for name in names}
    pipeline.fetch_alert_jobs = lambda: alert_jobs
    pipeline.find_original = fake_find_original
    pipeline.extract_details = fake_details
    pipeline.score_job = lambda job, details: {"fit_score": 7, "reason": "fits"}
    pipeline.notion_enabled = lambda: False
    pipeline.SECONDS_BETWEEN_MODEL_CALLS = 0
    try:
        return pipeline.process_linkedin_alerts(), looked_up
    finally:
        for name, value in originals.items():
            setattr(pipeline, name, value)


def stored_rows():
    import sqlite3

    with sqlite3.connect(job_store.DB_PATH) as connection:
        return {
            url: (status, related_url)
            for url, status, related_url in connection.execute(
                "SELECT url, status, related_url FROM jobs"
            )
        }


def test_closed_job_with_open_linkedin_row_does_not_block_reposting():
    from linkedin_alerts import AlertJob

    title = "Machine Learning Scientist - Quantum Chemistry"
    first_alert = AlertJob("1", title, ROCHE, "Basel")
    reposting_alert = AlertJob("2", title, ROCHE, "Basel")
    reposting_url = "https://careers.roche.com/job/2"

    def check(prompts):
        # The stored job came from an alert, then you closed it in Notion
        add_job(first_alert.url, title, ROCHE, status="linkedin_seen",
                location="Basel", related_url=STORED_URL)
        job_store.set_job_status(STORED_URL, "closed")

        new_jobs, looked_up = run_linkedin_alerts([reposting_alert], {"2": reposting_url})
        assert looked_up == ["2"]
        assert [job["url"] for job in new_jobs] == [reposting_url]
        assert new_jobs[0]["notes"].endswith(STORED_URL)
        rows = stored_rows()
        assert rows[reposting_url] == ("new", STORED_URL)
        assert rows[reposting_alert.url] == ("linkedin_seen", reposting_url)
        assert rows[first_alert.url] == ("linkedin_seen", STORED_URL)

    run_with_fake_model('{"matches": [1]}', check)


def test_repeated_alert_is_skipped_by_link():
    from linkedin_alerts import AlertJob

    alert = AlertJob("3", "Quantum Chemistry Scientist", ROCHE, "Basel")

    def check(prompts):
        _first_jobs, first_lookups = run_linkedin_alerts([alert], {"3": "https://careers.roche.com/job/3"})
        second_jobs, second_lookups = run_linkedin_alerts([alert], {"3": "https://careers.roche.com/job/3"})
        assert first_lookups == ["3"]
        assert second_lookups == []
        assert second_jobs == []
        assert stored_rows()[alert.url] == ("linkedin_seen", "https://careers.roche.com/job/3")

    run_with_fake_model('{"matches": []}', check)


def test_run_stats_are_counted():
    import pipeline
    from linkedin_alerts import AlertJob

    title = "Machine Learning Scientist - Quantum Chemistry"

    def check(prompts):
        pipeline.run_stats = pipeline.RunStats()
        job_store.set_job_status(STORED_URL, "closed")
        reposting = AlertJob("4", title, ROCHE, "Basel")
        run_linkedin_alerts([reposting], {"4": "https://careers.roche.com/job/4"})
        # Same alert again plus one that repeats the now open reposting
        repeat = AlertJob("5", title, ROCHE, "Basel")
        run_linkedin_alerts([reposting, repeat], {"5": "https://careers.roche.com/job/5"})
        stats = pipeline.run_stats
        assert stats.linkedin_alerts == 3
        assert stats.linkedin_alerts_processed == 1
        assert stats.reopened_after_closed == 1
        assert stats.duplicates == 0

    run_with_fake_model('{"matches": [1]}', check)


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print(f"ok  {name}")
