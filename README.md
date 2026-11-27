# job-agent

A job search assistant that runs automatically every morning. It searches the web for new job postings, reads them with an AI model, rates how well each one fits your profile, adds them to a Notion board and emails you the best matches.

It remembers every posting it has already seen, so you only ever get new ones.

## What you get

- A **Notion board** with every job found, its score, status, location, salary and a short reason. You can mark jobs as applied, add notes and add jobs you found yourself.
- A **daily email** with new jobs that score 6 out of 10 or higher, with a link to the board.
- Two separate tracks, for example "science" and "consulting", so different kinds of jobs do not get mixed up.

## How it works

Every run goes through the same fixed steps.

1. **Sync with Notion.** Status changes and jobs you added by hand are taken over from the board. Duplicate rows are moved to the Notion trash.
2. **Search.** A list of search phrases is sent to the [Exa](https://exa.ai) search engine. Only pages from the last 60 days are returned.
3. **Skip what is already known.** Every link is checked against the database first. Known pages are skipped before any AI model is asked, so they cost nothing.
4. **Read.** An AI model reads each new page and returns the job title, company, location, country and salary, and whether the page is a single job posting at all.
5. **Filter.** Simple Python rules remove pages that are not job postings, are outside Germany, Austria or Switzerland, or are copies of a job that is already known (same company and title under a different link).
6. **Rate.** An AI model compares the job with your profile and gives a score from 1 to 10 with a short reason.
7. **Save and notify.** Every page is saved with its status. New jobs are added to the Notion board, and those with a score of 6 or higher are sent to you by email.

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

The setup takes about 15 minutes. You do it once. After that, everything runs by itself.

### What you need

| Account | What it is used for | Cost |
|---------|---------------------|------|
| [GitHub](https://github.com) | Stores the code and runs it every morning | Free |
| [Exa](https://dashboard.exa.ai) | Searches the web for job postings | Free monthly credits are enough |
| [Anthropic Console](https://console.anthropic.com) | The AI model (Claude Haiku) that reads and rates the jobs | A few cents per day, 5 USD lasts for months |
| [Notion](https://www.notion.so) | The job board (optional) | Free |
| [Resend](https://resend.com) | Sends you the daily email (optional) | Free |

On your computer you need [git](https://git-scm.com), the GitHub command line tool [gh](https://cli.github.com) and [uv](https://docs.astral.sh/uv/getting-started/installation/). You do not need to install Python yourself, uv takes care of it.

### Step 1. Get the code

Open a terminal and run these commands.

```bash
mkdir ~/agents
cd ~/agents
gh auth login
gh repo fork LarsUrban/job-agent --clone
cd job-agent
```

`gh auth login` connects the terminal with your GitHub account. Choose "GitHub.com", "HTTPS" and "Login with a web browser" and follow the instructions. `gh repo fork` creates your own copy of the project on GitHub and downloads it.

### Step 2. Create your keys

Create one key in each service. The setup script asks for them in the next step. Never post them anywhere.

1. **Exa.** In the [Exa dashboard](https://dashboard.exa.ai) open "API Keys" and copy your key.
2. **Anthropic.** In the [Anthropic Console](https://console.anthropic.com) add a small amount of credit under "Billing" (5 USD is plenty, switch off automatic reload), then create a key under "API Keys".
3. **Notion (optional).** Open [Notion integrations](https://www.notion.so/profile/integrations), create a new internal connection called `job-agent` and copy its token.
4. **Resend (optional).** Sign up at [Resend](https://resend.com) with the email address where you want to receive the daily email. Then create a key under "API Keys" with the permission "Sending access".

### Step 3. Run the setup script

```bash
./setup.sh
```

The script does everything else. It asks for your keys (nothing is shown while you paste, that is normal), opens your profile in an editor, sets up the Notion board, creates a private repository for the job database, stores all keys as encrypted GitHub secrets and starts the first run.

Two things it asks you to do by hand.

- **Your profile.** Replace the example text with your background, strengths, honest gaps, interests and preferences in plain English. The more concrete, the better the ratings. Preferences such as "academic jobs only at top institutions" or "no internships" are followed closely.
- **The Notion page.** Create an empty page called `Job Search`, open its `...` menu, choose **Connections** and add `job-agent`. The board is created on that page.

When the script is done, check the first run.

```bash
gh run list --limit 1
```

A green check mark means everything works. From now on the search runs every morning at about 6 o'clock (German time).

The first emails from Resend may land in your spam folder. Mark them as "not spam" and add `onboarding@resend.dev` to your address book.

---

## Daily use

Open the link in the email or your Notion page `Job Search`.

- **Good matches** shows open jobs with a score of 6 or higher, best first.
- **All jobs** shows everything that was found.

Set the **Status** to `Applied`, `Watch`, `Not interested` or `Closed` and write anything you like into **Notes**. The next run takes your changes over. Jobs marked `Not interested` or `Closed` disappear from Good matches.

You can also add jobs you found yourself, as a new row in the board. Fill in at least **Title**, **Company** and **Link**. The agent recognizes the link and will not add the same job again.

### Without Notion

If you skipped Notion, use the terminal instead. First download the latest database, then list the jobs or change a status.

```bash
cd ~/agents/job-agent-data && git pull
cd ~/agents/job-agent
uv run show_jobs.py 6
uv run set_status.py "Proxima" applied
cd ~/agents/job-agent-data && git add jobs.db && git commit -m "Update statuses" && git push
```

With Notion connected, always change statuses in Notion, because the board wins at the next run.

## Customization

All settings are at the top of `pipeline.py`.

| Setting | Meaning |
|---------|---------|
| `QUERIES` | The search phrases, grouped into tracks. Phrase them like a description of the page you want, e.g. "Job posting, we are hiring a Data Scientist in Berlin, apply now". |
| `DACH_COUNTRIES` | Which countries are accepted. |
| `MIN_SCORE_TO_NOTIFY` | Minimum score for the email (default 6). |
| `MIN_SCORE_TO_SHOW` | Minimum score in the terminal report (default 5). |

The look of the Notion board (column order, colors, views) is defined in `notion_views.py`. After a change, apply it with `uv run --env-file .env notion_views.py`.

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
| The setup cannot find the Notion page | The page must be called exactly `Job Search` and the `job-agent` connection must be added under **Connections**. |
| The workflow fails at "Check out data repository" | The deploy key is missing. Run `./setup.sh` again, it keeps your existing settings. |
| `git pull` in `job-agent-data` reports a conflict | Run `git checkout --theirs jobs.db`, then redo your status changes and push. |
| `ModuleNotFoundError` | Run `uv sync` in the folder `job-agent`. |

## Costs

A typical daily run processes a few dozen new pages. With Claude Haiku this costs well below one cent per job, usually less than one euro per month in total. Exa, Notion and Resend stay within their free plans.

## Privacy

Your profile, the job database, your email address and all API keys are personal. They are excluded from the public repository via `.gitignore`. In the automatic run they are provided as encrypted GitHub secrets, and the database lives in a separate private repository. The Notion board is a private page in your own workspace, and the connection can only see the page you shared with it. The output of the pipeline is not written to the public workflow logs.

## Project structure

| File | Purpose |
|------|---------|
| `setup.sh` | One-time setup |
| `pipeline.py` | Runs the full daily pipeline, prints the report and sends the email |
| `search.py` | Search via the Exa API |
| `extract.py` | Reads the key facts from a posting with an AI model |
| `score.py` | Rates a posting against the candidate profile |
| `notify.py` | Sends the email via Resend |
| `job_store.py` | Database and duplicate detection |
| `notion_store.py` | Creates the Notion board and adds jobs to it |
| `notion_sync.py` | Takes statuses and new rows over from Notion and removes duplicates |
| `notion_views.py` | Views, column order and colors of the Notion board |
| `setup_notion.py` | Notion part of the setup |
| `export_to_notion.py` | Copies jobs from the database to Notion |
| `show_jobs.py` | Lists stored jobs in the terminal |
| `set_status.py` | Changes the status of jobs in the terminal |
| `rescore.py` | Rates stored jobs that have no score yet |
| `test_*.py` | Small manual checks for the individual building blocks |
| `.github/workflows/daily.yml` | The daily automatic run |
| `legacy/` | The first, agent based version |

## License

MIT, see [LICENSE](LICENSE).
