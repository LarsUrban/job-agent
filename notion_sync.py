import os
import sys
from concurrent.futures import ThreadPoolExecutor

from duplicates import find_same_position, init_pair_cache
from job_store import (
    CLOSED_STATUSES,
    add_job,
    init_db,
    is_known,
    mark_duplicate,
    same_company,
    set_job_status,
)
from job_boards import is_job_board_url
from notion_store import (
    MAX_TEXT_LENGTH,
    STATUS_FROM_NOTION,
    earlier_posting_note,
    fetch_all_pages,
    notion_request,
)

PARALLEL_MODEL_CALLS = 8
# Notion accepts at most this many parts in one rich text value.
MAX_RICH_TEXT_PARTS = 100


def notion_enabled():
    return bool(
        os.environ.get("NOTION_TOKEN") and os.environ.get("NOTION_DATA_SOURCE_ID")
    )


def text_of(property_value):
    if not property_value:
        return ""
    kind = property_value.get("type")
    if kind in ("title", "rich_text"):
        return "".join(
            part.get("plain_text", "") for part in property_value.get(kind) or []
        )
    if kind == "url":
        return property_value.get("url") or ""
    if kind == "select":
        return (property_value.get("select") or {}).get("name") or ""
    if kind == "date":
        return ((property_value.get("date") or {}).get("start") or "")[:10]
    return ""


def read_page(page):
    properties = page["properties"]
    score = (properties.get("Score") or {}).get("number")
    return {
        "page_id": page["id"],
        "created_time": page.get("created_time", ""),
        "url": text_of(properties.get("Link")),
        "title": text_of(properties.get("Title")),
        "company": text_of(properties.get("Company")),
        "fit_score": int(score) if score is not None else None,
        "status": STATUS_FROM_NOTION.get(text_of(properties.get("Status")), "new"),
        "location": text_of(properties.get("Location")) or None,
        "salary": text_of(properties.get("Salary")) or None,
        "posted_date": text_of(properties.get("Posted")) or None,
        "category": text_of(properties.get("Track")) or None,
        "fit_reason": text_of(properties.get("Reason")) or None,
        "notes": text_of(properties.get("Notes")),
        "notes_rich_text": (properties.get("Notes") or {}).get("rich_text") or [],
    }


def normalize_url(url):
    return (url or "").rstrip("/").lower()


def find_same_position_safely(row, candidates):
    if not candidates:
        return None
    try:
        return find_same_position(row, candidates)
    except Exception as error:
        print(f"! duplicate check failed, keeping row: {error}")
        return None


def find_title_matches(rows):
    # For every row, look for the same position among the earlier rows of the
    # same company. The model calls are independent, so they run in parallel.
    # Closed rows come last, so a match with an open row wins.
    candidate_lists = [
        sorted(
            (
                earlier_row
                for earlier_row in rows[:index]
                if row["title"]
                and earlier_row["title"]
                and same_company(row["company"], earlier_row["company"])
            ),
            key=lambda earlier_row: earlier_row["status"] in CLOSED_STATUSES,
        )
        for index, row in enumerate(rows)
    ]
    with ThreadPoolExecutor(max_workers=PARALLEL_MODEL_CALLS) as executor:
        return list(executor.map(find_same_position_safely, rows, candidate_lists))


def worked_on(row):
    return row["status"] != "new"


def keep_priority(row):
    # Rows you have worked on come first, then the oldest row. A row is only
    # ever compared with rows before it, so the later row is the one removed.
    return (not worked_on(row), row["created_time"])


def writable_part(part):
    # Notion returns more fields than it accepts. Keep text with its
    # formatting and turn mentions and equations into plain text.
    if part.get("type") == "text":
        return {"type": "text", "text": part["text"], "annotations": part.get("annotations", {})}
    return {"type": "text", "text": {"content": part.get("plain_text", "")}}


def plain_parts(text):
    return [
        {"type": "text", "text": {"content": text[start : start + MAX_TEXT_LENGTH]}}
        for start in range(0, len(text), MAX_TEXT_LENGTH)
    ]


def append_notes(row, heading, added_notes, added_rich_text, dry_run):
    # Appends a heading and text to the notes of row, keeping the formatting
    # of what is already there.
    if row["notes"]:
        heading = "\n\n" + heading
    parts = (
        [writable_part(part) for part in row["notes_rich_text"]]
        + plain_parts(heading)
        + [writable_part(part) for part in added_rich_text]
    )
    row["notes"] = row["notes"] + heading + added_notes
    if len(parts) > MAX_RICH_TEXT_PARTS:
        parts = plain_parts(row["notes"])[:MAX_RICH_TEXT_PARTS]
    row["notes_rich_text"] = parts
    if not dry_run:
        notion_request(
            "PATCH",
            f"/pages/{row['page_id']}",
            {"properties": {"Notes": {"rich_text": parts}}},
        )


def merge_notes(original, duplicate, dry_run):
    # Appends the notes of the duplicate to the notes of the kept row, so
    # nothing you wrote is lost when the duplicate goes to the trash.
    if not duplicate["notes"]:
        return
    heading = f"Notes from removed duplicate {duplicate['title']}\n"
    append_notes(original, heading, duplicate["notes"], duplicate["notes_rich_text"], dry_run)
    print(f"   notes:  moved to {original['title']}")


def note_closed_posting(row, closed_row, dry_run):
    # Points a new row to the earlier posting you closed. Runs on every sync,
    # so the note is only added once.
    link = closed_row["url"] or closed_row["title"]
    if link in row["notes"]:
        return
    append_notes(row, earlier_posting_note(link), "", [], dry_run)


def prefer_employer_link(original, duplicate, dry_run):
    # Keep the employer's own link when the kept row only has a job board link
    if not duplicate["url"] or is_job_board_url(duplicate["url"]):
        return
    if original["url"] and not is_job_board_url(original["url"]):
        return
    print(f"   link:   {original['url'] or '(none)'} -> {duplicate['url']}")
    original["url"] = duplicate["url"]
    if not dry_run:
        notion_request(
            "PATCH",
            f"/pages/{original['page_id']}",
            {"properties": {"Link": {"url": duplicate["url"]}}},
        )


def remove_duplicates(rows, dry_run=False):
    rows = sorted(rows, key=keep_priority)
    title_matches = find_title_matches(rows)
    kept = []
    kept_row_of_removed = {}
    removed = 0
    for row, title_match in zip(rows, title_matches):
        original = next(
            (
                kept_row
                for kept_row in kept
                if row["url"]
                and normalize_url(row["url"]) == normalize_url(kept_row["url"])
            ),
            title_match,
        )
        if original is None:
            kept.append(row)
            continue
        # A title match can point to a row that was removed itself, then the
        # row that was kept in its place is the original.
        original = kept_row_of_removed.get(original["page_id"], original)
        same_link = bool(row["url"]) and normalize_url(row["url"]) == normalize_url(original["url"])
        if original["status"] in CLOSED_STATUSES and not same_link and not worked_on(row):
            # The position may have opened again, so the new row stays.
            print(
                f"Earlier posting was closed, kept: {row['title']} | {row['company']}\n"
                f"   of:     {original['title']} | {original['company']}"
            )
            note_closed_posting(row, original, dry_run)
            kept.append(row)
            continue
        if worked_on(row):
            # Rows are sorted with worked on rows first, so both rows were
            # worked on. Never remove a row whose status you changed.
            print(
                f"Possible duplicate, both kept: {row['title']} | {row['company']}\n"
                f"   of:     {original['title']} | {original['company']}"
            )
            kept.append(row)
            continue
        kept_row_of_removed[row["page_id"]] = original
        print(
            f"Duplicate: {row['title']} | {row['company']}\n"
            f"   of:     {original['title']} | {original['company']}"
        )
        merge_notes(original, row, dry_run)
        original_url = original["url"]
        prefer_employer_link(original, row, dry_run)
        if not dry_run:
            notion_request("PATCH", f"/pages/{row['page_id']}", {"in_trash": True})
            # The kept page may have taken over the link of the removed one,
            # then its old link is the one that is now redundant in jobs.db.
            redundant_url = original_url if original["url"] != original_url else row["url"]
            if redundant_url and redundant_url != original["url"]:
                mark_duplicate(redundant_url, original["url"])
        removed += 1
    return kept, removed


def import_unknown_rows(rows):
    imported = 0
    for row in rows:
        if not row["url"] or is_known(row["url"], row["title"], row["company"]):
            continue
        add_job(
            row["url"],
            row["title"],
            row["company"],
            row["posted_date"],
            row["status"],
            row["location"],
            row["salary"],
            row["category"],
            row["fit_score"],
            row["fit_reason"],
        )
        print(f"Imported from Notion: {row['title']} | {row['company']}")
        imported += 1
    return imported


def sync_from_notion(dry_run=False):
    """Returns the number of rows moved to the Notion trash, "skipped" when
    Notion is not set up, or "failed" when the cleanup did not finish."""
    if not notion_enabled():
        return "skipped"
    init_pair_cache()
    removed = None
    try:
        rows = [read_page(page) for page in fetch_all_pages()]
        rows, removed = remove_duplicates(rows, dry_run)
        if dry_run:
            print(f"Dry run: {removed} duplicate(s) found, nothing changed")
            return removed
        imported = import_unknown_rows(rows)
        changed = 0
        for row in rows:
            if row["url"]:
                changed += set_job_status(row["url"], row["status"])
    except Exception as error:
        print(f"! notion sync failed: {error}")
        # Rows already in the trash stay there, so report them if known
        return "failed" if removed is None else removed
    print(
        f"Notion sync: {removed} duplicate(s) removed, {imported} row(s) imported, "
        f"{changed} status change(s)"
    )
    return removed


if __name__ == "__main__":
    init_db()
    sync_from_notion(dry_run="--dry-run" in sys.argv)
