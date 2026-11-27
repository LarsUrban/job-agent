import sqlite3
import sys

from job_store import DB_PATH

ALLOWED_STATUSES = ["new", "applied", "watch", "closed", "not_interested"]

if len(sys.argv) != 3 or sys.argv[2] not in ALLOWED_STATUSES:
    print("Usage: uv run set_status.py <search text> <status>")
    print(f"Allowed statuses: {', '.join(ALLOWED_STATUSES)}")
    sys.exit(1)

search_text, new_status = sys.argv[1], sys.argv[2]
pattern = f"%{search_text}%"

with sqlite3.connect(DB_PATH) as connection:
    matches = connection.execute(
        "SELECT url, title, company FROM jobs WHERE title LIKE ? OR company LIKE ? OR url LIKE ?",
        (pattern, pattern, pattern),
    ).fetchall()

    if not matches:
        print("No matching job found.")
        sys.exit(1)

    for number, (url, title, company) in enumerate(matches, start=1):
        print(f"{number}. {title} | {company}")
    answer = input(
        f"Set status '{new_status}' for which numbers? (e.g. 1,3 or 'all'): "
    ).strip()

    if answer == "all":
        selected = matches
    else:
        selected = [
            matches[int(part) - 1] for part in answer.split(",") if part.strip()
        ]

    for url, title, company in selected:
        connection.execute(
            "UPDATE jobs SET status = ? WHERE url = ?", (new_status, url)
        )
        print(f"   {title} | {company} -> {new_status}")
