"""Tests for importing GitHub issues as loop tasks, with a fake gh on PATH."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from conftest import ROOT

from agentrix.issues import Issue, IssueImportError, fetch_issues, import_issues, issue_to_task
from agentrix.state import read_tasks

ISSUES = [
    {
        "number": 12,
        "title": "Crash on  empty feed",
        "body": "Steps...",
        "url": "https://x/12",
        "labels": [{"name": "agentrix"}, {"name": "bug"}],
    },
    {
        "number": 15,
        "title": "Add CSV export",
        "body": "",
        "url": "https://x/15",
        "labels": [{"name": "agentrix"}],
    },
]


@pytest.fixture
def fake_gh(tmp_path, monkeypatch):
    """Put a gh stub on PATH that prints ISSUES and records its arguments."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    args_file = tmp_path / "gh_args.txt"
    script = bin_dir / "gh"
    script.write_text(
        f"#!{sys.executable}\nimport json, sys\n"
        f"open({str(args_file)!r}, 'w').write(' '.join(sys.argv[1:]))\n"
        f"print(json.dumps({ISSUES!r}))\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return args_file


def test_issue_to_task_maps_labels():
    """Labels become tags; the issue number is referenced."""
    issue = Issue(3, "Fix it", "", "", ("bug", "good first issue"))
    assert issue_to_task(issue) == "[bug] [quick] Fix it (issue #3)"
    assert issue_to_task(Issue(4, "Plain", "", "", ())) == "Plain (issue #4)"


def test_fetch_and_import_dedupes(repo, fake_gh):
    """Issues are fetched with the right gh arguments, saved as context, and queued once."""
    issues = fetch_issues(repo, "agentrix", 30, "me/repo")
    assert "--label agentrix" in fake_gh.read_text() and "--repo me/repo" in fake_gh.read_text()
    assert issues[0].title == "Crash on empty feed"

    tasks = repo / ".agentrix" / "tasks.md"
    issues_dir = repo / ".agentrix" / "issues"
    assert import_issues(tasks, issues_dir, issues) == (2, 0)
    assert import_issues(tasks, issues_dir, issues) == (0, 2)
    texts = [t.text for t in read_tasks(tasks)]
    assert "[bug] Crash on empty feed (issue #12)" in texts
    assert "Steps..." in (issues_dir / "12.md").read_text()


def test_missing_gh_is_reported(repo, monkeypatch, tmp_path):
    """A clear error when gh is not installed."""
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    with pytest.raises(IssueImportError, match="not installed"):
        fetch_issues(repo, "agentrix", 5)


def test_cli_import_issues(repo, fake_gh):
    """`agentrix import-issues` queues issues end to end."""
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "AGENTRIX_NO_BANNER": "1"}
    run = subprocess.run(
        [sys.executable, "-m", "agentrix", "import-issues", "--label", "agentrix"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    assert "2 queued" in run.stdout
