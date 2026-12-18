"""Run one agent process while listening for office commands: pause, resume, stop and retry.

Used only while the office is open. On POSIX the agent runs in its own process group, so
pausing and stopping reach the CLI and anything it started. Pausing is POSIX-only; time
spent paused does not count towards the timeout.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .control import Command, ControlBox

POLL_S = 0.25
KILL_GRACE_S = 3.0
CAN_PAUSE = os.name == "posix"


@dataclass(frozen=True)
class Supervised:
    """How a supervised run ended; restart_note is set when the user asked for a retry."""

    returncode: int
    output: str
    timed_out: bool = False
    stopped: bool = False
    restart_note: str | None = None


def _signal_group(proc: subprocess.Popen[str], sig: int) -> None:
    try:
        if CAN_PAUSE:
            os.killpg(proc.pid, sig)
        elif sig == signal.SIGTERM:
            proc.terminate()
    except (ProcessLookupError, PermissionError):
        return


def _terminate(proc: subprocess.Popen[str]) -> None:
    """Stop the agent and its children, forcefully if it does not exit in time."""
    if CAN_PAUSE:
        _signal_group(proc, signal.SIGCONT)
    _signal_group(proc, signal.SIGTERM)
    try:
        proc.wait(KILL_GRACE_S)
    except subprocess.TimeoutExpired:
        if CAN_PAUSE:
            _signal_group(proc, signal.SIGKILL)
        else:
            proc.kill()
        proc.wait()


def run_supervised(
    cmd: Sequence[str],
    cwd: Path,
    timeout_s: int,
    control: ControlBox,
    agent_id: str,
    on_status: Callable[[str, str], None],
) -> Supervised:
    """Run argv, capture merged output, and act on office commands until it exits."""
    try:
        proc = subprocess.Popen(
            list(cmd),
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=CAN_PAUSE,
        )
    except FileNotFoundError as exc:
        return Supervised(127, f"Command not found: {exc.filename}")

    chunks: list[str] = []
    assert proc.stdout is not None
    reader = threading.Thread(target=lambda: chunks.extend(proc.stdout or []), daemon=True)
    reader.start()

    active, paused, last = 0.0, False, time.monotonic()
    result: Supervised | None = None
    while proc.poll() is None:
        time.sleep(POLL_S)
        now = time.monotonic()
        if not paused:
            active += now - last
        last = now
        command = control.take(agent_id)
        if command is not None:
            result, paused = _apply(command, proc, paused, control, on_status)
            if result is not None:
                break
        if active > timeout_s:
            _terminate(proc)
            reader.join(KILL_GRACE_S)
            return Supervised(124, "".join(chunks), timed_out=True)

    if result is not None:
        _terminate(proc)
    reader.join(KILL_GRACE_S)
    output = "".join(chunks)
    if result is not None:
        return Supervised(
            result.returncode, output, stopped=result.stopped, restart_note=result.restart_note
        )
    return Supervised(proc.returncode or 0, output)


def _apply(
    command: Command,
    proc: subprocess.Popen[str],
    paused: bool,
    control: ControlBox,
    on_status: Callable[[str, str], None],
) -> tuple[Supervised | None, bool]:
    """Carry out one command; returns a final result when the run should end."""
    if command.action == "pause" and CAN_PAUSE and not paused:
        _signal_group(proc, signal.SIGSTOP)
        on_status("paused", "")
        return None, True
    if command.action == "resume" and paused:
        _signal_group(proc, signal.SIGCONT)
        on_status("running", "")
        return None, False
    if command.action == "stop":
        on_status("stopped", "")
        return Supervised(130, "", stopped=True), paused
    if command.action == "retry":
        on_status("restarting", command.note)
        return Supervised(130, "", stopped=True, restart_note=command.note), paused
    return None, paused
