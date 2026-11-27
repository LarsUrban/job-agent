# job-agent

A daily job search pipeline that finds new job postings on the web, extracts the key facts with a language model, scores how well each posting fits a candidate profile and remembers everything it has seen.

It runs automatically once a day and produces a ranked list of new, relevant openings, grouped into separate tracks (for example science and consulting).

## How it works

Each run goes through the same fixed steps.

1. **Search.** A list of search queries is sent to the [Exa](https://exa.ai) search API, restricted to pages published within the last 60 days.
2. **Skip known pages.** Every link is checked against a local SQLite database before any model is called, so already processed pages cost nothing.
3. **Extract.** A language model reads the page and returns structured JSON with title, company, location, country and salary, and whether the page is a single job posting at all.
4. **Filter.** Plain Python rules drop pages that are not job postings, are outside the target region or are duplicates of a known job (same company and title, even under a different link).
5. **Score.** A language model rates the fit from 1 to 10 against a free text candidate profile and gives a short reason.
6. **Store and report.** Every processed page is stored with its status, so it is never processed twice. New jobs are printed as a ranked report per track.

## From agent to workflow

The project started as an autonomous agent built with [smolagents](https://github.com/huggingface/smolagents). The model received search and database tools and decided on its own what to do. This worked in simple cases but failed in instructive ways.

- The model invented publication dates when it could not find one on the page.
- It silently skipped rules (such as "ignore postings older than 60 days") after a small error in its own code.
- When the model was overloaded and a smaller fallback model took over, the output format broke and results were lost.
- Every step re-read the whole history, which made a single run cost close to 200,000 tokens.

The lesson was that hard rules belong in code, not in the prompt. The current version is a fixed pipeline in which the language model is only used where understanding is actually needed (reading a posting and judging fit). Everything else, such as dates, deduplication, filtering and storage, is plain Python. The result is cheaper, faster and reproducible. The original agent is kept in `legacy/` for reference.

## Project structure

| File | Purpose |
|------|---------|
| `pipeline.py` | Runs the full daily pipeline and prints the report |
| `search.py` | Search via the Exa API |
| `extract.py` | Extracts structured facts from a posting with a language model |
| `score.py` | Scores a posting against the candidate profile |
| `job_store.py` | SQLite storage and duplicate detection |
| `show_jobs.py` | Lists stored jobs, optionally above a minimum score |
| `set_status.py` | Marks jobs as applied, watch, closed or not interested |
| `rescore.py` | Scores stored jobs that have no score yet |
| `test_*.py` | Small manual checks for the individual building blocks |
| `legacy/` | The first, agent based version |

## Setup

The project uses [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/LarsUrban/job-agent.git
cd job-agent
uv sync
```

Create a file `.env` with the API keys.

```text
EXA_API_KEY=...
ANTHROPIC_API_KEY=...
```

Copy the example profile and describe your own background, strengths, gaps and preferences in plain English.

```bash
cp candidate_profile.example.md candidate_profile.md
```

## Usage

```bash
uv run --env-file .env pipeline.py      # run the pipeline
uv run show_jobs.py 6                   # show new jobs with score 6 or higher
uv run set_status.py "Company" applied  # update the status of a job
```

## Models and costs

Extraction and scoring use Claude Haiku through [LiteLLM](https://github.com/BerriAI/litellm), which makes it easy to switch providers. A typical daily run with a few dozen new postings costs well below one cent per posting. A local model via [Ollama](https://ollama.com) is supported for extraction as an alternative.

## Privacy

The candidate profile, the job database and the API keys are personal and are excluded from the repository via `.gitignore`. In the automated GitHub Actions run, the profile and the keys are provided as encrypted repository secrets and the database is kept in the Actions cache.
