"""Interactive setup assistant for job-agent.

Reads the existing .env, asks for every value and checks it right away,
and finally stores everything locally and as GitHub secrets.
"""

import imaplib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from getpass import getpass
from pathlib import Path
from typing import Callable

import requests

from search_config import SearchConfigError, parse_search_config

ENV_PATH = Path(".env")
TEMPORARY_ENV_PATH = Path(".env.tmp")
REMOVE_WORD = "remove"
CHECK_TIMEOUT = 20
# Same model as in extract.py, so the check also proves this model is usable.
ANTHROPIC_MODEL = "claude-haiku-5-5"
# Same version as in notion_store.py.
NOTION_VERSION = "2026-03-11"
GMAIL_IMAP_HOST = "imap.gmail.com"
PROFILE_PATH = Path("candidate_profile.md")
PROFILE_EXAMPLE_PATH = Path("candidate_profile.example.md")
DATA_REPO_NAME = "job-agent-data"
DATABASE_NAME = "jobs.db"
DATABASE_BACKUP_NAME = "jobs.db.local-backup"
SEARCH_CONFIG_NAME = "search_config.toml"
SEARCH_CONFIG_EXAMPLE_PATH = Path("search_config.example.toml")
# Written to .env by setup_notion.py once the board exists.
NOTION_RESULT_NAMES = ("NOTION_DATA_SOURCE_ID", "NOTION_DATABASE_URL")
DEPLOY_KEY_SECRET = "DATA_REPO_DEPLOY_KEY"
DEPLOY_KEY_TITLE = "job-agent-actions"
WORKFLOW_FILE = "daily.yml"


def read_env():
    values = {}
    if not ENV_PATH.exists():
        return values
    for line in ENV_PATH.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        values[name.strip()] = value.strip()
    return values


def write_env(values):
    lines = [f"{name}={value}" for name, value in values.items() if value]
    file_descriptor = os.open(
        TEMPORARY_ENV_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600
    )
    with os.fdopen(file_descriptor, "w") as env_file:
        env_file.write("\n".join(lines) + "\n")
    os.replace(TEMPORARY_ENV_PATH, ENV_PATH)


def mask(value):
    """Show only the last characters of a secret, enough to recognize it."""
    if not value:
        return "(not set)"
    if len(value) >= 24:
        visible = 4
    elif len(value) >= 12:
        visible = 2
    else:
        return "********"
    return f"…{value[-visible:]}"


def ask_value(label, current="", secret=False, optional=False):
    """Ask for one value. Returns the new value, or "" if it is not set."""
    hints = []
    if current:
        shown = mask(current) if secret else current
        hints.append(f"now {shown}, Enter keeps it")
        if optional:
            hints.append(f"type {REMOVE_WORD} to remove it")
    elif optional:
        hints.append("Enter skips")
    prompt = f"{label} [{', '.join(hints)}]: " if hints else f"{label}: "

    while True:
        if secret:
            answer = getpass(prompt).strip()
        else:
            answer = input(prompt).strip()

        if not answer:
            if current or optional:
                return current
            print("  This value is required, please enter it.")
            continue
        if optional and answer.lower() == REMOVE_WORD:
            return ""
        if secret:
            print(f"  received {mask(answer)}")
        return answer


def error_text(response):
    """Short error message from an API response, without any request data."""
    try:
        data = response.json()
    except ValueError:
        return response.text[:200]
    if not isinstance(data, dict):
        return response.text[:200]
    error = data.get("error")
    if isinstance(error, dict):
        return str(error.get("message", error))[:200]
    if error:
        return str(error)[:200]
    if data.get("message"):
        return str(data["message"])[:200]
    return response.text[:200]


def check_anthropic(api_key):
    """Send a one token request. Returns (ok, message)."""
    try:
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": ANTHROPIC_MODEL,
                "max_tokens": 1,
                "messages": [{"role": "user", "content": "Hi"}],
            },
            timeout=CHECK_TIMEOUT,
        )
    except requests.RequestException:
        return False, "No connection to Anthropic. Check your internet connection."

    if response.ok:
        return True, "Anthropic key works."
    if response.status_code == 401:
        return False, "Anthropic does not know this key. Copy it again from the Console."
    message = error_text(response)
    if "credit balance" in message.lower():
        return False, "The key is valid, but there is no credit. Add some under Billing."
    return False, f"Anthropic answered {response.status_code}: {message}"


def check_exa(api_key):
    """Run a search with a single result and no page text. Returns (ok, message)."""
    try:
        response = requests.post(
            "https://api.exa.ai/search",
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json={"query": "job posting data scientist", "numResults": 1},
            timeout=CHECK_TIMEOUT,
        )
    except requests.RequestException:
        return False, "No connection to Exa. Check your internet connection."

    if response.ok:
        return True, "Exa key works."
    if response.status_code in (401, 403):
        return False, "Exa does not know this key. Copy it again from the dashboard."
    if response.status_code == 402:
        return False, "The key is valid, but the Exa credits are used up."
    return False, f"Exa answered {response.status_code}: {error_text(response)}"


def check_notion(token):
    """Ask Notion which connection the token belongs to. Returns (ok, message)."""
    try:
        response = requests.get(
            "https://api.notion.com/v1/users/me",
            headers={
                "Authorization": f"Bearer {token}",
                "Notion-Version": NOTION_VERSION,
            },
            timeout=CHECK_TIMEOUT,
        )
    except requests.RequestException:
        return False, "No connection to Notion. Check your internet connection."

    if response.ok:
        name = response.json().get("name") or "unnamed"
        return True, f"Notion token works (connection '{name}')."
    if response.status_code == 401:
        return False, "Notion does not know this token. Copy it again from the integrations page."
    return False, f"Notion answered {response.status_code}: {error_text(response)}"


def check_resend(api_key, email):
    """Send a real test email to the given address. Returns (ok, message)."""
    try:
        response = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "from": "Job Agent <onboarding@resend.dev>",
                "to": [email],
                "subject": "job-agent setup test",
                "html": "<p>If you can read this, the daily email will work.</p>",
            },
            timeout=CHECK_TIMEOUT,
        )
    except requests.RequestException:
        return False, "No connection to Resend. Check your internet connection."

    if response.ok:
        return True, f"Test email sent to {email}. Check your inbox and spam folder."
    message = error_text(response)
    if "api key is invalid" in message.lower() or response.status_code == 401:
        return False, "Resend does not know this key. Copy it again from the Resend website."
    if "testing emails" in message.lower():
        return False, (
            "Resend only sends to the address you signed up with. "
            "Enter exactly that address."
        )
    if response.status_code == 422 and "`to`" in message:
        return False, "Resend does not accept this email address. Check it for typos."
    return False, f"Resend answered {response.status_code}: {message}"


def check_gmail(address, app_password):
    """Log in to Gmail over IMAP and log out again. Returns (ok, message)."""
    try:
        connection = imaplib.IMAP4_SSL(GMAIL_IMAP_HOST, timeout=CHECK_TIMEOUT)
    except OSError:
        return False, "No connection to Gmail. Check your internet connection."

    try:
        # Google shows app passwords in groups of four with spaces.
        connection.login(address, app_password.replace(" ", ""))
    except imaplib.IMAP4.error as error:
        message = str(error).lower()
        if "application-specific password" in message:
            return False, (
                "This is your normal Google password. "
                "Create an app password and enter that instead."
            )
        return False, (
            "Gmail did not accept the address or app password. "
            "Check both for typos."
        )
    finally:
        try:
            connection.logout()
        except (imaplib.IMAP4.error, OSError):
            pass
    return True, f"Gmail login works for {address}."


def keep_as_is(value):
    return value


def lower_case(value):
    return value.lower()


def without_spaces(value):
    return value.replace(" ", "")


@dataclass
class Field:
    name: str
    label: str
    secret: bool = False
    normalize: Callable[[str], str] = keep_as_is


@dataclass
class Service:
    title: str
    description: str
    fields: list[Field]
    check: Callable[..., tuple[bool, str]]
    optional: bool = False


SERVICES = [
    Service(
        "Anthropic (required)",
        "The AI model. Create a key at https://console.anthropic.com under API Keys.",
        [Field("ANTHROPIC_API_KEY", "Anthropic API key", secret=True)],
        check_anthropic,
    ),
    Service(
        "Exa (required)",
        "The web search. Copy your key at https://dashboard.exa.ai under API Keys.",
        [Field("EXA_API_KEY", "Exa API key", secret=True)],
        check_exa,
    ),
    Service(
        "Notion (optional)",
        "The job board. Create a connection called job-agent at "
        "https://www.notion.so/profile/integrations and copy its token.",
        [Field("NOTION_TOKEN", "Notion token", secret=True)],
        check_notion,
        optional=True,
    ),
    Service(
        "Resend (optional)",
        "The daily email. Create a key with sending access at https://resend.com. "
        "A test email is sent right away.",
        [
            Field("RESEND_API_KEY", "Resend API key", secret=True),
            Field("NOTIFY_EMAIL", "Email you signed up to Resend with", normalize=lower_case),
        ],
        check_resend,
        optional=True,
    ),
    Service(
        "LinkedIn job alerts (optional)",
        "Reads your LinkedIn job alerts from Gmail. Set up job alerts on LinkedIn first, "
        "then turn on 2-step verification for your Google account and create an "
        "app password at https://myaccount.google.com/apppasswords",
        [
            Field("GMAIL_ADDRESS", "Gmail address that gets the alerts", normalize=lower_case),
            Field("GMAIL_APP_PASSWORD", "Gmail app password", secret=True, normalize=without_spaces),
        ],
        check_gmail,
        optional=True,
    ),
]


def clear_service(service, values):
    for field in service.fields:
        values[field.name] = ""


def ask_service(service, values):
    """Ask for all values of one service and check them. Updates values in place."""
    print()
    print(service.title)
    print(f"  {service.description}")
    entered = {field.name: values.get(field.name, "") for field in service.fields}
    original = dict(entered)

    while True:
        for index, field in enumerate(service.fields):
            answer = ask_value(
                field.label,
                entered[field.name],
                secret=field.secret,
                optional=service.optional and index == 0,
            )
            entered[field.name] = field.normalize(answer)
            if index == 0 and not entered[field.name]:
                clear_service(service, values)
                print("  skipped")
                return

        if entered == original:
            print("  unchanged, not checked again")
            values.update(entered)
            return

        ok, message = service.check(*(entered[field.name] for field in service.fields))
        print(f"  {message}")
        if ok:
            values.update(entered)
            return

        choices = "Enter tries again, k keeps the values anyway"
        if service.optional:
            choices += ", s skips this service"
        choice = input(f"  {choices}: ").strip().lower()
        if choice == "k":
            values.update(entered)
            return
        if choice == "s" and service.optional:
            clear_service(service, values)
            print("  skipped")
            return


def open_in_editor(path):
    """Open a file in the user's editor and wait until it is closed."""
    editor = os.environ.get("EDITOR") or "nano"
    input(f"Press Enter to open {path} in {editor}. Save and close it when you are done.")
    subprocess.run([*shlex.split(editor), str(path)], check=False)


def profile_status():
    if not PROFILE_PATH.exists():
        return "missing"
    if PROFILE_PATH.read_text() == PROFILE_EXAMPLE_PATH.read_text():
        return "still the example text"
    return "written"


def edit_profile():
    print()
    print("Candidate profile")
    print("  Describe your background, strengths, honest gaps, interests and preferences")
    print("  in plain English. The more concrete, the better the ratings.")
    if not PROFILE_PATH.exists():
        shutil.copy(PROFILE_EXAMPLE_PATH, PROFILE_PATH)
        print(f"  Created {PROFILE_PATH} from the example. Replace the example text.")
    open_in_editor(PROFILE_PATH)
    print(f"  Profile: {profile_status()}")


def check_search_config(path):
    """Parse and check the search settings. Returns (ok, message)."""
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as error:
        return False, f"not valid TOML, {error}"
    try:
        config = parse_search_config(data)
    except SearchConfigError as error:
        return False, str(error)
    return True, f"tracks {', '.join(config.track_names)}"


def search_config_status(path):
    if not path.exists():
        return "missing"
    ok, message = check_search_config(path)
    if not ok:
        return f"has a problem, {message}"
    if path.read_text() == SEARCH_CONFIG_EXAMPLE_PATH.read_text():
        return "still the example"
    return message


def edit_search_config(path):
    print()
    print("Search settings")
    print("  Set up your tracks (kinds of jobs) with their search texts, the countries")
    print("  you accept and the score thresholds. The comments in the file explain")
    print("  every setting.")
    if not path.exists():
        shutil.copy(SEARCH_CONFIG_EXAMPLE_PATH, path)
        print(f"  Created {path} from the example.")
    while True:
        open_in_editor(path)
        ok, message = check_search_config(path)
        if ok:
            print(f"  Search settings are fine, {message}.")
            return
        print(f"  The search settings have a problem. {message}")
        answer = input("  Enter opens the editor again, q leaves it for now: ")
        if answer.strip().lower() == "q":
            return


def is_complete(values):
    """True if every required value is set."""
    return all(
        values.get(field.name)
        for service in SERVICES
        if not service.optional
        for field in service.fields
    )


def print_overview(values, search_config_path):
    print()
    print("Overview (nothing is sent to GitHub yet)")
    for number, service in enumerate(SERVICES, start=1):
        print(f"  {number}  {service.title}")
        for field in service.fields:
            value = values.get(field.name, "")
            shown = mask(value) if field.secret else (value or "(not set)")
            print(f"       {field.label:<36} {shown}")
    print(f"  p  Candidate profile ({profile_status()})")
    print(f"  s  Search settings ({search_config_status(search_config_path)})")


def review(values, search_config_path):
    """Let the user change single entries. Returns True to save, False to quit."""
    while True:
        print_overview(values, search_config_path)
        print()
        answer = input("Number, p or s to change, Enter to save, q to quit without saving: ")
        answer = answer.strip().lower()
        if not answer:
            if not is_complete(values):
                print("  Anthropic and Exa are required. Please set them first.")
            elif profile_status() == "missing":
                print("  The candidate profile is missing. Type p to write it.")
            elif not search_config_path.exists() or not check_search_config(search_config_path)[0]:
                print("  The search settings are missing or have a problem. Type s to fix them.")
            else:
                return True
        elif answer == "q":
            return False
        elif answer == "p":
            edit_profile()
        elif answer == "s":
            edit_search_config(search_config_path)
        elif answer.isdigit() and 1 <= int(answer) <= len(SERVICES):
            ask_service(SERVICES[int(answer) - 1], values)
        else:
            print("  Please type one of the choices shown.")


def run(command, input_text=None):
    """Run a command and capture its output. Secrets go in via input_text only."""
    return subprocess.run(
        command, input=input_text, text=True, capture_output=True, check=False
    )


def github_repo():
    """owner/name of the repository in the remote origin, which is your own fork."""
    url = run(["git", "remote", "get-url", "origin"]).stdout.strip()
    match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
    if not match:
        raise SystemExit(f"Could not read the GitHub repository from origin ({url}).")
    return match.group(1)


def update_data_repo(data_dir):
    """Take over the newest database from GitHub, for example from the daily run.

    The database on GitHub always wins. Local changes to it, for example from
    test runs, are copied to a backup file first.
    """
    database_changed = run(
        ["git", "-C", str(data_dir), "diff", "--quiet", "--", DATABASE_NAME]
    ).returncode != 0
    if database_changed:
        shutil.copy(data_dir / DATABASE_NAME, data_dir / DATABASE_BACKUP_NAME)
        run(["git", "-C", str(data_dir), "checkout", "--", DATABASE_NAME])
        print(f"  local changes to {DATABASE_NAME} saved as {DATABASE_BACKUP_NAME}")
    run(["git", "-C", str(data_dir), "fetch", "origin"])
    if run(["git", "-C", str(data_dir), "rev-parse", "--verify", "origin/main"]).returncode != 0:
        return
    result = run(["git", "-C", str(data_dir), "merge", "--ff-only", "origin/main"])
    if result.returncode == 0:
        print("  up to date with GitHub")
    else:
        print(f"  WARNING could not update from GitHub, {result.stderr.strip()}")


def push_data_repo(data_dir, include_database):
    """Commit and push the settings, and the database if it is new. Returns True on success."""
    print()
    print("Saving the data repository")
    names = [SEARCH_CONFIG_NAME, "career_boards.toml"]
    if include_database:
        names.insert(0, DATABASE_NAME)
    files = [name for name in names if (data_dir / name).exists()]
    run(["git", "-C", str(data_dir), "add", *files])
    if run(["git", "-C", str(data_dir), "diff", "--cached", "--quiet"]).returncode == 0:
        print("  nothing changed")
        return True
    result = run([
        "git", "-C", str(data_dir), "commit", "-m", "Update settings from the setup",
    ])
    if result.returncode != 0:
        print(f"  FAILED commit, {result.stderr.strip() or result.stdout.strip()}")
        return False
    result = run(["git", "-C", str(data_dir), "push", "-u", "origin", "HEAD:main"])
    if result.returncode != 0:
        print(f"  FAILED push, {result.stderr.strip()}")
        return False
    print(f"  pushed {', '.join(files)}")
    return True


def ensure_data_repo(repo):
    """Create and clone the private data repository if needed.

    Returns its folder and whether the job database was created just now.
    """
    owner = repo.split("/")[0]
    data_repo = f"{owner}/{DATA_REPO_NAME}"
    data_dir = Path.cwd().parent / DATA_REPO_NAME
    print()
    print(f"Private data repository {data_repo}")

    if run(["gh", "repo", "view", data_repo]).returncode == 0:
        print("  exists on GitHub")
    else:
        answer = input("  It does not exist yet. Create it as a private repository now? [Y/n]: ")
        if answer.strip().lower() not in ("", "y", "yes"):
            raise SystemExit("The data repository is needed. Run the setup again when you are ready.")
        result = run([
            "gh", "repo", "create", data_repo, "--private",
            "--description", "Private job database for job-agent",
        ])
        if result.returncode != 0:
            raise SystemExit(f"Could not create {data_repo}: {result.stderr.strip()}")
        print("  created")

    if (data_dir / ".git").exists():
        print(f"  found at {data_dir}")
    else:
        result = run(["gh", "repo", "clone", data_repo, str(data_dir)])
        if result.returncode != 0:
            raise SystemExit(f"Could not clone {data_repo}: {result.stderr.strip()}")
        print(f"  cloned to {data_dir}")

    update_data_repo(data_dir)

    user_id = run(["gh", "api", "user", "--jq", ".id"]).stdout.strip()
    noreply_email = f"{user_id}+{owner}@users.noreply.github.com"
    run(["git", "-C", str(data_dir), "config", "user.name", owner])
    run(["git", "-C", str(data_dir), "config", "user.email", noreply_email])
    print(f"  commits there use {noreply_email}")

    database_path = data_dir / DATABASE_NAME
    if database_path.exists():
        print("  job database found")
        return data_dir, False
    subprocess.run(
        [sys.executable, "-c", "from job_store import init_db; init_db()"],
        env={**os.environ, "JOB_DB_PATH": str(database_path)},
        check=True,
    )
    print("  job database created")
    return data_dir, True


def setup_notion_board(values, search_config_path):
    """Create the Notion board, or refresh its views and colors. Returns True on success."""
    if not values.get("NOTION_TOKEN"):
        return True
    print()
    print("Notion board")
    if not values.get("NOTION_DATA_SOURCE_ID"):
        print("  In Notion, create an empty page called 'Job Search'.")
        print("  On that page open the ... menu, choose Connections and add job-agent.")
        input("  Press Enter when that is done.")
    environment = {
        **os.environ,
        **{name: value for name, value in values.items() if value},
        "SEARCH_CONFIG_PATH": str(search_config_path),
    }
    result = subprocess.run([sys.executable, "setup_notion.py"], env=environment, check=False)
    # setup_notion.py adds the ids of a new board to .env.
    for name, value in read_env().items():
        if name in NOTION_RESULT_NAMES:
            values[name] = value
    if result.returncode != 0:
        print("  The Notion board could not be set up. Check that the page is called")
        print("  exactly 'Job Search' and has the job-agent connection, then run the setup again.")
        return False
    return True


def sync_github_secrets(values, repo):
    """Store every value as a secret and remove secrets of skipped services."""
    print()
    print(f"Storing secrets in {repo}")
    listing = run(["gh", "secret", "list", "--repo", repo, "--json", "name", "--jq", ".[].name"])
    if listing.returncode != 0:
        print(f"  Could not read the secrets: {listing.stderr.strip()}")
        return False
    existing = set(listing.stdout.split())

    all_ok = True
    for name, value in values.items():
        if not value:
            continue
        result = run(["gh", "secret", "set", name, "--repo", repo], input_text=value)
        if result.returncode == 0:
            print(f"  set      {name}")
        else:
            print(f"  FAILED   {name}: {result.stderr.strip()}")
            all_ok = False

    result = run(
        ["gh", "secret", "set", "CANDIDATE_PROFILE", "--repo", repo],
        input_text=PROFILE_PATH.read_text(),
    )
    if result.returncode == 0:
        print("  set      CANDIDATE_PROFILE")
    else:
        print(f"  FAILED   CANDIDATE_PROFILE: {result.stderr.strip()}")
        all_ok = False

    managed_names = [field.name for service in SERVICES for field in service.fields]
    managed_names += NOTION_RESULT_NAMES
    for name in managed_names:
        if values.get(name) or name not in existing:
            continue
        result = run(["gh", "secret", "delete", name, "--repo", repo])
        if result.returncode == 0:
            print(f"  removed  {name}")
        else:
            print(f"  FAILED   {name}: {result.stderr.strip()}")
            all_ok = False
    return all_ok


def ensure_deploy_key(repo):
    """Give the daily run write access to the data repository. Returns True on success.

    A new key is only made if the secret or the key on GitHub is missing.
    Old job-agent keys are removed at the same time.
    """
    data_repo = f"{repo.split('/')[0]}/{DATA_REPO_NAME}"
    print()
    print("Deploy key for the daily run")
    secrets = run(["gh", "secret", "list", "--repo", repo, "--json", "name", "--jq", ".[].name"])
    listing = run(["gh", "repo", "deploy-key", "list", "--repo", data_repo, "--json", "id,title"])
    if secrets.returncode != 0 or listing.returncode != 0:
        print(f"  FAILED to read the keys, {(secrets.stderr or listing.stderr).strip()}")
        return False
    old_keys = [
        key for key in json.loads(listing.stdout or "[]")
        if key["title"].startswith(DEPLOY_KEY_TITLE)
    ]
    if DEPLOY_KEY_SECRET in secrets.stdout.split() and len(old_keys) == 1:
        print("  already set up")
        return True

    with tempfile.TemporaryDirectory() as key_dir:
        key_path = Path(key_dir) / "key"
        if shutil.which("ssh-keygen") is None:
            print("  FAILED, the program ssh-keygen is missing")
            return False
        result = run([
            "ssh-keygen", "-t", "ed25519", "-N", "", "-C", DEPLOY_KEY_TITLE,
            "-f", str(key_path), "-q",
        ])
        if result.returncode != 0:
            print(f"  FAILED to create a key, {result.stderr.strip()}")
            return False

        for key in old_keys:
            run(["gh", "repo", "deploy-key", "delete", str(key["id"]), "--repo", data_repo])
        if old_keys:
            print(f"  removed {len(old_keys)} old key(s)")

        result = run([
            "gh", "repo", "deploy-key", "add", f"{key_path}.pub", "--repo", data_repo,
            "--allow-write", "--title", f"{DEPLOY_KEY_TITLE} {date.today().isoformat()}",
        ])
        if result.returncode != 0:
            print(f"  FAILED to add the key, {result.stderr.strip()}")
            return False
        result = run(
            ["gh", "secret", "set", DEPLOY_KEY_SECRET, "--repo", repo],
            input_text=key_path.read_text(),
        )
        if result.returncode != 0:
            print(f"  FAILED to store the key, {result.stderr.strip()}")
            return False
    print("  new key created and stored")
    return True


def find_new_run(repo, started):
    """Id of the manual run started at about the given time, or None."""
    for _ in range(15):
        time.sleep(2)
        listing = run([
            "gh", "run", "list", "--repo", repo, "--workflow", WORKFLOW_FILE,
            "--event", "workflow_dispatch", "--limit", "1", "--json", "databaseId,createdAt",
        ])
        runs = json.loads(listing.stdout or "[]") if listing.returncode == 0 else []
        if runs and datetime.fromisoformat(runs[0]["createdAt"]) >= started - timedelta(minutes=1):
            return runs[0]["databaseId"]
    return None


def gh_api_json(path, method="GET", fields=()):
    """Call the GitHub API with gh. Returns (ok, parsed JSON or error text)."""
    command = ["gh", "api", "-X", method, path]
    for field in fields:
        command += ["-F", field]
    result = run(command)
    if result.returncode != 0:
        return False, (result.stderr or result.stdout).strip()
    try:
        return True, json.loads(result.stdout) if result.stdout.strip() else {}
    except json.JSONDecodeError:
        return False, result.stdout.strip()


def ensure_actions_enabled(repo):
    """Turn on GitHub Actions and every workflow of the repository if needed.

    GitHub switches the workflows of a fork off until someone enables them in
    the Actions tab, and scheduled runs do not start before that. Returns True
    when Actions and all workflows are on afterwards."""
    print()
    print("GitHub Actions")
    actions_url = f"https://github.com/{repo}/actions"
    ok, permissions = gh_api_json(f"repos/{repo}/actions/permissions")
    if ok and not permissions.get("enabled"):
        ok, error = gh_api_json(
            f"repos/{repo}/actions/permissions", "PUT", ["enabled=true"]
        )
        print("  turned on Actions for the repository" if ok else f"  FAILED   {error}")
    elif not ok:
        print(f"  FAILED   could not read the Actions settings, {permissions}")

    if ok:
        ok, data = gh_api_json(f"repos/{repo}/actions/workflows")
        if not ok:
            print(f"  FAILED   could not read the workflows, {data}")
    if ok:
        for workflow in data.get("workflows", []):
            if workflow.get("state") == "active":
                print(f"  active   {workflow['name']}")
                continue
            enabled, error = gh_api_json(
                f"repos/{repo}/actions/workflows/{workflow['id']}/enable", "PUT"
            )
            if enabled:
                print(f"  enabled  {workflow['name']} (was {workflow.get('state')})")
            else:
                print(f"  FAILED   {workflow['name']} ({workflow.get('state')}), {error}")
                ok = False

    if not ok:
        print(f"  Open {actions_url}, enable the workflows if GitHub asks for it,")
        print("  then run the setup again. Without this, the daily runs do not start.")
    return ok


def start_test_run(repo):
    """Start the daily workflow once and watch it."""
    print()
    answer = input("Start a run on GitHub now to check that everything works? [Y/n]: ")
    if answer.strip().lower() not in ("", "y", "yes"):
        return
    started = datetime.now(timezone.utc)
    result = run(["gh", "workflow", "run", WORKFLOW_FILE, "--repo", repo])
    if result.returncode != 0:
        print(f"  Could not start the run, {result.stderr.strip()}")
        print(f"  Open https://github.com/{repo}/actions and enable the workflows if")
        print("  GitHub asks for it, then run the setup again.")
        return
    run_id = find_new_run(repo, started)
    if run_id is None:
        print(f"  The run was started. Check it with gh run list --repo {repo} --limit 1")
        return
    print("  Watching the run, this takes a few minutes.")
    print("  Ctrl+C stops watching, the run on GitHub continues.")
    try:
        subprocess.run(
            ["gh", "run", "watch", str(run_id), "--repo", repo, "--exit-status"], check=False
        )
    except KeyboardInterrupt:
        print()


def main():
    repo = github_repo()
    data_dir, database_created = ensure_data_repo(repo)
    search_config_path = data_dir / SEARCH_CONFIG_NAME

    values = read_env()
    if is_complete(values):
        print("Found your existing settings. Pick only what you want to change.")
    else:
        for service in SERVICES:
            ask_service(service, values)
    if profile_status() == "missing":
        edit_profile()
    if not search_config_path.exists():
        edit_search_config(search_config_path)

    if not review(values, search_config_path):
        print("Nothing was saved.")
        return
    if not values.get("NOTION_TOKEN"):
        for name in NOTION_RESULT_NAMES:
            values[name] = ""
    write_env(values)
    print(f"Saved to {ENV_PATH}.")
    setup_notion_board(values, search_config_path)

    answer = input("Send the secrets and the data repository to GitHub now? [Y/n]: ")
    if answer.strip().lower() not in ("", "y", "yes"):
        print("GitHub was not changed. Run the setup again to send everything later.")
        return
    secrets_ok = sync_github_secrets(values, repo)
    data_ok = push_data_repo(data_dir, database_created)
    key_ok = ensure_deploy_key(repo)
    if not (secrets_ok and data_ok and key_ok):
        print()
        print("Something above failed. Fix it and run the setup again.")
        return
    print()
    print("GitHub is up to date.")
    if not ensure_actions_enabled(repo):
        return
    start_test_run(repo)
    print()
    print("From now on the search runs twice a day by itself.")


if __name__ == "__main__":
    main()
