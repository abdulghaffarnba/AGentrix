"""Deterministic verification commands. An agent's own claim of success is never enough."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .utils import run_shell, tail

# Exit codes and messages that mean "tool not installed" rather than "found problems"
_MISSING_TOOL_CODES = {127}
_MISSING_TOOL_HINTS = (
    "command not found",
    "No such file or directory",
    "Failed to spawn",
)


@dataclass(frozen=True)
class CheckReport:
    """Result of a check chain: passed, or the first failing command and its output."""

    passed: bool
    failed_command: str = ""
    output_tail: str = ""


def run_checks(commands: Sequence[str], cwd: Path, timeout_s: int) -> CheckReport:
    """Run commands in order and stop at the first failure."""
    for command in commands:
        result = run_shell(command, cwd, timeout_s)
        if not result.ok:
            reason = "timed out" if result.timed_out else f"exit {result.returncode}"
            return CheckReport(False, command, f"[{reason}]\n{tail(result.output, 40)}")
    return CheckReport(True)


def run_scanners(commands: Sequence[str], cwd: Path, timeout_s: int) -> str:
    """Run every scanner and summarise results as markdown. Missing tools are skipped."""
    sections: list[str] = []
    for command in commands:
        result = run_shell(command, cwd, timeout_s)
        missing = result.returncode in _MISSING_TOOL_CODES or (
            not result.ok and any(h in result.output[:400] for h in _MISSING_TOOL_HINTS)
        )
        if missing:
            sections.append(f"### `{command}`\nSkipped: tool not available.")
            continue
        status = (
            "clean"
            if result.ok
            else ("timed out" if result.timed_out else f"exit {result.returncode}")
        )
        sections.append(f"### `{command}` ({status})\n```\n{tail(result.output, 30)}\n```")
    return "\n\n".join(sections) or "No scanners configured."
