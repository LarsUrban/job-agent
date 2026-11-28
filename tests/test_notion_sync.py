import sqlite3

import job_store
import notion_sync
from job_store import add_job
from notion_sync import remove_duplicates


def make_row(page_id, status="new", created="2026-11-25", notes="", url=None):
    rich_text = [
        {
            "type": "text",
            "text": {"content": notes, "link": None},
            "annotations": {"bold": True},
            "plain_text": notes,
            "href": None,
        }
    ] if notes else []
    return {
        "page_id": page_id,
        "created_time": created,
        "url": url or f"https://jobborse.ch/{page_id}",
        "title": f"Quantum Chemistry Scientist {page_id}",
        "company": "F. Hoffmann-La Roche AG",
        "status": status,
        "notes": notes,
        "notes_rich_text": rich_text,
    }


def run(rows, match_pairs):
    # match_pairs maps a page id to the page id the model would match it with.
    # Returns the kept page ids and the Notion requests that were sent.
    requests = []
    original_matches = notion_sync.find_title_matches
    original_request = notion_sync.notion_request

    def fake_matches(sorted_rows):
        # Like the real check, a row only matches rows sorted before it
        matches = []
        for index, row in enumerate(sorted_rows):
            wanted = match_pairs.get(row["page_id"]) or []
            wanted = [wanted] if isinstance(wanted, str) else wanted
            earlier = sorted(
                sorted_rows[:index],
                key=lambda earlier_row: earlier_row["status"] in notion_sync.CLOSED_STATUSES,
            )
            matches.append(next((r for r in earlier if r["page_id"] in wanted), None))
        return matches

    notion_sync.find_title_matches = fake_matches
    notion_sync.notion_request = lambda method, path, body=None: requests.append((path, body))
    try:
        kept, removed = remove_duplicates(rows)
    finally:
        notion_sync.find_title_matches = original_matches
        notion_sync.notion_request = original_request
    assert removed == len(rows) - len(kept)
    return sorted(row["page_id"] for row in kept), requests


def trashed(requests):
    return [path.split("/")[-1] for path, body in requests if body == {"in_trash": True}]


def test_two_new_rows_newer_is_removed():
    older = make_row("old", created="2026-11-25")
    newer = make_row("new", created="2026-11-28")
    kept, requests = run([newer, older], {"new": "old", "old": "new"})
    assert kept == ["old"]
    assert trashed(requests) == ["new"]


def test_newer_row_with_notes_is_still_removed():
    older = make_row("old", created="2026-11-25")
    newer = make_row("new", created="2026-11-28", notes="Call recruiter")
    kept, requests = run([newer, older], {"new": "old"})
    assert kept == ["old"]
    assert trashed(requests) == ["new"]


def test_new_row_is_removed_when_other_was_worked_on():
    older_new = make_row("old", created="2026-11-25")
    newer_watch = make_row("watch", status="watch", created="2026-11-28")
    kept, requests = run([older_new, newer_watch], {"old": "watch"})
    assert kept == ["watch"]
    assert trashed(requests) == ["old"]


def test_two_worked_on_rows_are_both_kept():
    watch = make_row("watch", status="watch", created="2026-11-25")
    applied = make_row("applied", status="applied", created="2026-11-28", notes="Sent CV")
    kept, requests = run([applied, watch], {"applied": "watch", "watch": "applied"})
    assert kept == ["applied", "watch"]
    assert requests == []


def test_same_link_worked_on_rows_are_both_kept():
    link = "https://careers.roche.com/job/1"
    watch = make_row("watch", status="watch", created="2026-11-25", url=link)
    closed = make_row("closed", status="closed", created="2026-11-28", url=link)
    kept, requests = run([closed, watch], {})
    assert kept == ["closed", "watch"]
    assert requests == []


def test_notes_are_moved_to_kept_row():
    older = make_row("old", created="2026-11-25", notes="Ask about remote")
    newer = make_row("new", created="2026-11-28", notes="Call recruiter")
    _kept, requests = run([newer, older], {"new": "old"})
    notes_updates = [body for path, body in requests if body and "properties" in body]
    assert len(notes_updates) == 1
    parts = notes_updates[0]["properties"]["Notes"]["rich_text"]
    text = "".join(part["text"]["content"] for part in parts)
    assert text.startswith("Ask about remote\n\nNotes from removed duplicate")
    assert text.endswith("Call recruiter")
    # Formatting is kept and fields Notion does not accept are dropped
    assert parts[0]["annotations"] == {"bold": True}
    assert all(set(part) <= {"type", "text", "annotations"} for part in parts)
    # Notes are written before the duplicate goes to the trash
    assert requests[-1] == ("/pages/new", {"in_trash": True})


def test_no_notes_update_without_notes():
    older = make_row("old", created="2026-11-25", notes="Ask about remote")
    newer = make_row("new", created="2026-11-28")
    _kept, requests = run([newer, older], {"new": "old"})
    assert not [body for path, body in requests if body and "properties" in body]


def test_chain_of_duplicates_keeps_oldest():
    first = make_row("first", created="2026-11-20")
    second = make_row("second", created="2026-11-25", notes="Second note")
    third = make_row("third", created="2026-11-28", notes="Third note")
    kept, requests = run([third, second, first], {"second": "first", "third": "second"})
    assert kept == ["first"]
    assert sorted(trashed(requests)) == ["second", "third"]
    last_notes = [body for path, body in requests if path == "/pages/first" and "properties" in body][-1]
    text = "".join(part["text"]["content"] for part in last_notes["properties"]["Notes"]["rich_text"])
    assert "Second note" in text and "Third note" in text


def note_updates(requests, page_id):
    return [
        "".join(part["text"]["content"] for part in body["properties"]["Notes"]["rich_text"])
        for path, body in requests
        if path == f"/pages/{page_id}" and body and "properties" in body
    ]


def test_closed_row_does_not_remove_new_row():
    closed = make_row("closed", status="closed", created="2026-11-25")
    newer = make_row("new", created="2026-11-28", notes="Looks good")
    kept, requests = run([newer, closed], {"new": "closed"})
    assert kept == ["closed", "new"]
    assert trashed(requests) == []
    notes = note_updates(requests, "new")
    assert len(notes) == 1
    assert notes[0].startswith("Looks good\n\nEarlier posting of this position was closed")
    assert notes[0].endswith(closed["url"])


def test_closed_note_is_added_only_once():
    closed = make_row("closed", status="closed", created="2026-11-25")
    note = f"Earlier posting of this position was closed: {closed['url']}"
    newer = make_row("new", created="2026-11-28", notes=note)
    kept, requests = run([newer, closed], {"new": "closed"})
    assert kept == ["closed", "new"]
    assert requests == []


def test_open_match_wins_over_closed():
    closed = make_row("closed", status="closed", created="2026-11-20")
    older = make_row("old", created="2026-11-25")
    newer = make_row("new", created="2026-11-28")
    # The old row repeats the closed one, the new row repeats both
    kept, requests = run([newer, older, closed], {"old": "closed", "new": ["old", "closed"]})
    assert kept == ["closed", "old"]
    assert trashed(requests) == ["new"]
    assert len(note_updates(requests, "old")) == 1


def test_same_link_as_closed_row_is_removed():
    link = "https://careers.roche.com/job/1"
    closed = make_row("closed", status="closed", created="2026-11-25", url=link)
    newer = make_row("new", created="2026-11-28", url=link)
    kept, requests = run([newer, closed], {})
    assert kept == ["closed"]
    assert trashed(requests) == ["new"]



def db_rows():
    with sqlite3.connect(job_store.DB_PATH) as connection:
        return {
            url: (status, related_url)
            for url, status, related_url in connection.execute(
                "SELECT url, status, related_url FROM jobs"
            )
        }


def test_removed_row_is_marked_duplicate_in_db():
    older = make_row("old", created="2026-11-25")
    newer = make_row("new", created="2026-11-28")
    for row in (older, newer):
        add_job(row["url"], row["title"], row["company"], status="new")
    run([newer, older], {"new": "old"})
    rows = db_rows()
    assert rows[older["url"]] == ("new", None)
    assert rows[newer["url"]] == ("duplicate", older["url"])


def test_link_swap_marks_old_link_as_duplicate():
    # The kept row has a job board link, the removed one the employer link.
    # The kept page takes over the employer link, so the board link is redundant.
    older = make_row("old", created="2026-11-25", url="https://www.stepstone.de/job/1")
    newer = make_row("new", created="2026-11-28", url="https://careers.example.com/job/1")
    for row in (older, newer):
        add_job(row["url"], row["title"], row["company"], status="new")
    run([newer, older], {"new": "old"})
    rows = db_rows()
    assert rows["https://careers.example.com/job/1"] == ("new", None)
    assert rows["https://www.stepstone.de/job/1"] == ("duplicate", "https://careers.example.com/job/1")


def test_kept_rows_are_not_marked():
    watch = make_row("watch", status="watch", created="2026-11-25")
    applied = make_row("applied", status="applied", created="2026-11-28")
    for row in (watch, applied):
        add_job(row["url"], row["title"], row["company"], status=row["status"])
    run([applied, watch], {"applied": "watch"})
    rows = db_rows()
    assert rows[watch["url"]] == ("watch", None)
    assert rows[applied["url"]] == ("applied", None)
