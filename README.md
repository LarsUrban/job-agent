# job-agent

A job search assistant that runs automatically every morning. It searches the web for new job postings, reads them with an AI model, rates how well each one fits your profile and emails you the best matches.

It remembers every posting it has already seen, so you only ever get new ones.

## What you get

- A daily email with new jobs that score 6 out of 10 or higher, sorted by score, with a link and a short reason for each.
- A private database of every job found, including its score, location, salary and your application status.
- Two separate tracks, for example "science" and "consulting", so different kinds of jobs do not get mixed up.

## How it works

Every run goes through the same fixed steps.

1. **Search.** A list of search phrases is sent to the [Exa](https://exa.ai) search engine. Only pages from the last 60 days are returned.
2. **Skip what is already known.** Every link is checked against the database first. Known pages are skipped before any AI model is asked, so they cost nothing.
3. **Read.** An AI model reads each new page and returns the job title, company, location, country and salary, and whether the page is a single job posting at all.
4. **Filter.** Simple Python rules remove pages that are not job postings, are outside Germany, Austria or Switzerland, or are copies of a job that is already known (same company and title under a different link).
5. **Rate.** An AI model compares the job with your profile and gives a score from 1 to 10 with a short reason.
6. **Save and notify.** Every page is saved with its status. New jobs with a score of 6 or higher are sent to you by email.

## From agent to workflow

The project started as an autonomous AI agent built with [smolagents](https://github.com/huggingface/smolagents). The model received search and database tools and decided on its own what to do. This worked in simple cases but failed in instructive ways.

- The model invented publication dates when it could not find one on the page.
- It silently skipped rules (such as "ignore postings older than 60 days") after a small error in its own code.
- When the model was overloaded and a smaller fallback model took over, the output format broke and results were lost.
- Every step re-read the whole history, which made a single run cost close to 200,000 tokens.

The lesson was that hard rules belong in code, not in the prompt. The current version is a fixed pipeline in which the AI model is only used where understanding is actually needed, namely reading a posting and judging the fit. Everything else (dates, duplicates, filters, storage) is plain Python. The result is cheaper, faster and reproducible. The original agent is kept in `legacy/` for reference.

## How this project was built

This project was developed step by step together with Claude (Anthropic) as an AI pair programmer. Design decisions, such as replacing the autonomous agent with a fixed pipeline, keeping personal data out of the public repository and the scoring criteria, were made jointly during development. All code was reviewed, run and tested locally before being committed.

---

## Setup guide

The setup takes about 30 minutes. You do it once. After that, everything runs by itself.

### What you need

Four free or very cheap online accounts.

| Account | What it is used for | Cost |
|---------|---------------------|------|
| [GitHub](https://github.com) | Stores the code and runs it every morning | Free |
| [Exa](https://dashboard.exa.ai) | Searches the web for job postings | Free monthly credits are enough |
| [Anthropic Console](https://console.anthropic.com) | The AI model (Claude Haiku) that reads and rates the jobs | A few cents per day, 5 USD lasts for months |
| [Resend](https://resend.com) | Sends you the daily email | Free |

On your computer you need [git](https://git-scm.com), the GitHub command line tool [gh](https://cli.github.com) and [uv](https://docs.astral.sh/uv/getting-started/installation/). You do not need to install Python yourself, uv takes care of it.

### Step 1. Get the code

Open a terminal and run these commands. They create a folder `agents` and download the project into it.

```bash
mkdir ~/agents
cd ~/agents
gh auth login
gh repo fork LarsUrban/job-agent --clone
cd job-agent
uv sync
```

`gh auth login` connects the terminal with your GitHub account. Choose "GitHub.com", "HTTPS" and "Login with a web browser" and follow the instructions. `gh repo fork` creates your own copy of the project on GitHub and downloads it.

### Step 2. Create your API keys

Create one key in each service and keep them somewhere safe for a moment. Never post them anywhere.

1. **Exa.** In the [Exa dashboard](https://dashboard.exa.ai) open "API Keys" and copy your key.
2. **Anthropic.** In the [Anthropic Console](https://console.anthropic.com) add a small amount of credit under "Billing" (5 USD is plenty, switch off automatic reload), then create a key under "API Keys".
3. **Resend.** Sign up at [Resend](https://resend.com) with the email address where you want to receive the daily email. Then create a key under "API Keys" with the permission "Sending access".

In the folder `job-agent`, create a file called `.env` with this content and fill in your keys and your email address. Use exactly the same email address you used to sign up at Resend, in lower case.

```text
EXA_API_KEY=your-exa-key
ANTHROPIC_API_KEY=your-anthropic-key
RESEND_API_KEY=your-resend-key
NOTIFY_EMAIL=your.address@example.com
```

The file `.env` is listed in `.gitignore`, so it is never uploaded.

### Step 3. Write your profile

The AI rates every job against a short description of you.

```bash
cp candidate_profile.example.md candidate_profile.md
```

Open `candidate_profile.md` and describe your background, strengths, honest gaps, interests and preferences in plain English. The more concrete, the better the ratings. Preferences such as "academic jobs only at top institutions" or "no internships" are followed closely.

This file is also listed in `.gitignore` and is never uploaded.

### Step 4. Create the private database repository

The list of jobs found is stored in a second, **private** repository, so nobody else can see it.

```bash
mkdir ~/agents/job-agent-data
cd ~/agents/job-agent-data
git init -b main
cd ~/agents/job-agent
uv run --env-file .env pipeline.py
cd ~/agents/job-agent-data
git add jobs.db
git commit -m "Initial job database"
gh repo create job-agent-data --private --source=. --remote=origin --push
cd ~/agents/job-agent
```

The first run of `pipeline.py` creates the database and fills it with the first jobs. This can take a few minutes. Make sure the folders are called exactly `job-agent` and `job-agent-data` and are next to each other, because the code looks for the database there.

### Step 5. Allow GitHub to update the database

The daily run needs permission to save the database into your private repository. You give it a key that can do exactly that and nothing else.

1. On GitHub, click your profile picture, then **Settings**, then **Developer settings** at the bottom left, then **Personal access tokens** and **Fine-grained tokens**.
2. Click **Generate new token**.
3. **Token name** `job-agent-data-writer`. **Expiration** 90 days or more.
4. **Repository access** choose **Only select repositories** and select `job-agent-data`.
5. **Permissions** click **Add permissions**, choose **Contents** and set it to **Read and write**.
6. Click **Generate token** and copy it.

### Step 6. Store everything in GitHub

Run these commands in the folder `job-agent`. They store your keys, your email address and your profile as encrypted secrets in your GitHub repository. Nobody can read them, not even you after saving.

```bash
gh secret set -f .env
gh secret set CANDIDATE_PROFILE < candidate_profile.md
gh secret set DATA_REPO_TOKEN
```

The last command asks for a value. Paste the token from step 5 and press Enter. Nothing is shown while pasting, that is normal.

Check the result.

```bash
gh secret list
```

You should see `ANTHROPIC_API_KEY`, `CANDIDATE_PROFILE`, `DATA_REPO_TOKEN`, `EXA_API_KEY`, `NOTIFY_EMAIL` and `RESEND_API_KEY`.

### Step 7. Start the first automatic run

GitHub disables scheduled workflows in forks until you switch them on. Open your repository on GitHub, click the **Actions** tab and confirm that you want to enable workflows. Then start a test run from the terminal and watch it.

```bash
gh workflow run daily.yml
gh run watch
```

When all steps show a green check mark, everything works. From now on the search runs automatically every morning at about 6 o'clock (German time).

The first emails from Resend may land in your spam folder. Mark them as "not spam" and add `onboarding@resend.dev` to your address book.

---

## Daily use

You do not need to do anything for the search itself. Two small habits keep your list up to date.

**See all jobs.** First download the latest database, then list the jobs.

```bash
cd ~/agents/job-agent-data && git pull
cd ~/agents/job-agent
uv run show_jobs.py 6
```

The number is the minimum score. Leave it out to see everything.

**Mark a job as applied, watched or not interesting.** Search by company or title. The script shows all matches and asks which ones to change.

```bash
uv run set_status.py "Proxima" applied
```

Possible statuses are `new`, `applied`, `watch`, `closed` and `not_interested`. Afterwards upload the change, so the daily run knows about it.

```bash
cd ~/agents/job-agent-data
git add jobs.db
git commit -m "Update statuses"
git push
```

Always run `git pull` before and `git push` right after changing statuses. The automatic run also changes the database every morning, and the two changes must not overlap.

## Customization

All settings are at the top of `pipeline.py`.

| Setting | Meaning |
|---------|---------|
| `QUERIES` | The search phrases, grouped into tracks. Phrase them like a description of the page you want, e.g. "Job posting, we are hiring a Data Scientist in Berlin, apply now". |
| `DACH_COUNTRIES` | Which countries are accepted. |
| `MIN_SCORE_TO_NOTIFY` | Minimum score for the email (default 6). |
| `MIN_SCORE_TO_SHOW` | Minimum score in the terminal report (default 5). |

The schedule is in `.github/workflows/daily.yml` in the line with `cron`. The time is in UTC.

If you change your profile, update the secret as well.

```bash
gh secret set CANDIDATE_PROFILE < candidate_profile.md
```

## Troubleshooting

| Problem | Solution |
|---------|----------|
| `403 Forbidden` when sending email | `NOTIFY_EMAIL` must be exactly the address you signed up with at Resend, in lower case. |
| No email arrives | There may simply be no new jobs with score 6 or higher. Also check the spam folder. |
| The workflow fails at "Check out data repository" | The token from step 5 has expired or does not include `job-agent-data`. Create a new one and run `gh secret set DATA_REPO_TOKEN` again. |
| `git pull` in `job-agent-data` reports a conflict | Run `git checkout --theirs jobs.db`, then redo your status changes and push. |
| `ModuleNotFoundError` | Run `uv sync` in the folder `job-agent`. |

## Costs

A typical daily run processes a few dozen new pages. With Claude Haiku this costs well below one cent per job, usually less than one euro per month in total. Exa and Resend stay within their free plans.

## Privacy

Your profile, the job database, your email address and all API keys are personal. They are excluded from the public repository via `.gitignore`. In the automatic run, they are provided as encrypted GitHub secrets, and the database lives in a separate private repository. The output of the pipeline is not written to the public workflow logs.

## Project structure

| File | Purpose |
|------|---------|
| `pipeline.py` | Runs the full daily pipeline, prints the report and sends the email |
| `search.py` | Search via the Exa API |
| `extract.py` | Reads the key facts from a posting with an AI model |
| `score.py` | Rates a posting against the candidate profile |
| `notify.py` | Sends the email via Resend |
| `job_store.py` | Database and duplicate detection |
| `show_jobs.py` | Lists stored jobs |
| `set_status.py` | Changes the status of jobs |
| `rescore.py` | Rates stored jobs that have no score yet |
| `test_*.py` | Small manual checks for the individual building blocks |
| `.github/workflows/daily.yml` | The daily automatic run |
| `legacy/` | The first, agent based version |

## License

MIT, see [LICENSE](LICENSE).
