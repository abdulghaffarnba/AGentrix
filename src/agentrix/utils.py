"""Small shared helpers: subprocess execution, text shaping and timestamps."""

from __future__ import annotations

import hashlib
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

_SLUG_STRIP = re.compile(r"[^a-z0-9]+")
# Noise that changes between identical failures: numbers, timings, hex ids, temp paths
_VOLATILE = re.compile(
    r"0x[0-9a-f]+|\b\d+(\.\d+)?(s|ms)?\b|/tmp/\S+|\.agentrix/worktrees/\S+",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CommandResult:
    """Exit code and merged stdout/stderr of one command."""

    returncode: int
    output: str
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        """True when the command exited 0 within its timeout."""
        return self.returncode == 0 and not self.timed_out


def run_command(cmd: Sequence[str], cwd: Path, timeout_s: int) -> CommandResult:
    """Run argv without a shell and capture merged output."""
    try:
        proc = subprocess.run(
            list(cmd),
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        partial = exc.output if isinstance(exc.output, str) else ""
        return CommandResult(124, partial, timed_out=True)
    except FileNotFoundError as exc:
        return CommandResult(127, f"Command not found: {exc.filename}")
    return CommandResult(proc.returncode, proc.stdout or "")


def run_shell(command: str, cwd: Path, timeout_s: int) -> CommandResult:
    """Run a trusted shell command from loop.toml (may use &&, cd, pipes)."""
    return run_command(["bash", "-lc", command], cwd, timeout_s)


def slugify(text: str, max_len: int = 40) -> str:
    """Turn free text into a short, git-safe branch fragment."""
    slug = _SLUG_STRIP.sub("-", text.lower()).strip("-")
    return slug[:max_len].rstrip("-") or "task"


def tail(text: str, lines: int = 40) -> str:
    """Return the last N lines of text."""
    return "\n".join(text.rstrip().splitlines()[-lines:])


def clip(text: str, max_chars: int) -> str:
    """Shorten text to max_chars, keeping the start and end, which carry most signal."""
    if len(text) <= max_chars:
        return text
    keep = max(max_chars - 60, 0) // 2
    return f"{text[:keep]}\n\n[... {len(text) - 2 * keep} characters clipped ...]\n\n{text[-keep:]}"


def fingerprint(text: str) -> str:
    """Stable hash of a failure, so the same error with different noise is recognised."""
    normalised = _VOLATILE.sub("#", tail(text, 40).lower())
    return hashlib.sha1(normalised.encode()).hexdigest()[:12]


def utc_now() -> str:
    """Human-readable UTC timestamp for logs and reports."""
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")


def utc_stamp() -> str:
    """Compact UTC timestamp for branch and folder names."""
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S")


def today() -> str:
    """Today's UTC date as YYYY-MM-DD."""
    return datetime.now(UTC).strftime("%Y-%m-%d")
