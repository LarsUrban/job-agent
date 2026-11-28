import json
import subprocess

import setup_wizard

REPO = "someone/job-agent"


def fake_github(monkeypatch, permissions, workflows, failing=()):
    """Answers gh api calls from the given state. Paths in failing return an
    error. Returns the list of calls that changed something."""
    changes = []

    def fake_run(command, input_text=None):
        method, path = command[3], command[4]
        if path in failing:
            return subprocess.CompletedProcess(command, 1, "", "HTTP 403: Forbidden")
        if method == "PUT":
            changes.append(path)
            return subprocess.CompletedProcess(command, 0, "", "")
        if path.endswith("/actions/permissions"):
            return subprocess.CompletedProcess(command, 0, json.dumps(permissions), "")
        return subprocess.CompletedProcess(command, 0, json.dumps({"workflows": workflows}), "")

    monkeypatch.setattr(setup_wizard, "run", fake_run)
    return changes


def test_everything_active_changes_nothing(monkeypatch):
    changes = fake_github(
        monkeypatch, {"enabled": True}, [{"id": 1, "name": "Daily job search", "state": "active"}]
    )
    assert setup_wizard.ensure_actions_enabled(REPO)
    assert changes == []


def test_fork_gets_actions_and_workflow_enabled(monkeypatch, capsys):
    changes = fake_github(
        monkeypatch,
        {"enabled": False},
        [{"id": 7, "name": "Daily job search", "state": "disabled_fork"}],
    )
    assert setup_wizard.ensure_actions_enabled(REPO)
    assert changes == [
        f"repos/{REPO}/actions/permissions",
        f"repos/{REPO}/actions/workflows/7/enable",
    ]
    assert "was disabled_fork" in capsys.readouterr().out


def test_failure_shows_actions_link(monkeypatch, capsys):
    fake_github(
        monkeypatch,
        {"enabled": True},
        [{"id": 7, "name": "Daily job search", "state": "disabled_fork"}],
        failing=(f"repos/{REPO}/actions/workflows/7/enable",),
    )
    assert not setup_wizard.ensure_actions_enabled(REPO)
    output = capsys.readouterr().out
    assert "FAILED" in output
    assert f"https://github.com/{REPO}/actions" in output
