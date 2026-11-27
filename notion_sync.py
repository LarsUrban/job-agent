import os

from job_store import (
    add_job,
    init_db,
    is_known,
    normalize_company,
    normalize_title,
    set_job_status,
)
from notion_store import STATUS_FROM_NOTION, fetch_all_pages, notion_request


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
    }


def duplicate_keys(row):
    keys = []
    if row["url"]:
        keys.append(("url", row["url"].rstrip("/").lower()))
    if row["company"] and row["title"]:
        keys.append(
            ("job", normalize_company(row["company"]), normalize_title(row["title"]))
        )
    return keys


def keep_priority(row):
    # Rows you have worked on win, then rows with notes, then the oldest row
    worked_on = row["status"] != "new"
    has_notes = bool(row["notes"])
    return (not worked_on, not has_notes, row["created_time"])


def remove_duplicates(rows):
    seen = set()
    kept = []
    removed = 0
    for row in sorted(rows, key=keep_priority):
        keys = duplicate_keys(row)
        if any(key in seen for key in keys):
            notion_request("PATCH", f"/pages/{row['page_id']}", {"in_trash": True})
            print(f"Moved duplicate to Notion trash: {row['title']} | {row['company']}")
            removed += 1
            continue
        seen.update(keys)
        kept.append(row)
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


def sync_from_notion():
    if not notion_enabled():
        return
    try:
        rows = [read_page(page) for page in fetch_all_pages()]
        rows, removed = remove_duplicates(rows)
        imported = import_unknown_rows(rows)
        changed = 0
        for row in rows:
            if row["url"]:
                changed += set_job_status(row["url"], row["status"])
    except Exception as error:
        print(f"! notion sync failed: {error}")
        return
    print(
        f"Notion sync: {removed} duplicate(s) removed, {imported} row(s) imported, "
        f"{changed} status change(s)"
    )


if __name__ == "__main__":
    init_db()
    sync_from_notion()
