"""Runs role agents, alone or in parallel, and parses their structured replies."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .config import PROMPT_PLACEHOLDER
from .office.control import NOTE_HEADER, ControlBox
from .office.events import SUMMARY_CHARS, EventLog, estimate_tokens, model_of
from .office.supervise import run_supervised
from .utils import run_command

log = logging.getLogger(__name__)

_VERDICT = re.compile(r"^\W*VERDICT:\s*(APPROVE|CHANGES)\W*$", re.IGNORECASE | re.MULTILINE)
_COMPLEXITY = re.compile(
    r"^\W*COMPLEXITY:\s*(small|medium|large)\W*$", re.IGNORECASE | re.MULTILINE
)
_TASK_LINE = re.compile(r"^- \[ \] (.+?)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class AgentReply:
    """Output of one agent run."""

    role: str
    output: str
    ok: bool
    timed_out: bool = False


@dataclass(frozen=True)
class Verdict:
    """A reviewer's decision and the notes behind it."""

    approved: bool
    notes: str


@dataclass(frozen=True)
class Job:
    """One agent call to run: a label for results, the role, and its prompt."""

    label: str
    role: str
    prompt: str


def render_cmd(template: Sequence[str], prompt: str) -> list[str]:
    """Insert the prompt into a role's argv template."""
    return [part.replace(PROMPT_PLACEHOLDER, prompt) for part in template]


class AgentRunner:
    """Executes configured role commands with a timeout and a concurrency cap.

    With an event log attached and the office open, each run is reported to the office and
    can be paused, stopped or retried from there. Otherwise agents run exactly as before.
    """

    def __init__(
        self,
        roles: dict[str, tuple[str, ...]],
        timeout_s: int,
        max_parallel: int,
        events: EventLog | None = None,
    ) -> None:
        self.roles = roles
        self.timeout_s = timeout_s
        self.max_parallel = max_parallel
        self.events = events

    def run(self, role: str, prompt: str, cwd: Path, label: str = "") -> AgentReply:
        """Run one role and return its reply; label names it in the office (default: role)."""
        log.info("Agent %s started", role)
        if self.events is not None and self.events.live:
            return self._run_in_office(self.events, role, label or role, prompt, cwd)
        result = run_command(render_cmd(self.roles[role], prompt), cwd, self.timeout_s)
        if not result.ok:
            log.warning(
                "Agent %s exited %s%s",
                role,
                result.returncode,
                " (timeout)" if result.timed_out else "",
            )
        return AgentReply(role, result.output, result.ok, result.timed_out)

    def _run_in_office(
        self, events: EventLog, role: str, label: str, prompt: str, cwd: Path
    ) -> AgentReply:
        """Run under office supervision, reporting start, status changes and the result."""
        control = ControlBox(events.paths)
        notes = control.take_notes(role)
        if notes:
            prompt += NOTE_HEADER + notes
            events.emit("note_delivered", role=role, label=label, text=notes)
        command = self.roles[role]
        agent_id = events.new_agent_id(label)
        events.emit(
            "agent_start",
            agent=agent_id,
            role=role,
            label=label,
            cli=command[0] if command else "",
            model=model_of(command),
            prompt_chars=len(prompt),
            tokens_in=estimate_tokens(len(prompt)),
        )
        started = time.monotonic()

        def on_status(state: str, note: str) -> None:
            events.emit(
                "agent_status", agent=agent_id, role=role, label=label, state=state, note=note
            )

        while True:
            run = run_supervised(
                render_cmd(command, prompt), cwd, self.timeout_s, control, agent_id, on_status
            )
            if run.restart_note is None:
                break
            if run.restart_note.strip():
                prompt += NOTE_HEADER + run.restart_note.strip()
            on_status("running", "")
        ok = run.returncode == 0 and not run.timed_out and not run.stopped
        output = run.output + ("\n[Stopped from the AGentrix office]" if run.stopped else "")
        events.emit(
            "agent_end",
            agent=agent_id,
            role=role,
            label=label,
            ok=ok,
            timed_out=run.timed_out,
            stopped=run.stopped,
            seconds=round(time.monotonic() - started, 1),
            tokens_out=estimate_tokens(len(run.output)),
            summary=output.strip()[-SUMMARY_CHARS:],
        )
        return AgentReply(role, output, ok, run.timed_out)

    def run_many(self, jobs: Sequence[Job], cwd: Path) -> dict[str, AgentReply]:
        """Run independent jobs concurrently (read-only roles only) and key replies by label."""
        with ThreadPoolExecutor(max_workers=min(self.max_parallel, max(len(jobs), 1))) as pool:
            futures = {
                job.label: pool.submit(self.run, job.role, job.prompt, cwd, job.label)
                for job in jobs
            }
            return {label: future.result() for label, future in futures.items()}


def parse_verdict(output: str) -> Verdict:
    """Read the reviewer's last VERDICT line. A missing verdict counts as CHANGES."""
    matches = _VERDICT.findall(output)
    if not matches:
        return Verdict(False, "Reviewer gave no VERDICT line.\n" + output.strip()[-2000:])
    notes = _VERDICT.sub("", output).strip()[-4000:]
    return Verdict(matches[-1].upper() == "APPROVE", notes)


def parse_complexity(output: str) -> str:
    """Read the planner's COMPLEXITY line: small, medium, large, or '' if absent."""
    matches = _COMPLEXITY.findall(output)
    return matches[-1].lower() if matches else ""


def extract_section(markdown: str, heading: str) -> str:
    """Return the body of the last '## heading' section, or ''."""
    pattern = re.compile(
        rf"^##\s+{re.escape(heading)}\s*$(.*?)(?=^##\s|\Z)",
        re.MULTILINE | re.DOTALL | re.IGNORECASE,
    )
    matches = pattern.findall(markdown)
    return matches[-1].strip() if matches else ""


def extract_tasks(markdown: str, heading: str) -> list[str]:
    """Return the '- [ ] ...' lines under a heading, as plain task text."""
    return _TASK_LINE.findall(extract_section(markdown, heading))
