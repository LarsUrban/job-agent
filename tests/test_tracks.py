import sqlite3
from datetime import date

import careers
import job_store
import pipeline
from extract import NO_TRACK, normalize_country, normalize_track, tracks_text


def stored_row(url):
    with sqlite3.connect(job_store.DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        return dict(connection.execute("SELECT * FROM jobs WHERE url = ?", (url,)).fetchone())


def test_normalize_track():
    assert normalize_track("Data") == "data"
    assert normalize_track(" product ") == "product"
    assert normalize_track("None") == NO_TRACK
    assert normalize_track("marketing") is None
    assert normalize_track(None) is None


def test_tracks_text_lists_descriptions():
    text = tracks_text()
    assert "- data: Data science" in text
    assert "- product: Product management" in text


def test_normalize_country_prefers_main_countries():
    assert normalize_country("US, AT") == "AT"
    assert normalize_country("US") == "US"


def fake_job(url):
    return {"url": url, "title": "Some job", "posted_date": "", "text": "text"}


def run_process_job(monkeypatch, details, fit_score):
    added_pages = []
    monkeypatch.setattr(pipeline, "extract_details", lambda job: dict(details))
    monkeypatch.setattr(
        pipeline, "score_job", lambda job, details: {"fit_score": fit_score, "reason": "r"}
    )
    monkeypatch.setattr(pipeline, "SECONDS_BETWEEN_MODEL_CALLS", 0)
    monkeypatch.setattr(pipeline, "notion_enabled", lambda: True)
    monkeypatch.setattr(pipeline, "add_job_page", added_pages.append)
    monkeypatch.setattr(pipeline, "find_repeat", lambda *args: (False, None))
    return added_pages


DETAILS = {
    "is_job_posting": True,
    "title": "Some job",
    "company": "Firm",
    "country": "DE",
    "track": "product",
}


def test_model_track_replaces_source_track(monkeypatch):
    added = run_process_job(monkeypatch, DETAILS, 7)
    result = pipeline.process_job(fake_job("https://example.com/a"), "data")
    assert result["category"] == "product"
    assert stored_row("https://example.com/a")["category"] == "product"
    assert len(added) == 1


def test_no_track_is_not_scored(monkeypatch):
    added = run_process_job(monkeypatch, {**DETAILS, "track": NO_TRACK}, 9)
    assert pipeline.process_job(fake_job("https://example.com/b"), "data") is None
    row = stored_row("https://example.com/b")
    assert row["status"] == "no_track"
    assert row["fit_score"] is None
    assert added == []


def test_below_board_stays_off_notion(monkeypatch):
    added = run_process_job(monkeypatch, DETAILS, 3)
    assert pipeline.process_job(fake_job("https://example.com/c"), "data") is None
    row = stored_row("https://example.com/c")
    assert row["status"] == "below_board"
    assert row["fit_score"] == 3
    assert added == []


def test_unknown_track_keeps_source_track(monkeypatch):
    run_process_job(monkeypatch, {**DETAILS, "track": None}, 7)
    result = pipeline.process_job(fake_job("https://example.com/d"), "data")
    assert result["category"] == "data"


def test_other_country_needs_higher_score(monkeypatch, tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        'countries = ["DE"]\nother_countries = ["GB"]\n'
        "[scores]\nboard = 4\nother_countries = 8\n"
        '[[tracks]]\nname = "data"\nroles = "data scientists"\n'
    )
    monkeypatch.setenv("SEARCH_CONFIG_PATH", str(config_path))
    pipeline.load_search_config.cache_clear()
    added = run_process_job(monkeypatch, {**DETAILS, "country": "GB", "track": "data"}, 7)
    assert pipeline.process_job(fake_job("https://example.com/e"), "data") is None
    assert stored_row("https://example.com/e")["status"] == "below_board"
    assert added == []
    added = run_process_job(monkeypatch, {**DETAILS, "country": "GB", "track": "data"}, 8)
    assert pipeline.process_job(fake_job("https://example.com/f"), "data") is not None
    assert len(added) == 1


def test_country_outside_all_lists(monkeypatch):
    run_process_job(monkeypatch, {**DETAILS, "country": "US"}, 9)
    assert pipeline.process_job(fake_job("https://example.com/g"), "data") is None
    assert stored_row("https://example.com/g")["status"] == "wrong_country"


def test_boards_of_tracks_not_due_are_skipped(monkeypatch, tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        'countries = ["DE"]\n'
        '[[tracks]]\nname = "daily"\nroles = "a"\n'
        '[[tracks]]\nname = "weekly"\nroles = "b"\nevery_days = 7\n'
    )
    monkeypatch.setenv("SEARCH_CONFIG_PATH", str(config_path))
    careers.load_search_config.cache_clear()
    boards = [
        {"company": "A", "ats": "lever", "category": "daily"},
        {"company": "B", "ats": "lever", "category": "weekly"},
    ]
    due_day = date.fromordinal(7 * 300000)
    other_day = date.fromordinal(7 * 300000 + 1)
    assert [board["company"] for board in careers.boards_for_today(boards, due_day)] == ["A", "B"]
    assert [board["company"] for board in careers.boards_for_today(boards, other_day)] == ["A"]


def test_deadline(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(pipeline.time, "monotonic", lambda: clock[0])
    deadline = pipeline.Deadline(1)
    assert not deadline.passed()
    clock[0] += 61
    assert deadline.passed()
    assert deadline.passed()


def test_max_minutes(monkeypatch):
    monkeypatch.setenv("MAX_RUN_MINUTES", "5")
    assert pipeline.max_minutes() == 5
    monkeypatch.setenv("MAX_RUN_MINUTES", "soon")
    assert pipeline.max_minutes() == pipeline.DEFAULT_MAX_MINUTES
