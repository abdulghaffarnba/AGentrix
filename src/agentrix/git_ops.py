"""Git operations. Every task runs in its own worktree so your checkout is never touched."""

from __future__ import annotations

import subprocess
from pathlib import Path


class GitError(RuntimeError):
    """Raised when a git or gh command fails."""


def git(args: list[str], cwd: Path) -> str:
    """Run a git command and return stdout, raising GitError on failure."""
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def branch_exists(repo: Path, branch: str) -> bool:
    """True if a local branch with this name exists."""
    proc = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"],
        cwd=repo,
        capture_output=True,
        check=False,
    )
    return proc.returncode == 0


def unique_branch(repo: Path, branch: str) -> str:
    """The branch name, suffixed -2, -3 ... if it is already taken."""
    candidate, n = branch, 1
    while branch_exists(repo, candidate):
        n += 1
        candidate = f"{branch}-{n}"
    return candidate


def create_worktree(repo: Path, path: Path, branch: str, base: str) -> None:
    """Create a new branch from base, checked out in its own worktree."""
    path.parent.mkdir(parents=True, exist_ok=True)
    git(["worktree", "add", "-q", "-b", branch, str(path), base], repo)


def remove_worktree(repo: Path, path: Path, branch: str, delete_branch: bool) -> None:
    """Remove a worktree, optionally deleting its branch too."""
    git(["worktree", "remove", "--force", str(path)], repo)
    if delete_branch:
        git(["branch", "-D", branch], repo)


def changed_files(cwd: Path, base: str) -> list[str]:
    """Files changed versus base, including new untracked files."""
    git(["add", "-A"], cwd)
    return [
        line for line in git(["diff", "--cached", "--name-only", base], cwd).splitlines() if line
    ]


def diff_line_count(cwd: Path, base: str) -> int:
    """Added plus deleted lines versus base (binary files ignored)."""
    git(["add", "-A"], cwd)
    total = 0
    for line in git(["diff", "--cached", "--numstat", base], cwd).splitlines():
        added, deleted, _ = line.split("\t", 2)
        if added.isdigit() and deleted.isdigit():
            total += int(added) + int(deleted)
    return total


def diff_text(cwd: Path, base: str) -> str:
    """Full unified diff versus base."""
    git(["add", "-A"], cwd)
    return git(["diff", "--cached", base], cwd)


def commit(cwd: Path, subject: str, body: str = "", trailer: str = "") -> str:
    """Commit everything in the worktree and return the short SHA."""
    git(["add", "-A"], cwd)
    args = ["commit", "--no-verify", "-q", "--allow-empty", "-m", subject]
    for paragraph in (body.strip(), trailer.strip()):
        if paragraph:
            args += ["-m", paragraph]
    git(args, cwd)
    return git(["rev-parse", "--short", "HEAD"], cwd).strip()


def branches_matching(repo: Path, pattern: str) -> list[str]:
    """Local branch names matching a glob, e.g. 'agx/bootstrap-*'."""
    out = git(["branch", "--list", pattern, "--format=%(refname:short)"], repo)
    return [line.strip() for line in out.splitlines() if line.strip()]


def working_changes(cwd: Path, base: str) -> list[str]:
    """Files changed versus base in a human's checkout, without touching the index."""
    changed = git(["diff", "--name-only", base], cwd).splitlines()
    untracked = git(["ls-files", "--others", "--exclude-standard"], cwd).splitlines()
    return sorted({f for f in changed + untracked if f})


def tracked_files(cwd: Path) -> list[str]:
    """All files tracked by git."""
    return [line for line in git(["ls-files"], cwd).splitlines() if line]


def push_and_open_pr(cwd: Path, branch: str, base: str, title: str, body: str) -> str:
    """Push the branch and open a draft PR with gh. Returns the PR URL."""
    git(["push", "-u", "origin", branch], cwd)
    proc = subprocess.run(
        [
            "gh",
            "pr",
            "create",
            "--draft",
            "--base",
            base,
            "--head",
            branch,
            "--title",
            title,
            "--body",
            body,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise GitError(f"gh pr create failed: {proc.stderr.strip()}")
    return proc.stdout.strip()
