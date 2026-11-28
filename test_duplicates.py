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
        # Open stored job, the model match makes it a duplicate
        assert pipeline.find_repeat("https://example.com/a", NEW_JOB["title"], ROCHE, "Basel", None) == (True, None)
        # Closed stored job, the new posting stays and points to it
        job_store.set_job_status(STORED_URL, "closed")
        duplicates.init_pair_cache()
        assert pipeline.find_repeat("https://example.com/a", NEW_JOB["title"], ROCHE, "Basel", None) == (False, STORED_URL)
        # Same salary rule without the model also only points to the closed job
        assert pipeline.find_repeat(
            "https://example.com/b", NEW_JOB["title"], ROCHE, "Basel", "99,000 - 154,000 CHF"
        ) == (False, STORED_URL)
        # Same link stays a duplicate
        assert pipeline.find_repeat(STORED_URL, NEW_JOB["title"], ROCHE, "Basel", None) == (True, None)

    run_with_fake_model('{"matches": [1]}', check)


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print(f"ok  {name}")
