"""Imports labelled GitHub issues as loop tasks, using the GitHub CLI (gh)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .state import add_tasks, read_tasks
from .utils import run_command

ISSUE_FIELDS = "number,title,body,url,labels"
# Issue labels that become task tags
LABEL_TAGS = {"bug": "[bug]", "quick": "[quick]", "good first issue": "[quick]"}
_WHITESPACE = re.compile(r"\s+")


class IssueImportError(RuntimeError):
    """Raised when gh is missing, not signed in, or returns something unexpected."""


@dataclass(frozen=True)
class Issue:
    """The parts of a GitHub issue a task needs."""

    number: int
    title: str
    body: str
    url: str
    labels: tuple[str, ...]


def fetch_issues(cwd: Path, label: str, limit: int, repo: str | None = None) -> list[Issue]:
    """Open issues with the label, newest first, via `gh issue list`."""
    cmd = [
        "gh",
        "issue",
        "list",
        "--state",
        "open",
        "--label",
        label,
        "--limit",
        str(limit),
        "--json",
        ISSUE_FIELDS,
    ]
    if repo:
        cmd += ["--repo", repo]
    result = run_command(cmd, cwd, timeout_s=60)
    if result.returncode == 127:
        raise IssueImportError("The GitHub CLI (gh) is not installed: https://cli.github.com")
    if not result.ok:
        raise IssueImportError(f"gh issue list failed: {result.output.strip()[:300]}")
    try:
        raw = json.loads(result.output)
    except json.JSONDecodeError as exc:
        raise IssueImportError(f"gh returned unexpected output: {result.output[:200]}") from exc
    return [
        Issue(
            number=int(item["number"]),
            title=_WHITESPACE.sub(" ", str(item.get("title", ""))).strip(),
            body=str(item.get("body") or ""),
            url=str(item.get("url", "")),
            labels=tuple(str(lb.get("name", "")).lower() for lb in item.get("labels", [])),
        )
        for item in raw
    ]


def issue_to_task(issue: Issue) -> str:
    """Task line text: tags from labels, the title, and an issue reference."""
    tags = sorted({tag for label, tag in LABEL_TAGS.items() if label in issue.labels})
    prefix = " ".join(tags) + " " if tags else ""
    return f"{prefix}{issue.title} (issue #{issue.number})"


def write_issue_file(issues_dir: Path, issue: Issue) -> Path:
    """Save the issue text where the pipeline reads it as task context."""
    issues_dir.mkdir(parents=True, exist_ok=True)
    path = issues_dir / f"{issue.number}.md"
    path.write_text(
        f"# {issue.title}\n\n{issue.url}\n\n{issue.body.strip() or '(no description)'}\n",
        encoding="utf-8",
    )
    return path


def import_issues(tasks_file: Path, issues_dir: Path, issues: list[Issue]) -> tuple[int, int]:
    """Queue issues not already in tasks.md. Returns (added, already queued)."""
    queued = {t.issue_number for t in read_tasks(tasks_file)}
    fresh = [i for i in issues if i.number not in queued]
    for issue in fresh:
        write_issue_file(issues_dir, issue)
    added = add_tasks(tasks_file, [issue_to_task(i) for i in fresh], "GitHub issues")
    return added, len(issues) - len(fresh)
