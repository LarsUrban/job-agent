import os

import requests

from search_config import load_search_config

NOTION_VERSION = "2026-03-11"
API_URL = "https://api.notion.com/v1"
PARENT_PAGE_TITLE = "Job Search"

STATUS_OPTIONS = ["New", "Applied", "Watch", "Not interested", "Closed"]

STATUS_TO_NOTION = {
    "new": "New",
    "applied": "Applied",
    "watch": "Watch",
    "not_interested": "Not interested",
    "closed": "Closed",
}
STATUS_FROM_NOTION = {value: key for key, value in STATUS_TO_NOTION.items()}

MAX_TEXT_LENGTH = 2000


def track_options():
    """Select options for the Track property, one per track in the search settings."""
    return [
        {"name": track.name, "color": track.color}
        for track in load_search_config().tracks
    ]


def notion_request(method, path, body=None):
    response = requests.request(
        method,
        f"{API_URL}{path}",
        headers={
            "Authorization": f"Bearer {os.environ['NOTION_TOKEN']}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        },
        json=body,
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(f"Notion API error {response.status_code}: {response.text}")
    return response.json()


def find_parent_page():
    result = notion_request(
        "POST",
        "/search",
        {"query": PARENT_PAGE_TITLE, "filter": {"property": "object", "value": "page"}},
    )
    for page in result.get("results", []):
        title_parts = page.get("properties", {}).get("title", {}).get("title", [])
        title = "".join(part.get("plain_text", "") for part in title_parts)
        if title == PARENT_PAGE_TITLE:
            return page["id"]
    raise RuntimeError(
        f"Page '{PARENT_PAGE_TITLE}' not found. Is it shared with the connection?"
    )


def create_database():
    parent_page_id = find_parent_page()
    database = notion_request(
        "POST",
        "/databases",
        {
            "parent": {"type": "page_id", "page_id": parent_page_id},
            "title": [{"text": {"content": "Jobs"}}],
            "initial_data_source": {
                "properties": {
                    "Title": {"title": {}},
                    "Company": {"rich_text": {}},
                    "Score": {"number": {"format": "number"}},
                    "Status": {
                        "select": {
                            "options": [{"name": name} for name in STATUS_OPTIONS]
                        }
                    },
                    "Track": {"select": {"options": track_options()}},
                    "Location": {"rich_text": {}},
                    "Salary": {"rich_text": {}},
                    "Posted": {"date": {}},
                    "Found": {"date": {}},
                    "Link": {"url": {}},
                    "Reason": {"rich_text": {}},
                    "Notes": {"rich_text": {}},
                }
            },
        },
    )
    details = notion_request("GET", f"/databases/{database['id']}")
    return details["data_sources"][0]["id"], database.get("url", "")


def text_value(text):
    return {"rich_text": [{"text": {"content": (text or "")[:MAX_TEXT_LENGTH]}}]}


def date_value(iso_date):
    return {"date": {"start": iso_date} if iso_date else None}


def earlier_posting_note(url):
    return f"Earlier posting of this position was closed: {url}"


def add_job_page(job):
    properties = {
        "Title": {
            "title": [{"text": {"content": (job["title"] or "")[:MAX_TEXT_LENGTH]}}]
        },
        "Company": text_value(job.get("company")),
        "Score": {"number": job.get("fit_score")},
        "Status": {
            "select": {"name": STATUS_TO_NOTION.get(job.get("status") or "new", "New")}
        },
        "Location": text_value(job.get("location")),
        "Salary": text_value(job.get("salary")),
        "Posted": date_value(job.get("posted_date")),
        "Found": date_value(job.get("first_seen")),
        "Link": {"url": job["url"]},
        "Reason": text_value(job.get("fit_reason")),
    }
    if job.get("notes"):
        properties["Notes"] = text_value(job["notes"])
    if job.get("category"):
        properties["Track"] = {"select": {"name": job["category"]}}
    notion_request(
        "POST",
        "/pages",
        {
            "parent": {
                "type": "data_source_id",
                "data_source_id": os.environ["NOTION_DATA_SOURCE_ID"],
            },
            "properties": properties,
        },
    )


def plain_text(property_value):
    parts = property_value.get("rich_text") or property_value.get("title") or []
    return "".join(part.get("plain_text", "") for part in parts)


def fetch_all_pages():
    pages = []
    body = {"page_size": 100}
    while True:
        result = notion_request(
            "POST", f"/data_sources/{os.environ['NOTION_DATA_SOURCE_ID']}/query", body
        )
        pages.extend(result.get("results", []))
        if not result.get("has_more"):
            return pages
        body["start_cursor"] = result["next_cursor"]


def fetch_statuses():
    statuses = {}
    for page in fetch_all_pages():
        properties = page["properties"]
        url = properties["Link"].get("url")
        status_option = properties["Status"].get("select") or {}
        if url:
            statuses[url] = STATUS_FROM_NOTION.get(status_option.get("name"), "new")
    return statuses


if __name__ == "__main__":
    if os.environ.get("NOTION_DATA_SOURCE_ID"):
        print(
            "NOTION_DATA_SOURCE_ID is already set, the database exists. Nothing to do."
        )
    else:
        data_source_id, database_url = create_database()
        print("Database created.")
        print(f"NOTION_DATA_SOURCE_ID={data_source_id}")
        print(f"NOTION_DATABASE_URL={database_url}")
