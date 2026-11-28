from functools import cache
from pathlib import Path

from extract import ask_model, parse_json

PROFILE_PATH = Path("candidate_profile.md")


class MissingProfileError(Exception):
    pass


@cache
def load_profile():
    """Read the candidate profile once, on first use, so that importing this
    module works without the file, for example in tests."""
    if not PROFILE_PATH.exists():
        raise MissingProfileError(
            f"No candidate profile at {PROFILE_PATH.resolve()}. Copy "
            "candidate_profile.example.md to candidate_profile.md and describe "
            "yourself there, or run ./setup.sh."
        )
    return PROFILE_PATH.read_text()

SCORING_PROMPT = """You are an experienced career advisor. Rate how well the job posting below fits the candidate.
Follow the candidate's stated preferences strictly, for example regarding seniority, type of employer and salary.

Return only a JSON object with these keys:
- "fit_score": an integer from 1 (no fit) to 10 (excellent fit)
- "reason": one or two sentences explaining the score
- "strengths": a list of up to three short points where the candidate matches well
- "gaps": a list of up to three short points where the candidate does not match

Be honest and critical. Do not inflate the score.
Write about the candidate in the third person, for example "the candidate" or "their profile". Never address the candidate as "you" or "your".

Candidate profile:
{profile}

Job title: {title}
Company: {company}
Location: {location}
Salary: {salary}

Job posting text:
{text}"""


def score_job(job, details):
    prompt = SCORING_PROMPT.format(
        profile=load_profile(),
        title=details.get("title") or job["title"],
        company=details.get("company") or "unknown",
        location=details.get("location") or "unknown",
        salary=details.get("salary") or "not stated",
        text=job["text"],
    )
    return parse_json(ask_model(prompt, "claude"))
