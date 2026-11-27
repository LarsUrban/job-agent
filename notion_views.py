import os

from notion_store import notion_request

GOOD_MATCHES_VIEW = "Good matches"
ALL_JOBS_VIEW = "All jobs"
DEFAULT_VIEW = "Default view"
MIN_GOOD_SCORE = 6

# Formula that shows the score in green getting stronger from 6 upwards, below 6 gray
FIT_FORMULA = (
    'if(empty(prop("Score")), "", '
    'if(prop("Score") >= 8, style(format(prop("Score")), "b", "green", "green_background"), '
    'if(prop("Score") >= 7, style(format(prop("Score")), "b", "green"), '
    'if(prop("Score") >= 6, style(format(prop("Score")), "green"), '
    'style(format(prop("Score")), "gray")))))'
)

# Column name, visible, width in pixels, left to right
COLUMNS = [
    ("Fit", True, 70),
    ("Status", True, 130),
    ("Title", True, 320),
    ("Company", True, 180),
    ("Location", True, 160),
    ("Salary", True, 150),
    ("Posted", True, 120),
    ("Found", True, 120),
    ("Track", True, 110),
    ("Link", True, 160),
    ("Reason", True, 400),
    ("Notes", True, 250),
    ("Score", False, 80),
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
            {"property_id": name, "visible": visible, "width": width}
            for name, visible, width in COLUMNS
        ],
        "wrap_cells": False,
    }


def select_options(colors):
    return [{"name": name, "color": color} for name, color in colors.items()]


def set_properties():
    data_source_id = os.environ["NOTION_DATA_SOURCE_ID"]
    try:
        notion_request(
            "PATCH",
            f"/data_sources/{data_source_id}",
            {
                "properties": {
                    "Status": {"select": {"options": select_options(STATUS_COLORS)}},
                    "Track": {"select": {"options": select_options(TRACK_COLORS)}},
                    "Fit": {"formula": {"expression": FIT_FORMULA}},
                }
            },
        )
        print("Updated colors and Fit column")
    except RuntimeError as error:
        print(f"! could not update properties: {error}")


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
    set_properties()
    set_up_views()
