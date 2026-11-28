# job-agent

A job search assistant that runs automatically twice a day. It collects new job postings from a web search, from company career pages and from your LinkedIn job alerts, reads them with an AI model, rates how well each one fits your profile, adds them to a Notion board and emails you the best matches.

It remembers every posting it has already seen, so you only ever get new ones.

## What you get

- A **Notion board** with every job found, its score, status, location, salary and a short reason. You can mark jobs as applied, add notes and add jobs you found yourself.
- A **daily email** with new jobs that score 6 out of 10 or higher (you can change the threshold), with a link to the board.
- As many **tracks** as you like, for example "data" and "product", each with its own search phrases, so different kinds of jobs do not get mixed up.

What to search for (tracks, search phrases, countries, score thresholds) is set in one file, `search_config.toml`, in your private data repository. You never need to change the code.

## How it works

Every run goes through the same fixed steps.

1. **Sync with Notion.** Status changes and jobs you added by hand are taken over from the board. Duplicate rows are moved to the Notion trash. Duplicates are also found when the company name is written slightly differently or the title is translated. An AI model compares such titles, and its answers are cached.
2. **Collect.** Jobs come from three sources.
   - The search phrases of each track in `search_config.toml` are sent to the [Exa](https://exa.ai) search engine. Only pages from the last 60 days are returned.
   - Company career pages listed in `career_boards.toml` are read directly through the open job APIs of Greenhouse, Lever, Ashby, Personio and SmartRecruiters. Companies without such an API (for example on Workday) are searched with Exa on their own career domains, each one every three days to save credits.
   - LinkedIn job alerts are read from your Gmail inbox (optional). For each job, Exa looks for the original posting on the employer's site. If none is found, the LinkedIn link is kept.
3. **Skip what is already known.** Every link is checked against the database first. Known pages are skipped before any AI model is asked, so they cost nothing. Internships, student jobs, apprenticeships, theses and events are removed by their title at this point too.
4. **Read.** An AI model reads each new page and returns the job title, company, location, country and salary, and whether the page is a single job posting at all.
5. **Filter.** Simple Python rules remove pages that are not job postings, are outside the countries you accept in `search_config.toml`, or are copies of a job that is already known (same company and title under a different link). A job with offices in several countries is kept if at least one of them is in an accepted country.
6. **Rate.** An AI model compares the job with your profile and gives a score from 1 to 10 with a short reason.
7. **Save and notify.** Every page is saved with its status. New jobs are added to the Notion board, and those at or above your notify score (default 6) are sent to you by email.

## From agent to workflow

The project started as an autonomous AI agent built with [smolagents](https://github.com/huggingface/smolagents). The model received search and database tools and decided on its own what to do. This worked in simple cases but failed in instructive ways.

- The model invented publication dates when it could not find one on the page.
- It silently skipped rules (such as "ignore postings older than 60 days") after a small error in its own code.
- When the model was overloaded and a smaller fallback model took over, the output format broke and results were lost.
- Every step re-read the whole history, which made a single run cost close to 200,000 tokens.

The lesson was that hard rules belong in code, not in the prompt. The current version is a fixed pipeline in which the AI model is only used where understanding is actually needed, namely reading a posting, judging the fit and telling whether two titles describe the same position. Everything else (dates, filters, storage, matching links) is plain Python. The result is cheaper, faster and reproducible. The original agent is kept in `legacy/` for reference.

## How this project was built

This project was developed step by step together with Claude (Anthropic) as an AI pair programmer. Design decisions, such as replacing the autonomous agent with a fixed pipeline, keeping personal data out of the public repository and the scoring criteria, were made jointly during development. All code was reviewed, run and tested locally before being committed.

---

## Setup guide

The setup takes about 15 minutes. You do it once. After that, everything runs by itself.

### What you need

| Account | What it is used for | Cost |
|---------|---------------------|------|
| [GitHub](https://github.com) | Stores the code and runs it twice a day | Free |
| [Exa](https://dashboard.exa.ai) | Searches the web for job postings | Free monthly credits are enough |
| [Anthropic Console](https://console.anthropic.com) | The AI model (Claude Haiku) that reads and rates the jobs | A few cents per day, 5 USD lasts for months |
| [Notion](https://www.notion.so) | The job board (optional) | Free |
| [Resend](https://resend.com) | Sends you the daily email (optional) | Free |
| [Gmail](https://mail.google.com) | Receives your LinkedIn job alerts (optional) | Free |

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

The script does everything else. It asks for your keys (nothing is shown while you paste, that is normal), opens your profile in an editor, creates a private repository for the job database, opens your search settings in an editor, sets up the Notion board, stores all keys as encrypted GitHub secrets and starts the first run.

Three things it asks you to do by hand.

- **Your profile.** Replace the example text with your background, strengths, honest gaps, interests and preferences in plain English. The more concrete, the better the ratings. Preferences such as "academic jobs only at top institutions" or "no internships" are followed closely.
- **Your search settings.** The file `search_config.toml` is copied from `search_config.example.toml` into your private data repository. Replace the example tracks with the kinds of jobs you are looking for, each with a few search phrases, and set the countries you accept. The comments in the file explain every setting. The script checks the file and opens it again if something is wrong.
- **The Notion page.** Create an empty page called `Job Search`, open its `...` menu, choose **Connections** and add `job-agent`. The board is created on that page.

When the script is done, check the first run.

```bash
gh run list --limit 1
```

A green check mark means everything works. From now on the search runs twice a day, at about 6 and 15 o'clock (German time). The second run is a fallback, because GitHub sometimes drops scheduled runs.

The first emails from Resend may land in your spam folder. Mark them as "not spam" and add `onboarding@resend.dev` to your address book.

### Step 4. Add company career pages (optional)

Copy the example file into your private data repository and edit it there.

```bash
cp career_boards.example.toml ../job-agent-data/career_boards.toml
```

To find out which applicant system a company uses, run for example

```bash
uv run probe_ats.py "Black Forest Labs" Helsing --track data
```

and copy the printed entries into the file. The `category` of every entry must be the name of one of your tracks. Without `--track`, the first track of your search settings is used. For companies without an open job API, use `ats = "exa"` with the company's own career domains. Prefer a company-specific host such as `bayer.wd103.myworkdayjobs.com` over the shared `myworkdayjobs.com`, which returns jobs of many other companies. Commit and push the file in `job-agent-data`.

### Step 5. Add LinkedIn job alerts (optional)

Set up job alerts on LinkedIn with the Gmail address you want to use. Then create an app password for that Google account.

1. Turn on 2-Step Verification at [myaccount.google.com/signinoptions/twosv](https://myaccount.google.com/signinoptions/twosv) if it is not on yet.
2. Create an app password called `job-agent` at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) and keep it in your password manager.
3. Add both values to your local `.env` file.

```
GMAIL_ADDRESS=your.address@gmail.com
GMAIL_APP_PASSWORD=abcdefghijklmnop
```

4. Store them as GitHub secrets. The values are read from `.env`, so they never appear on screen or in your shell history.

```bash
grep '^GMAIL_ADDRESS=' .env | cut -d= -f2- | gh secret set GMAIL_ADDRESS
grep '^GMAIL_APP_PASSWORD=' .env | cut -d= -f2- | gh secret set GMAIL_APP_PASSWORD
```

Check the connection with `uv run --env-file .env linkedin_alerts.py`. It lists the jobs from the alerts of the last three days and looks up the original posting for the first five. The inbox is opened read-only, so no email is marked as read.

---

## Daily use

Open the link in the email or your Notion page `Job Search`.

- **Good matches** shows open jobs at or above your notify score (default 6), best first.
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

What the agent searches for is set in `search_config.toml` in your private data repository. See `search_config.example.toml` for all settings with comments.

| Setting | Meaning |
|---------|---------|
| `[[tracks]]` | One entry per kind of job. Each has a `name`, a Notion `color`, a `roles` text for the Exa search on company career pages and a list of `queries`. Phrase the queries like a description of the page you want, e.g. "Job posting: we are hiring a Data Scientist in Berlin, apply now". |
| `countries` | Accepted countries as two letter codes, e.g. `["DE", "AT", "CH"]`. |
| `region` | The same area in words, added to searches the agent builds itself. |
| `location_keywords` | Country and city names used to filter career board postings that give their location only as text. |
| `[scores]` | `show` for the terminal report (default 5), `notify` for the email and the Good matches view (default 6), `remind` for the daily reminder of open top picks (default 7). |
| `[linkedin]` | `track` under which jobs from LinkedIn alerts are filed. |

Check the file with `uv run search_config.py`, then commit and push it in `job-agent-data` so that the daily run uses it.

When you add a track or change a color or the notify score, update the Notion board with `uv run --env-file .env notion_views.py`. Renaming or removing a track can leave the Track field of older jobs empty, so add new tracks rather than renaming old ones.

Titles that are skipped before any AI model is asked, such as internships, are set in `EXCLUDED_TITLE_PATTERN` in `pipeline.py`. The look of the Notion board (column order, status colors, views) is defined in `notion_views.py`.

The schedule is in `.github/workflows/daily.yml` in the lines with `cron`. The time is in UTC.

If you change your profile, update the secret as well, and rate the stored jobs of a track again so that the board reflects the new profile. Replace `data` with the name of your track.

```bash
gh secret set CANDIDATE_PROFILE < candidate_profile.md
uv run --env-file .env rescore.py --category data --dry-run
uv run --env-file .env rescore.py --category data
```

The dry run only lists the jobs that would be rated. `rescore.py` updates both the database and the Notion board. Afterwards push the database in `job-agent-data`.

## Troubleshooting

| Problem | Solution |
|---------|----------|
| `403 Forbidden` when sending email | `NOTIFY_EMAIL` must be exactly the address you signed up with at Resend, in lower case. |
| No email arrives | There may simply be no new jobs at or above your notify score. Also check the spam folder. Run `gh run list --event schedule` to see whether the scheduled runs took place. |
| The setup cannot find the Notion page | The page must be called exactly `Job Search` and the `job-agent` connection must be added under **Connections**. |
| The workflow fails at "Check out data repository" | The deploy key is missing. Run `./setup.sh` again, it keeps your existing settings. |
| `git pull` in `job-agent-data` reports a conflict | Run `git checkout --theirs jobs.db`, then redo your status changes and push. |
| "App passwords" says the setting is not available | 2-Step Verification is not turned on for the Google account yet. |
| `ModuleNotFoundError` | Run `uv sync` in the folder `job-agent`. |
| `No search settings at ...` | Copy `search_config.example.toml` to `../job-agent-data/search_config.toml`, edit it, then commit and push it in `job-agent-data`. |
| `Unknown category ... in career_boards.toml` | The `category` of that board must be the name of one of the tracks in `search_config.toml`. |

## Costs

A typical run processes a few dozen new pages. With Claude Haiku this costs well below one cent per job, usually less than one euro per month in total. Exa costs about one cent per search. The fixed searches, the rotating company searches and the lookups for LinkedIn alerts usually stay within the free monthly Exa credits. Notion, Resend and Gmail are free.

## Privacy

Your profile, your search settings, the job database, your email address, your career board list and all API keys and passwords are personal. They are excluded from the public repository via `.gitignore`. In the automatic run they are provided as encrypted GitHub secrets, and the database, the search settings and the career board list live in a separate private repository. The Notion board is a private page in your own workspace, and the connection can only see the page you shared with it. The Gmail inbox is opened read-only, and only alerts from LinkedIn are read. Links from the alert emails are stored without their personal login token. The output of the pipeline is not written to the public workflow logs.

## Project structure

| File | Purpose |
|------|---------|
| `setup.sh` | One-time setup |
| `pipeline.py` | Runs the full pipeline, prints the report and sends the email |
| `search_config.py` | Reads and checks the search settings (`uv run search_config.py` shows them) |
| `search_config.example.toml` | Example search settings with comments |
| `search.py` | Search via the Exa API |
| `careers.py` | Reads jobs from company career pages and searches companies without an open API with Exa |
| `career_boards.example.toml` | Example list of companies for `careers.py` |
| `probe_ats.py` | Finds the applicant system of a company and prints an entry for the career board list |
| `linkedin_alerts.py` | Reads LinkedIn job alerts from Gmail and looks up the original postings |
| `extract.py` | Reads the key facts from a posting with an AI model |
| `score.py` | Rates a posting against the candidate profile |
| `notify.py` | Sends the email via Resend |
| `job_store.py` | Database and duplicate detection by link, company and title |
| `job_boards.py` | List of job boards, whose links are replaced by employer links where possible |
| `duplicates.py` | Asks an AI model whether two titles describe the same position, with a cache |
| `notion_store.py` | Creates the Notion board and adds jobs to it |
| `notion_sync.py` | Takes statuses and new rows over from Notion and removes duplicates (`--dry-run` only reports them) |
| `notion_views.py` | Views, column order and colors of the Notion board |
| `setup_notion.py` | Notion part of the setup |
| `export_to_notion.py` | Copies jobs from the database to Notion |
| `show_jobs.py` | Lists stored jobs in the terminal |
| `set_status.py` | Changes the status of jobs in the terminal |
| `rescore.py` | Rates stored jobs again, those without a score or a whole track, and updates Notion |
| `tests/` | Tests. `uv run pytest` runs those without network, `uv run pytest -m live` those that call Anthropic, Exa or Resend (needs the keys from `.env`, sends a test email) |
| `.github/workflows/daily.yml` | The automatic runs |
| `legacy/` | The first, agent based version |

## License

MIT, see [LICENSE](LICENSE).
