"""Event log the office reads: one JSON object per line, written only while the office is open.

The office is optional. When no office server is running, emit() returns after one stat call,
nothing is written, and agents run exactly as without it. No event costs model tokens.
"""

from __future__ import annotations

import itertools
import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Rough characters-per-token ratio for the office's token estimate (shown with a ~)
CHARS_PER_TOKEN = 4
SUMMARY_CHARS = 1200


@dataclass(frozen=True)
class OfficePaths:
    """Files under .agentrix/office shared by the CLI and the office server."""

    root: Path

    @property
    def server(self) -> Path:
        """Written by a running office server: pid, port and access token."""
        return self.root / "server.json"

    @property
    def events(self) -> Path:
        """Append-only event log for the current office session."""
        return self.root / "events.jsonl"

    @property
    def control(self) -> Path:
        """Pending commands for running agents, one file per agent."""
        return self.root / "control"

    @property
    def notes(self) -> Path:
        """Notes waiting to be added to a role's next prompt."""
        return self.root / "notes"

    @classmethod
    def for_repo(cls, repo_root: Path) -> OfficePaths:
        """Office files of the project at repo_root."""
        return cls(repo_root / ".agentrix" / "office")


def pid_alive(pid: int) -> bool:
    """True when a process with this id exists (always True where that cannot be checked)."""
    if os.name != "posix":
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_server(paths: OfficePaths) -> dict[str, Any] | None:
    """The running office server's details, or None when no office is open."""
    try:
        info = json.loads(paths.server.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict) or not pid_alive(int(info.get("pid", 0))):
        return None
    return info


def estimate_tokens(chars: int) -> int:
    """Approximate tokens for a number of characters."""
    return max(chars // CHARS_PER_TOKEN, 0)


class EventLog:
    """Writes office events, but only while an office server is running for this repo."""

    def __init__(self, paths: OfficePaths) -> None:
        self.paths = paths
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._run = f"{os.getpid()}-{int(time.time())}"

    @property
    def live(self) -> bool:
        """True while the office is open; checked on every event so it can open mid-run."""
        return self.paths.server.is_file() and read_server(self.paths) is not None

    def new_agent_id(self, label: str) -> str:
        """Unique id for one agent run, used by the office to address controls."""
        return f"{self._run}-{next(self._ids)}-{label}"

    def emit(self, kind: str, **fields: Any) -> None:
        """Append one event when the office is open; never raises."""
        if not self.live:
            return
        record = {"t": round(time.time(), 3), "type": kind, "run": self._run, **fields}
        line = json.dumps(record, ensure_ascii=False, default=str)
        try:
            with self._lock, self.paths.events.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            return


def model_of(command: tuple[str, ...]) -> str:
    """Model named in a role command (--model or -m), else the CLI name."""
    for flag in ("--model", "-m"):
        if flag in command:
            index = command.index(flag)
            if index + 1 < len(command):
                return command[index + 1]
    return command[0] if command else ""
