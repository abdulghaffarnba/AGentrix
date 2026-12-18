"""Commands from the office to running agents, and notes for an agent's next prompt.

The office server drops a small JSON file per command; the agent runner picks it up while the
agent runs. Headless agents cannot read messages mid-run, so a note either waits for that
role's next prompt or, with retry, restarts the agent with the note added.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .events import OfficePaths

COMMANDS = ("pause", "resume", "stop", "retry", "note")
MAX_NOTE_CHARS = 2000
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
NOTE_HEADER = "\n\nNote from the user (sent from the AGentrix office). Follow it:\n"


@dataclass(frozen=True)
class Command:
    """One control command for one agent."""

    action: str
    note: str = ""


def safe_name(text: str) -> str:
    """File-safe form of an agent id or role."""
    return _UNSAFE.sub("_", text)[:120] or "agent"


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


class ControlBox:
    """File-based mailbox between the office server and the agent runner."""

    def __init__(self, paths: OfficePaths) -> None:
        self.paths = paths

    def send(self, agent_id: str, action: str, note: str = "") -> None:
        """Queue a command for a running agent (office side)."""
        if action not in COMMANDS:
            raise ValueError(f"Unknown command: {action}")
        payload = json.dumps({"action": action, "note": note[:MAX_NOTE_CHARS]})
        _write_atomic(self.paths.control / f"{safe_name(agent_id)}.json", payload)

    def take(self, agent_id: str) -> Command | None:
        """Pop the pending command for an agent, if any (runner side)."""
        path = self.paths.control / f"{safe_name(agent_id)}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            path.unlink()
        except (OSError, ValueError):
            return None
        action = str(data.get("action", ""))
        if action not in COMMANDS:
            return None
        return Command(action, str(data.get("note", ""))[:MAX_NOTE_CHARS])

    def add_note(self, role: str, text: str) -> None:
        """Keep a note for the next prompt this role receives."""
        text = text.strip()[:MAX_NOTE_CHARS]
        if not text:
            return
        path = self.paths.notes / f"{safe_name(role)}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"- {text}\n")

    def take_notes(self, role: str) -> str:
        """Pop the notes waiting for this role, or ''."""
        path = self.paths.notes / f"{safe_name(role)}.md"
        try:
            text = path.read_text(encoding="utf-8")
            path.unlink()
        except OSError:
            return ""
        return text.strip()

    def clear(self) -> None:
        """Drop pending commands, at the start of an office session."""
        for path in self.paths.control.glob("*.json"):
            path.unlink(missing_ok=True)
