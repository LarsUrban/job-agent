import os
from datetime import date, timedelta

import requests

MAX_AGE_DAYS = 60


def search_jobs(query, num_results=10):
    start_date = (date.today() - timedelta(days=MAX_AGE_DAYS)).isoformat()
    response = requests.post(
        "https://api.exa.ai/search",
        headers={
            "x-api-key": os.environ["EXA_API_KEY"],
            "Content-Type": "application/json",
        },
        json={
            "query": query,
            "numResults": num_results,
            "startPublishedDate": start_date,
            "contents": {"text": {"maxCharacters": 3000}},
        },
        timeout=30,
    )
    response.raise_for_status()

    jobs = []
    for result in response.json().get("results", []):
        jobs.append(
            {
                "title": result.get("title") or "",
                "url": result["url"],
                "posted_date": (result.get("publishedDate") or "")[:10],
                "text": result.get("text") or "",
            }
        )
    return jobs
