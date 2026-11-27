import json
import re

import requests
from litellm import Router

EXTRACTION_BACKEND = "claude"
OLLAMA_MODEL = "qwen3.5:4b"
OLLAMA_URL = "http://localhost:11434/api/chat"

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
- "location": the work location as stated, e.g. "Munich" or "Remote (Germany)"
- "country": the country code of the work location, e.g. "DE", "AT", "CH", "US", or "" if unknown
- "salary": the salary exactly as stated by the employer, or "" if not stated. Ignore salaries marked as estimated.
Never invent values. Use "" when something is not on the page.

Page title: {title}

Page text:
{text}"""


def parse_json(text):
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"No JSON object found in model answer: {text[:200]}")
    return json.loads(match.group(0))


def ask_model(prompt, model_group="claude"):
    response = router.completion(
        model=model_group,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=1000,
    )
    return response.choices[0].message.content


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
    prompt = EXTRACTION_PROMPT.format(title=job["title"], text=job["text"])
    if EXTRACTION_BACKEND == "ollama":
        answer = ask_ollama(prompt)
    else:
        answer = ask_model(prompt, EXTRACTION_BACKEND)
    return parse_json(answer)
