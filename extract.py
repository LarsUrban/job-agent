import json
import os
import re

import requests

# litellm loads a .env file on import by default, searching upwards from its
# own install folder in .venv. That silently pulls in the keys of the project
# .env, even when a run was given a different one. Settings must only come
# from the environment, for example via "uv run --env-file", so switch it off.
os.environ.setdefault("LITELLM_MODE", "PRODUCTION")

from litellm import Router  # noqa: E402 (must come after LITELLM_MODE is set)

from search_config import load_search_config

EXTRACTION_BACKEND = "claude"
OLLAMA_MODEL = "qwen3.5:4b"
OLLAMA_URL = "http://localhost:11434/api/chat"
MAX_ANSWER_TOKENS = 2000

model_list = [
    {"model_name": "claude", "litellm_params": {"model": "anthropic/claude-haiku-5-5"}},
    {"model_name": "flash", "litellm_params": {"model": "gemini/gemini-3.8-flash"}},
    {
        "model_name": "flash-lite",
        "litellm_params": {"model": "gemini/gemini-3.5-flash-lite"},
    },
    {
        "model_name": "flash-lite-old",
        "litellm_params": {"model": "gemini/gemini-3.1-flash-lite"},
    },
]

router = Router(
    model_list=model_list,
    fallbacks=[{"flash": ["flash-lite", "flash-lite-old"]}],
    num_retries=2,
)

EXTRACTION_PROMPT = """You read a web page that may contain a job posting.
Return only a JSON object with these keys:
- "is_job_posting": true if the page is a single concrete job posting, otherwise false
- "title": the job title only, without company name, location or job board name
- "company": the hiring company (not the job board or recruiting agency, if the employer is named)
- "location": the work location as stated, e.g. "Munich" or "Remote (Germany)". If several offices are listed, give all of them, e.g. "Berlin, Munich, Vienna"
- "country": the country code of the work location, e.g. "DE", "AT", "CH", "US". If the offices are in several countries, give all codes separated by commas, e.g. "DE, AT, CH". Use "" if unknown
- "salary": the salary exactly as stated by the employer, or "" if not stated. Ignore salaries marked as estimated.
- "track": the name of the one track below that the job belongs to, judged by what the job is about. Use "none" if it belongs to none of them. If you are unsure whether it belongs to a track, choose the closest track rather than "none".
Never invent values. Use "" when something is not on the page.

Tracks:
{tracks}

Page title: {title}

Page text:
{text}"""


def parse_json(text):
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"No JSON object found in model answer: {text[:200]}")
    return json.loads(match.group(0))


NO_TRACK = "none"


def normalize_country(country):
    """Reduce a list of country codes to one code, preferring an accepted country.

    With DE, AT and CH as countries in the search settings, "DE, AT, CH"
    becomes "DE" and "US, AT" becomes "AT", so that a job open in several
    countries counts as accepted if any of its offices is in an accepted
    country. The preferred countries come before the other_countries.
    """
    config = load_search_config()
    codes = re.findall(r"\b[A-Z]{2}\b", (country or "").upper())
    for accepted in (config.countries, config.other_countries):
        accepted_codes = [code for code in codes if code in accepted]
        if accepted_codes:
            return accepted_codes[0]
    return codes[0] if codes else ""


def tracks_text():
    return "\n".join(
        f"- {track.name}: {track.description}" for track in load_search_config().tracks
    )


def normalize_track(track):
    """Return a known track name, NO_TRACK, or None if the answer is unusable."""
    names = load_search_config().track_names
    value = (track or "").strip().lower()
    if value == NO_TRACK:
        return NO_TRACK
    for name in names:
        if name.lower() == value:
            return name
    return None


def ask_model(prompt, model_group="claude"):
    response = router.completion(
        model=model_group,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=MAX_ANSWER_TOKENS,
    )
    choice = response.choices[0]
    if choice.finish_reason == "length":
        raise ValueError(
            f"Model answer was cut off at {MAX_ANSWER_TOKENS} tokens: "
            f"{(choice.message.content or '')[:200]}"
        )
    return choice.message.content


def ask_ollama(prompt):
    response = requests.post(
        OLLAMA_URL,
        json={
            "model": OLLAMA_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "format": "json",
            "think": False,
            "stream": False,
        },
        timeout=600,
    )
    response.raise_for_status()
    return response.json()["message"]["content"]


def extract_details(job):
    prompt = EXTRACTION_PROMPT.format(
        title=job["title"], text=job["text"], tracks=tracks_text()
    )
    if EXTRACTION_BACKEND == "ollama":
        answer = ask_ollama(prompt)
    else:
        answer = ask_model(prompt, EXTRACTION_BACKEND)
    details = parse_json(answer)
    details["country"] = normalize_country(details.get("country"))
    details["track"] = normalize_track(details.get("track"))
    return details
