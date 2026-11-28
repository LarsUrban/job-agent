import sqlite3
import tempfile
from pathlib import Path

import job_store
from job_store import (
    add_job,
    find_closed_posting,
    find_known_job,
    init_db,
    main_city,
    parse_salary_range,
    same_city,
    same_salary_range,
    specialist_words,
)

ROCHE_URL = "https://jobborse.ch/machine-learning_basel-c118457/2026-10-f-hoffmann-la-roche-ag_i4244407502"
ROCHE_REPOST_URL = "https://jobborse.ch/ml-scientist_basel-c118457/2026-10-f-hoffmann-la-roche-ag_i4253238540"
ROCHE = "F. Hoffmann-La Roche AG"


def test_parse_salary_range():
    cases = {
        "99 - 154 CHF": (99000, 154000, "CHF"),
        "99,000 - 154,000 CHF": (99000, 154000, "CHF"),
        "99.000 bis 154.000 CHF": (99000, 154000, "CHF"),
        "CHF65,870.00 - CHF122,330.00": (65870, 122330, "CHF"),
        "66.900,00 bis 73.200,00 EUR brutto pro Jahr": (66900, 73200, "EUR"),
        "29 662 – 33 448 €": (29662, 33448, "EUR"),
        "~90'000 CHF": (90000, 90000, "CHF"),
        "$95k–194k / year": (95000, 194000, "USD"),
        "$105K – $235K /yr": (105000, 235000, "USD"),
        "USD 105.000 - 235.000 / Jahr": (105000, 235000, "USD"),
        "ab 75.000€ brutto/Jahr": (75000, 75000, "EUR"),
        "€77,600–93,900 / year": (77600, 93900, "EUR"),
        "EUR 6,811-6,811 / year": (6811, 6811, "EUR"),
        "CHF 120,000 - 150,000 plus 15% bonus": (120000, 150000, "CHF"),
    }
    for text, expected in cases.items():
        assert parse_salary_range(text) == expected, (text, parse_salary_range(text))


def test_parse_salary_range_without_amount():
    for text in ["Competitive", "E 13 TV-L", "Pay grade 13 TV-L (100%)", "m 5500 - 7000", "", None]:
        assert parse_salary_range(text) is None, text


def test_same_salary_range():
    assert same_salary_range("99 - 154 CHF", "99,000 - 154,000 CHF")
    assert same_salary_range("99 - 154 CHF", "99.000 bis 154.000 CHF")
    assert not same_salary_range("99 - 154 CHF", "99 - 154 EUR")
    assert not same_salary_range("99 - 154 CHF", "99 - 160 CHF")
    assert not same_salary_range("Competitive", "Competitive")
    assert not same_salary_range(None, None)


def test_main_city():
    cases = {
        "Basel, Basel-Stadt": "basel",
        "Basel, Switzerland": "basel",
        "München": "munich",
        "Munich, Bavaria, Germany": "munich",
        "Zürich": "zurich",
        "Gießen": "giessen",
        "Taufkirchen / Ottobrunn, München Area, Germany": "taufkirchen",
        "Hamburg, Bremen, or Filton": "hamburg",
        "Berlin, Germany · Amsterdam, Netherlands": "berlin",
        "Dübendorf": "dubendorf",
    }
    for text, expected in cases.items():
        assert main_city(text) == expected, (text, main_city(text))


def test_same_city():
    assert same_city("Basel, Basel-Stadt", "Basel")
    assert same_city("München, Bayern", "Munich, Germany")
    assert not same_city("Basel", "Zürich")
    assert not same_city("Remote", "Remote")
    assert not same_city("", "")
    assert not same_city(None, "Basel")


def test_specialist_words():
    assert specialist_words("Senior Quantum Chemistry ML Scientist (m/w/d)") == {"quantum", "chemistry"}
    assert specialist_words("Machine Learning Scientist - Quantum Chemistry") == {"quantum", "chemistry"}
    assert specialist_words("Senior ML Engineer") == set()


def with_roche_database(check):
    with tempfile.TemporaryDirectory() as folder:
        original_path = job_store.DB_PATH
        job_store.DB_PATH = str(Path(folder) / "jobs.db")
        try:
            init_db()
            add_job(
                ROCHE_URL,
                "Machine Learning Scientist - Quantum Chemistry",
                ROCHE,
                location="Basel, Basel-Stadt",
                salary="99 - 154 CHF",
            )
            check()
        finally:
            job_store.DB_PATH = original_path


def test_find_known_job_reposting():
    def check():
        found = find_known_job(
            ROCHE_REPOST_URL,
            "Senior Quantum Chemistry ML Scientist",
            ROCHE,
            "Basel",
            "99,000 - 154,000 CHF",
        )
        assert found == ROCHE_URL

    with_roche_database(check)


def test_find_known_job_other_positions():
    def check():
        repost = (ROCHE_REPOST_URL, "Senior Quantum Chemistry ML Scientist", ROCHE)
        # Different salary, city, company or no shared specialist word
        assert find_known_job(*repost, "Basel", "99,000 - 160,000 CHF") is None
        assert find_known_job(*repost, "Zürich", "99,000 - 154,000 CHF") is None
        assert find_known_job(*repost, "Basel", None) is None
        assert find_known_job(ROCHE_REPOST_URL, "Senior Quantum Chemistry ML Scientist", "Novartis AG", "Basel", "99 - 154 CHF") is None
        assert find_known_job(ROCHE_REPOST_URL, "Senior ML Scientist, Protein Design", ROCHE, "Basel", "99 - 154 CHF") is None

    with_roche_database(check)


def test_find_known_job_same_link_and_title():
    def check():
        assert find_known_job(ROCHE_URL) == ROCHE_URL
        assert find_known_job("https://example.com/other", "Machine Learning Scientist – Quantum Chemistry", "Roche AG") is None
        assert find_known_job("https://example.com/other", "Machine Learning Scientist – Quantum Chemistry", ROCHE) == ROCHE_URL

    with_roche_database(check)


def test_closed_job_does_not_hide_new_posting():
    def check():
        job_store.set_job_status(ROCHE_URL, "closed")
        repost = (ROCHE_REPOST_URL, "Senior Quantum Chemistry ML Scientist", ROCHE, "Basel", "99,000 - 154,000 CHF")
        assert find_known_job(*repost) is None
        assert find_closed_posting(*repost[1:]) == ROCHE_URL
        # Same title also only points to the closed job
        same_title = ("https://example.com/other", "Machine Learning Scientist - Quantum Chemistry", ROCHE)
        assert find_known_job(*same_title) is None
        assert find_closed_posting(*same_title[1:]) == ROCHE_URL
        # The same link stays known
        assert find_known_job(ROCHE_URL) == ROCHE_URL

    with_roche_database(check)


def test_open_job_wins_over_closed():
    def check():
        job_store.set_job_status(ROCHE_URL, "closed")
        add_job("https://example.com/open", "Machine Learning Scientist - Quantum Chemistry", ROCHE)
        found = find_known_job("https://example.com/new", "Machine Learning Scientist - Quantum Chemistry", ROCHE)
        assert found == "https://example.com/open"

    with_roche_database(check)


def test_add_job_stores_related_url():
    def check():
        add_job(ROCHE_REPOST_URL, "Senior Quantum Chemistry ML Scientist", ROCHE,
                status="duplicate", related_url=ROCHE_URL)
        with sqlite3.connect(job_store.DB_PATH) as connection:
            rows = dict(connection.execute("SELECT url, related_url FROM jobs").fetchall())
        assert rows == {ROCHE_URL: None, ROCHE_REPOST_URL: ROCHE_URL}

    with_roche_database(check)


def test_init_db_migrates_old_database():
    # A database from before related_url and the other extra columns
    with tempfile.TemporaryDirectory() as folder:
        original_path = job_store.DB_PATH
        job_store.DB_PATH = str(Path(folder) / "jobs.db")
        try:
            with sqlite3.connect(job_store.DB_PATH) as connection:
                connection.execute(
                    "CREATE TABLE jobs (url TEXT PRIMARY KEY, title TEXT, company TEXT, "
                    "posted_date TEXT, first_seen TEXT, status TEXT)"
                )
                connection.execute(
                    "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?)",
                    (ROCHE_URL, "Machine Learning Scientist - Quantum Chemistry", ROCHE,
                     None, "2026-11-25", "outside_dach"),
                )
            init_db()
            init_db()  # A second run changes nothing
            with sqlite3.connect(job_store.DB_PATH) as connection:
                connection.row_factory = sqlite3.Row
                columns = [row["name"] for row in connection.execute("PRAGMA table_info(jobs)")]
                old_row = dict(connection.execute("SELECT * FROM jobs").fetchone())
            assert "related_url" in columns
            assert columns.count("related_url") == 1
            assert old_row["related_url"] is None
            assert old_row["title"] == "Machine Learning Scientist - Quantum Chemistry"
            assert old_row["status"] == "wrong_country"
            # New rows can be added after the migration
            add_job(ROCHE_REPOST_URL, "Senior Quantum Chemistry ML Scientist", ROCHE,
                    status="duplicate", related_url=ROCHE_URL)
            assert find_known_job(ROCHE_REPOST_URL) == ROCHE_REPOST_URL
        finally:
            job_store.DB_PATH = original_path


def test_linkedin_seen_row_counts_only_by_link():
    def check():
        linkedin_url = "https://www.linkedin.com/jobs/view/1/"
        add_job(linkedin_url, "Machine Learning Scientist - Quantum Chemistry", ROCHE,
                status="linkedin_seen", location="Basel", related_url=ROCHE_URL)
        job_store.set_job_status(ROCHE_URL, "closed")
        same_title = ("https://example.com/new", "Machine Learning Scientist - Quantum Chemistry", ROCHE)
        assert find_known_job(*same_title) is None
        assert find_closed_posting(*same_title[1:]) == ROCHE_URL
        assert find_known_job(linkedin_url) == linkedin_url

    with_roche_database(check)


def test_same_title_with_longer_company_name():
    def check():
        add_job("https://academicgates.com/most", "Postdoc Computational Chemist MOST",
                "Helmholtz Zentrum Berlin", location="Jena")
        found = find_known_job(
            "https://euraxess.ec.europa.eu/jobs/1",
            "Postdoc Computational Chemist (MOST)",
            "Helmholtz-Zentrum Berlin für Materialien und Energie",
        )
        assert found == "https://academicgates.com/most"
        # A different employer that only shares one word stays apart
        assert find_known_job("https://example.com/x", "Postdoc Computational Chemist MOST", "Helmholtz Munich") is None

    with_roche_database(check)
