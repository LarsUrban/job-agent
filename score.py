from pathlib import Path

from extract import ask_model, parse_json

PROFILE = Path("candidate_profile.md").read_text()

SCORING_PROMPT = """You are an experienced career advisor. Rate how well the job posting below fits the candidate.
Follow the candidate's stated preferences strictly, for example regarding academic positions, consulting and salary.

Return only a JSON object with these keys:
- "fit_score": an integer from 1 (no fit) to 10 (excellent fit)
- "reason": one or two sentences explaining the score
- "strengths": a list of up to three short points where the candidate matches well
- "gaps": a list of up to three short points where the candidate does not match

Be honest and critical. Do not inflate the score.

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
        profile=PROFILE,
        title=details.get("title") or job["title"],
        company=details.get("company") or "unknown",
        location=details.get("location") or "unknown",
        salary=details.get("salary") or "not stated",
        text=job["text"],
    )
    return parse_json(ask_model(prompt, "claude"))
