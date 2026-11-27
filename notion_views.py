import os

from notion_store import notion_request

GOOD_MATCHES_VIEW = "Good matches"
ALL_JOBS_VIEW = "All jobs"
DEFAULT_VIEW = "Default view"
MIN_GOOD_SCORE = 6

# Column order and width in pixels, left to right
COLUMNS = [
    ("Score", 80),
    ("Status", 130),
    ("Title", 320),
    ("Company", 180),
    ("Location", 160),
    ("Salary", 150),
    ("Posted", 120),
    ("Found", 120),
    ("Track", 110),
    ("Link", 160),
    ("Reason", 400),
    ("Notes", 250),
]

STATUS_COLORS = {
    "New": "blue",
    "Applied": "green",
    "Watch": "yellow",
    "Not interested": "gray",
    "Closed": "red",
}

TRACK_COLORS = {
    "science": "purple",
    "consulting": "orange",
}

SORT_BY_SCORE = [{"property": "Score", "direction": "descending"}]

GOOD_MATCHES_FILTER = {
    "and": [
        {"property": "Score", "number": {"greater_than_or_equal_to": MIN_GOOD_SCORE}},
        {
            "property": "Status",
            "select": {"does_not_equal": ["Not interested", "Closed"]},
        },
    ]
}


def table_configuration():
    return {
        "type": "table",
        "properties": [
            {"property_id": name, "visible": True, "width": width}
            for name, width in COLUMNS
        ],
        "wrap_cells": False,
    }


def get_database_id(data_source_id):
    data_source = notion_request("GET", f"/data_sources/{data_source_id}")
    return data_source["parent"]["database_id"]


def get_views_by_name(database_id):
    listing = notion_request("GET", f"/views?database_id={database_id}")
    views = {}
    for reference in listing.get("results", []):
        view = notion_request("GET", f"/views/{reference['id']}")
        views[view["name"]] = view["id"]
    return views


def select_options(colors):
    return [{"name": name, "color": color} for name, color in colors.items()]


def set_colors():
    data_source_id = os.environ["NOTION_DATA_SOURCE_ID"]
    try:
        notion_request(
            "PATCH",
            f"/data_sources/{data_source_id}",
            {
                "properties": {
                    "Status": {"select": {"options": select_options(STATUS_COLORS)}},
                    "Track": {"select": {"options": select_options(TRACK_COLORS)}},
                }
            },
        )
        print("Updated colors for Status and Track")
    except RuntimeError as error:
        print(f"! could not set colors: {error}")


def set_up_views():
    data_source_id = os.environ["NOTION_DATA_SOURCE_ID"]
    database_id = get_database_id(data_source_id)
    views = get_views_by_name(database_id)

    good_matches_settings = {
        "name": GOOD_MATCHES_VIEW,
        "filter": GOOD_MATCHES_FILTER,
        "sorts": SORT_BY_SCORE,
        "configuration": table_configuration(),
    }
    if GOOD_MATCHES_VIEW in views:
        notion_request(
            "PATCH", f"/views/{views[GOOD_MATCHES_VIEW]}", good_matches_settings
        )
        print(f"Updated view '{GOOD_MATCHES_VIEW}'")
    else:
        notion_request(
            "POST",
            "/views",
            {
                "database_id": database_id,
                "data_source_id": data_source_id,
                "type": "table",
                "position": {"type": "start"},
                **good_matches_settings,
            },
        )
        print(f"Created view '{GOOD_MATCHES_VIEW}'")

    all_jobs_settings = {
        "name": ALL_JOBS_VIEW,
        "sorts": SORT_BY_SCORE,
        "configuration": table_configuration(),
    }
    existing_all_jobs = views.get(ALL_JOBS_VIEW) or views.get(DEFAULT_VIEW)
    if existing_all_jobs:
        notion_request("PATCH", f"/views/{existing_all_jobs}", all_jobs_settings)
        print(f"Updated view '{ALL_JOBS_VIEW}'")
    else:
        notion_request(
            "POST",
            "/views",
            {
                "database_id": database_id,
                "data_source_id": data_source_id,
                "type": "table",
                **all_jobs_settings,
            },
        )
        print(f"Created view '{ALL_JOBS_VIEW}'")


if __name__ == "__main__":
    set_colors()
    set_up_views()
