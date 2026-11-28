#!/usr/bin/env bash
# One-time setup for job-agent. Run it from inside your copy of the repository.
set -euo pipefail

say() { printf '\n\033[1m%s\033[0m\n' "$1"; }
fail() { printf '\n\033[31m%s\033[0m\n' "$1"; exit 1; }

ask() {
    local prompt="$1" value
    read -rp "$prompt" value
    printf '%s' "$value"
}

ask_secret() {
    local prompt="$1" value
    read -rsp "$prompt" value
    echo >&2
    printf '%s' "$value"
}

# 1. Tools
say "Checking tools"
for tool in git gh uv; do
    command -v "$tool" >/dev/null || fail "$tool is missing. See the README for how to install it."
done
gh auth status >/dev/null 2>&1 || gh auth login
uv sync

OWNER=$(gh api user --jq .login)
USER_ID=$(gh api user --jq .id)
NOREPLY_EMAIL="$USER_ID+$OWNER@users.noreply.github.com"
REPO=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
DATA_REPO="$OWNER/job-agent-data"
DATA_DIR="$(cd .. && pwd)/job-agent-data"

# 2. Keys
if [ -f .env ]; then
    say "Found an existing .env file, keeping it."
else
    say "API keys (input stays hidden, just paste and press Enter)"
    EXA_API_KEY=$(ask_secret "Exa API key: ")
    ANTHROPIC_API_KEY=$(ask_secret "Anthropic API key: ")
    RESEND_API_KEY=$(ask_secret "Resend API key (Enter to skip email): ")
    NOTIFY_EMAIL=""
    if [ -n "$RESEND_API_KEY" ]; then
        NOTIFY_EMAIL=$(ask "Email address you signed up to Resend with: " | tr '[:upper:]' '[:lower:]')
    fi
    NOTION_TOKEN=$(ask_secret "Notion token (Enter to skip Notion): ")
    {
        echo "EXA_API_KEY=$EXA_API_KEY"
        echo "ANTHROPIC_API_KEY=$ANTHROPIC_API_KEY"
        [ -n "$RESEND_API_KEY" ] && echo "RESEND_API_KEY=$RESEND_API_KEY"
        [ -n "$NOTIFY_EMAIL" ] && echo "NOTIFY_EMAIL=$NOTIFY_EMAIL"
        [ -n "$NOTION_TOKEN" ] && echo "NOTION_TOKEN=$NOTION_TOKEN"
        true
    } > .env
    chmod 600 .env
fi

# 3. Profile
if [ ! -f candidate_profile.md ]; then
    say "Creating your candidate profile"
    cp candidate_profile.example.md candidate_profile.md
    echo "The profile opens in an editor now. Replace the example with your own background and preferences, save and close."
    read -rp "Press Enter to open the editor."
    "${EDITOR:-nano}" candidate_profile.md
fi

# 4. Private data repository
say "Private data repository"
if ! gh repo view "$DATA_REPO" >/dev/null 2>&1; then
    gh repo create "$DATA_REPO" --private --description "Private job database for job-agent"
fi
if [ ! -d "$DATA_DIR/.git" ]; then
    gh repo clone "$DATA_REPO" "$DATA_DIR"
fi
git -C "$DATA_DIR" config user.name "$OWNER"
git -C "$DATA_DIR" config user.email "$NOREPLY_EMAIL"
JOB_DB_PATH="$DATA_DIR/jobs.db" uv run python -c "from job_store import init_db; init_db()"

# 5. Search settings, kept in the private data repository
SEARCH_CONFIG="$DATA_DIR/search_config.toml"
if [ ! -f "$SEARCH_CONFIG" ]; then
    say "Creating your search settings"
    cp search_config.example.toml "$SEARCH_CONFIG"
    echo "The search settings open in an editor now. Set up your tracks with their"
    echo "search texts, the countries you accept and the score thresholds, save and close."
    read -rp "Press Enter to open the editor."
    "${EDITOR:-nano}" "$SEARCH_CONFIG"
fi
until SEARCH_CONFIG_PATH="$SEARCH_CONFIG" uv run search_config.py >/dev/null; do
    echo "The search settings above have a problem. Fix it in the editor, save and close."
    read -rp "Press Enter to open the editor."
    "${EDITOR:-nano}" "$SEARCH_CONFIG"
done

git -C "$DATA_DIR" add jobs.db search_config.toml
if ! git -C "$DATA_DIR" diff --cached --quiet; then
    git -C "$DATA_DIR" commit -m "Initial job database and search settings"
    git -C "$DATA_DIR" push -u origin HEAD:main
fi

# 6. Notion
if grep -q '^NOTION_TOKEN=' .env; then
    if ! grep -q '^NOTION_DATA_SOURCE_ID=' .env; then
        say "Notion"
        echo "In Notion, create an empty page called 'Job Search'."
        echo "On that page open the ... menu, choose Connections and add your job-agent connection."
        read -rp "Press Enter when that is done."
    fi
    uv run --env-file .env setup_notion.py
fi

# 7. Deploy key so GitHub Actions can save the database
say "Deploy key"
KEY_DIR=$(mktemp -d)
ssh-keygen -t ed25519 -N "" -C "job-agent-actions" -f "$KEY_DIR/key" -q
gh repo deploy-key add "$KEY_DIR/key.pub" --repo "$DATA_REPO" --allow-write --title "job-agent-actions $(date +%Y-%m-%d)"
gh secret set DATA_REPO_DEPLOY_KEY --repo "$REPO" < "$KEY_DIR/key"
rm -rf "$KEY_DIR"

# 8. Secrets for the daily run
say "GitHub secrets"
gh secret set -f .env --repo "$REPO"
gh secret set CANDIDATE_PROFILE --repo "$REPO" < candidate_profile.md

# 9. Start
say "Starting a first run on GitHub"
gh workflow enable daily.yml --repo "$REPO" >/dev/null 2>&1 || true
gh workflow run daily.yml --repo "$REPO"
echo "Check it with: gh run list --limit 1"
echo "From now on it runs every morning by itself."
