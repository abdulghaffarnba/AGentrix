"""Task queue (tasks.md) and handoff log (PROGRESS.md): the loop's memory on disk."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from .utils import utc_now

PROGRESS_HEADER = """# Progress

Handoff log for humans and agents. Newest entries at the bottom.

## Where we are
{state}

## Next
Open tasks live in `.agentrix/tasks.md`. Engineering bar: `docs/ENGINEERING_STANDARDS.md`.

## Log
"""


class TaskStatus(str, Enum):
    """Checkbox mark used for each task state in tasks.md."""

    PENDING = " "
    DONE = "x"
    STUCK = "?"
    BLOCKED = "!"


_TASK_LINE = re.compile(r"^- \[(?P<mark>[ x?!])\] (?P<text>.+?)\s*$")
QUICK_TAG = "[quick]"


@dataclass(frozen=True)
class Task:
    """One task line from tasks.md."""

    line_no: int
    text: str
    status: TaskStatus

    @property
    def quick(self) -> bool:
        """Tasks tagged [quick] skip planning to save cost."""
        return self.text.lower().startswith(QUICK_TAG)

    @property
    def description(self) -> str:
        """Task text without the [quick] tag."""
        return self.text[len(QUICK_TAG) :].strip() if self.quick else self.text


def read_tasks(tasks_file: Path) -> list[Task]:
    """Parse every checkbox task in the queue file."""
    if not tasks_file.is_file():
        return []
    tasks: list[Task] = []
    for line_no, line in enumerate(tasks_file.read_text(encoding="utf-8").splitlines()):
        match = _TASK_LINE.match(line)
        if match:
            tasks.append(Task(line_no, match["text"], TaskStatus(match["mark"])))
    return tasks


def next_pending(tasks_file: Path) -> Task | None:
    """Return the first pending task, or None."""
    return next((t for t in read_tasks(tasks_file) if t.status is TaskStatus.PENDING), None)


def set_status(tasks_file: Path, task: Task, status: TaskStatus) -> None:
    """Update a task's mark, re-reading the file so concurrent human edits survive."""
    lines = tasks_file.read_text(encoding="utf-8").splitlines()
    target = _locate(lines, task)
    if target is None:
        raise LookupError(f"Task no longer in {tasks_file.name}: {task.text}")
    lines[target] = f"- [{status.value}] {task.text}"
    tasks_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def add_tasks(tasks_file: Path, texts: list[str], source: str) -> int:
    """Append new pending tasks, skipping any already queued. Returns how many were added."""
    existing = {t.text.strip().lower() for t in read_tasks(tasks_file)}
    fresh = [t for t in texts if t.strip().lower() not in existing]
    if not fresh:
        return 0
    tasks_file.parent.mkdir(parents=True, exist_ok=True)
    if not tasks_file.exists():
        tasks_file.write_text("# Loop task queue\n", encoding="utf-8")
    block = f"\n# From {source} ({utc_now()})\n" + "".join(f"- [ ] {t}\n" for t in fresh)
    with tasks_file.open("a", encoding="utf-8") as handle:
        handle.write(block)
    return len(fresh)


def _locate(lines: list[str], task: Task) -> int | None:
    def matches(line: str) -> bool:
        m = _TASK_LINE.match(line)
        return bool(m and m["text"] == task.text)

    if task.line_no < len(lines) and matches(lines[task.line_no]):
        return task.line_no
    return next((i for i, line in enumerate(lines) if matches(line)), None)


def init_progress(progress_file: Path, state: str) -> None:
    """Create PROGRESS.md with a 'Where we are' summary, if it does not exist."""
    if progress_file.exists():
        return
    progress_file.parent.mkdir(parents=True, exist_ok=True)
    progress_file.write_text(
        PROGRESS_HEADER.format(state=state.strip() or "Not assessed yet."),
        encoding="utf-8",
    )


def append_progress(progress_file: Path, outcome: str, title: str, detail: str) -> None:
    """Append one log entry with an indented detail block."""
    init_progress(progress_file, "")
    entry = f"\n### {utc_now()} {outcome}: {title}\n"
    if detail.strip():
        entry += detail.strip() + "\n"
    with progress_file.open("a", encoding="utf-8") as handle:
        handle.write(entry)
