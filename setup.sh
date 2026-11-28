#!/usr/bin/env bash
# Entry point of the setup. Explains what is needed, checks the required
# programs and then starts the interactive setup assistant.
set -euo pipefail
cd "$(dirname "$0")"

bold() { printf '\033[1m%s\033[0m\n' "$1"; }
red() { printf '\033[31m%s\033[0m\n' "$1"; }
green() { printf '\033[32m%s\033[0m\n' "$1"; }

install_hint() {
    local tool="$1" system
    system=$(uname -s)
    case "$tool" in
        git)
            if [ "$system" = Darwin ]; then
                echo "xcode-select --install"
            else
                echo "sudo apt install git"
            fi
            ;;
        gh)
            if [ "$system" = Darwin ]; then
                echo "brew install gh   (Homebrew itself: https://brew.sh)"
            else
                echo "see https://github.com/cli/cli/blob/trunk/docs/install_linux.md"
            fi
            ;;
        uv)
            echo "curl -LsSf https://astral.sh/uv/install.sh | sh   (then open a new terminal)"
            ;;
        ssh-keygen)
            if [ "$system" = Darwin ]; then
                echo "it comes with macOS, please check your installation"
            else
                echo "sudo apt install openssh-client"
            fi
            ;;
    esac
}

bold "Welcome to the job-agent setup"
cat <<'EOF'

This setup asks for everything step by step and checks each key right away.
You can run it again at any time to change single values.

Programs on this computer
  git          version control
  gh           GitHub command line tool
  uv           runs the Python code (installs Python by itself)
  ssh-keygen   creates the key that lets the daily run save its results

Accounts
  GitHub                required   stores the code and runs it twice a day
  Exa                   required   web search for job postings
  Anthropic Console     required   the AI model that reads and rates the jobs
  Notion                optional   job board
  Resend                optional   daily email
  LinkedIn job alerts   optional   reads the alert emails from your Gmail inbox

EOF

bold "Checking programs"
missing=0
for tool in git gh uv ssh-keygen; do
    if command -v "$tool" >/dev/null; then
        green "  found    $tool"
    else
        red "  missing  $tool"
        echo "           install with: $(install_hint "$tool")"
        missing=1
    fi
done

if [ "$missing" -eq 1 ]; then
    echo
    red "Please install the missing programs and run ./setup.sh again."
    exit 1
fi

echo
bold "Checking GitHub login"
if gh auth status >/dev/null 2>&1; then
    green "  logged in as $(gh api user --jq .login)"
else
    red "  not logged in"
    echo "  Run: gh auth login"
    echo "  Choose GitHub.com, HTTPS and Login with a web browser, then run ./setup.sh again."
    exit 1
fi

echo
bold "Installing the Python packages"
uv sync --quiet
green "  done"

exec uv run setup_wizard.py
