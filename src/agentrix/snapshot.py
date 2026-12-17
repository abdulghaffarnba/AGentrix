"""A throwaway copy of a change, so standalone commands never touch your checkout.

The copy is a detached git worktree at the branch or commit under review. With no ref,
it starts from HEAD and takes over your uncommitted and untracked changes, so Codex output
that was never committed can still be reviewed or verified.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import git_ops
from .utils import slugify, utc_stamp


@dataclass(frozen=True)
class Change:
    """What a standalone command looks at: a worktree, its base commit, files and diff."""

    worktree: Path
    base: str
    label: str
    files: tuple[str, ...]
    diff: str
    commits: tuple[str, ...]

    @property
    def empty(self) -> bool:
        """True when there is nothing to look at."""
        return not self.files


def merge_base(repo: Path, base: str, ref: str) -> str:
    """Commit where ref split from base, so only the change itself is reviewed."""
    return git_ops.git(["merge-base", base, ref], repo).strip()


def local_changes(repo: Path) -> list[str]:
    """Tracked files changed since HEAD plus untracked files, without touching the index."""
    changed = git_ops.git(["diff", "--name-only", "HEAD"], repo).splitlines()
    untracked = git_ops.git(["ls-files", "--others", "--exclude-standard"], repo).splitlines()
    return sorted({f for f in changed + untracked if f})


def overlay(repo: Path, worktree: Path, files: list[str]) -> None:
    """Copy local edits into the worktree; files deleted locally are deleted there too."""
    for rel in files:
        source, target = repo / rel, worktree / rel
        if source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        elif target.is_file():
            target.unlink()


def commit_subjects(repo: Path, base: str, ref: str) -> tuple[str, ...]:
    """Subjects of the commits on ref since base, oldest first."""
    out = git_ops.git(["log", "--reverse", "--format=%s", f"{base}..{ref}"], repo)
    return tuple(line for line in out.splitlines() if line.strip())


@contextmanager
def change_snapshot(
    repo: Path, worktree_dir: Path, base: str, ref: str | None = None
) -> Iterator[Change]:
    """Yield the change between base and ref (default: your working tree) in a temp worktree."""
    head = ref or "HEAD"
    start = merge_base(repo, base, head)
    label = ref or "working tree"
    path = worktree_dir / f"check-{slugify(label, 30)}-{utc_stamp()}"
    path.parent.mkdir(parents=True, exist_ok=True)
    git_ops.git(["worktree", "add", "-q", "--detach", str(path), head], repo)
    try:
        if ref is None:
            overlay(repo, path, local_changes(repo))
        files = git_ops.changed_files(path, start)
        yield Change(
            worktree=path,
            base=start,
            label=label,
            files=tuple(files),
            diff=git_ops.diff_text(path, start) if files else "",
            commits=commit_subjects(repo, start, head),
        )
    finally:
        git_ops.git(["worktree", "remove", "--force", str(path)], repo)
