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

On your computer you need [git](https://git-scm.com), the GitHub command line tool [gh](https://cli.github.com) and [uv](https://docs.astral.sh/uv/getting-started/installation/). You do not need to install Python yourself, uv takes care of it. `./setup.sh` checks these programs and tells you how to install a missing one.

You also need a few accounts. Step 1 explains each of them. GitHub, Anthropic and Exa are required, the others are optional.

### Step 1. Get your accounts

Create the accounts first and keep the keys at hand. The setup assistant asks for them in this order and checks each one right away. Never post your keys anywhere.

#### GitHub

Stores the code and runs the search twice a day. Sign up at [github.com](https://github.com). The assistant does not ask for a key, it uses the login of the `gh` tool from Step 2. Free.

#### Anthropic

The AI model (Claude Haiku) that reads and rates the jobs. Sign up at the [Claude Console](https://platform.claude.com) (formerly Anthropic Console), add a small amount of credit under "Billing" (5 USD is plenty, switch off automatic reload), then create a key under "API Keys". The assistant asks for the **Anthropic API key**. Paid by use, see [Costs](#costs).

#### Exa

Searches the web for job postings. Sign up at the [Exa dashboard](https://dashboard.exa.ai) and copy your key under "API Keys". The assistant asks for the **Exa API key**. The free monthly credits are usually enough.

#### Notion (optional)

The job board where you track your applications. Sign up at [notion.so](https://www.notion.so), open [Notion integrations](https://www.notion.so/profile/integrations), create a new internal connection called `job-agent` and copy its token. The assistant asks for the **Notion token**. Free.

#### Resend (optional)

Sends you the daily email. Sign up at [resend.com](https://resend.com) with the email address where you want to receive the email, then create a key under "API Keys" with the permission "Sending access". The assistant asks for the **Resend API key** and the **email you signed up to Resend with**, and sends a test email. Free.

#### LinkedIn job alerts (optional)

Adds the jobs from your LinkedIn job alerts. The agent reads the alert emails from a Gmail inbox.

1. Set up job alerts on [LinkedIn](https://www.linkedin.com/jobs/) and have them sent to your Gmail address.
2. Turn on 2-Step Verification for that Google account at [myaccount.google.com/signinoptions/twosv](https://myaccount.google.com/signinoptions/twosv) if it is not on yet.
3. Create an app password called `job-agent` at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) and keep it in your password manager.

The assistant asks for the **Gmail address that gets the alerts** and the **Gmail app password**, and logs in once to check them. The inbox is only ever opened read-only, so no email is marked as read. Free.

### Step 2. Get the code

Open a terminal and run these commands.

```bash
mkdir ~/agents
cd ~/agents
gh auth login
gh repo fork LarsUrban/job-agent --clone
cd job-agent
```

`gh auth login` connects the terminal with your GitHub account. Choose "GitHub.com", "HTTPS" and "Login with a web browser" and follow the instructions. `gh repo fork` creates your own copy of the project on GitHub and downloads it.

### Step 3. Run ./setup.sh

```bash
./setup.sh
```

The script checks the programs and your GitHub login, then starts the setup assistant. The assistant

- creates a private repository `job-agent-data` for the job database and your search settings, or clones it if it already exists,
- asks for the keys from Step 1 and checks each one right away (nothing is shown while you paste a key, that is normal),
- opens your candidate profile and your search settings in an editor,
- shows an overview of everything, saves it to `.env`, sets up the Notion board, stores all keys as encrypted GitHub secrets and creates the key that lets the daily run save its results,
- offers to start a first run on GitHub and shows its progress.

Three things it asks you to do by hand.

- **Your profile.** Replace the example text with your background, strengths, honest gaps, interests and preferences in plain English. The more concrete, the better the ratings. Preferences such as "academic jobs only at top institutions" or "no internships" are followed closely.
- **Your search settings.** Replace the example tracks in `search_config.toml` with the kinds of jobs you are looking for, each with a few search phrases, and set the countries you accept. The comments in the file explain every setting. The assistant checks the file and opens it again if something is wrong.
- **The Notion page.** Create an empty page called `Job Search`, open its `...` menu, choose **Connections** and add `job-agent`. The board is created on that page.

**If a check fails**, the assistant shows what went wrong, for example an unknown key, missing credit or a typo in an email address. Fix the cause, for example copy the key again or add credit, and press Enter to try again. Type `k` to keep the values anyway, for example when you are offline, or `s` to skip an optional service. Your keys only go to GitHub after you have pressed Enter in the overview and confirmed the question that follows.

**To change something later**, run `./setup.sh` again. It goes straight to the overview. Type the number of a service to change its keys, `p` for your profile or `s` for your search settings, and press Enter to save. Values you do not change are kept and not checked again.

When the first run has a green check mark, everything works. From now on the search runs twice a day, at about 6 and 15 o'clock (German time). The second run is a fallback, because GitHub sometimes drops scheduled runs. After each run, the summary page of the run on GitHub shows how many jobs were found, as numbers only.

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
| `[[tracks]]` | One entry per kind of job. Each has a `name`, a Notion `color`, a `roles` text for the Exa search on company career pages and a list of `queries`. Phrase the queries like a description of the page you want, e.g. "Job posting: we are hiring a Data Scientist in Berlin, apply now". Optional are a `description`, with which the model files every job under the track it fits best whatever search found it, and `every_days`, to run the track's searches and career boards only every so many days, e.g. 7 for once a week. Jobs that fit no track are not scored and do not reach the board. |
| `countries` | Accepted countries as two letter codes, e.g. `["DE", "AT", "CH"]`. |
| `other_countries` | Optional. Further countries where a job only counts if it fits very well, e.g. `["GB", "US"]`. |
| `region` | The same area in words, added to searches the agent builds itself. |
| `location_keywords` | Country and city names used to filter career board postings that give their location only as text. |
| `[scores]` | `show` for the terminal report (default 5), `notify` for the email and the Good matches view (default 6), `remind` for the daily reminder of open top picks (default 7), `other_countries` for jobs in the other countries (default 8) and `board`, below which a job is kept in the database only and not written to Notion (default 0). |
| `[linkedin]` | Optional. `track` under which jobs from LinkedIn alerts are filed, by default the first track. |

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

The dry run only lists the jobs that would be rated. `rescore.py` updates both the database and the Notion board. Jobs that now reach the board are added to Notion, and jobs that fall below it are removed from Notion if their status there is still New. Use `--all` instead of `--category` for every open job. After a change of the tracks, add `--retriage` so that the model sorts the jobs into tracks again. Before, pull the database in `job-agent-data`, and afterwards push it.

## Tests

```bash
uv run pytest
```

runs the tests that need no network. They use an empty temporary database and `search_config.example.toml`, so they never touch your real data.

```bash
set -a && source .env && set +a
uv run pytest -m live
```

also runs the tests marked `live`. They call Anthropic, Exa and Resend with the keys from `.env`, cost a few cents and send you a test email.

## Troubleshooting

| Problem | Solution |
|---------|----------|
| `403 Forbidden` when sending email | `NOTIFY_EMAIL` must be exactly the address you signed up with at Resend, in lower case. |
| No email arrives | There may simply be no new jobs at or above your notify score. Also check the spam folder. Run `gh run list --event schedule` to see whether the scheduled runs took place. |
| The setup cannot find the Notion page | The page must be called exactly `Job Search` and the `job-agent` connection must be added under **Connections**. |
| No runs start in your fork | GitHub switches off the workflows of a fork. `./setup.sh` turns them on, and if that fails it says so. Otherwise open the **Actions** tab of your fork, click the button to enable the workflows, then run `./setup.sh` again. |
| The workflow fails at "Check out data repository" | The deploy key is missing. Run `./setup.sh` again and press Enter in the overview, it keeps your existing settings. |
| `git pull` in `job-agent-data` reports a conflict | Run `git checkout --theirs jobs.db`, then redo your status changes and push. |
| "App passwords" says the setting is not available | 2-Step Verification is not turned on for the Google account yet. |
| `ModuleNotFoundError` | Run `uv sync` in the folder `job-agent`. |
| `No candidate profile at ...` | Copy `candidate_profile.example.md` to `candidate_profile.md` and describe yourself there, or run `./setup.sh` and type `p`. |
| `No search settings at ...` | Copy `search_config.example.toml` to `../job-agent-data/search_config.toml`, edit it, then commit and push it in `job-agent-data`. |
| `Unknown category ... in career_boards.toml` | The `category` of that board must be the name of one of the tracks in `search_config.toml`. |

## Costs

| Service | Typical cost per month |
|---------|------------------------|
| GitHub | Free |
| Anthropic | Usually less than one euro. A typical run processes a few dozen new pages at well below one cent per job, so 5 USD of credit lasts for months |
| Exa | Usually within the free monthly credits. A search costs about one cent, the fixed searches, the rotating company searches and the lookups for LinkedIn alerts rarely use up the credits |
| Notion | Free |
| Resend | Free |
| LinkedIn job alerts and Gmail | Free |

## Privacy

Your profile, your search settings, the job database, your email address, your career board list and all API keys and passwords are personal. They are excluded from the public repository via `.gitignore`. In the automatic run they are provided as encrypted GitHub secrets, and the database, the search settings and the career board list live in a separate private repository. The Notion board is a private page in your own workspace, and the connection can only see the page you shared with it. The Gmail inbox is opened read-only, and only alerts from LinkedIn are read. Links from the alert emails are stored without their personal login token. The output of the pipeline is not written to the public workflow logs. Only a summary with numbers, without titles, companies or links, appears on the summary page of each run.

## Project structure

| File | Purpose |
|------|---------|
| `setup.sh` | Starts the setup, checks the programs and the GitHub login |
| `setup_wizard.py` | The setup assistant, asks for and checks all keys and can be run again to change them |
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
| `job_store.py` | Database and duplicate detection by link, title, salary and location |
| `job_boards.py` | List of job boards, whose links are replaced by employer links where possible |
| `duplicates.py` | Asks an AI model whether two titles describe the same position, with a cache |
| `notion_store.py` | Creates the Notion board and adds jobs to it |
| `notion_sync.py` | Takes statuses and new rows over from Notion and removes duplicates (`--dry-run` only reports them) |
| `notion_views.py` | Views, column order and colors of the Notion board |
| `setup_notion.py` | Notion part of the setup |
| `export_to_notion.py` | Copies jobs from the database to Notion |
| `show_jobs.py` | Lists stored jobs in the terminal |
| `set_status.py` | Changes the status of jobs in the terminal |
| `rescore.py` | Rates stored jobs again, those without a score or reason, a whole track, all open jobs or single jobs with `--url`, optionally sorts them into tracks again, and updates Notion |
| `tests/` | Tests, see [Tests](#tests) |
| `.github/workflows/daily.yml` | The automatic runs |
| `legacy/` | The first, agent based version |

## License

MIT, see [LICENSE](LICENSE).
