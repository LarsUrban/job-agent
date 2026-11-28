import os
from datetime import date, timedelta

import requests

MAX_AGE_DAYS = 60
MAX_TEXT_CHARACTERS = 3000
EXA_URL = "https://api.exa.ai"


def exa_post(endpoint, body):
    response = requests.post(
        f"{EXA_URL}/{endpoint}",
        headers={
            "x-api-key": os.environ["EXA_API_KEY"],
            "Content-Type": "application/json",
        },
        json=body,
        timeout=30,
    )
    response.raise_for_status()
    return response.json().get("results", [])


def to_job(result, text):
    return {
        "title": result.get("title") or "",
        "url": result["url"],
        "posted_date": (result.get("publishedDate") or "")[:10],
        "text": text or "",
    }


def search_jobs(query, num_results=10):
    """Search the whole web and return jobs including their page text."""
    start_date = (date.today() - timedelta(days=MAX_AGE_DAYS)).isoformat()
    results = exa_post(
        "search",
        {
            "query": query,
            "numResults": num_results,
            "startPublishedDate": start_date,
            "contents": {"text": {"maxCharacters": MAX_TEXT_CHARACTERS}},
        },
    )
    return [to_job(result, result.get("text")) for result in results]


def search_new_jobs(query, include_domains, is_known_url, num_results=10):
    """Search only the given domains and fetch the page text for new URLs only.

    The search itself returns no page text, which keeps it cheap. The text is
    then fetched in one extra request, but only for URLs that is_known_url
    does not know yet.
    """
    results = exa_post(
        "search",
        {
            "query": query,
            "numResults": num_results,
            "includeDomains": include_domains,
        },
    )
    new_results = [result for result in results if not is_known_url(result["url"])]
    if not new_results:
        return []

    contents = exa_post(
        "contents",
        {
            "urls": [result["url"] for result in new_results],
            "text": {"maxCharacters": MAX_TEXT_CHARACTERS},
        },
    )
    text_by_url = {content["url"]: content.get("text") for content in contents}
    return [
        to_job(result, text_by_url.get(result["url"]))
        for result in new_results
        if text_by_url.get(result["url"])
    ]
