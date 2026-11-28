import notion_sync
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
    by_id = {row["page_id"]: row for row in rows}
    original_matches = notion_sync.find_title_matches
    original_request = notion_sync.notion_request

    def fake_matches(sorted_rows):
        # Like the real check, a row only matches rows sorted before it
        matches = []
        for index, row in enumerate(sorted_rows):
            match = by_id.get(match_pairs.get(row["page_id"]))
            matches.append(match if match in sorted_rows[:index] else None)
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


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print(f"ok  {name}")
