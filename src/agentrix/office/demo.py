"""A scripted run for `agentrix office --demo`: the office in action without calling any model.

It writes the same events a real run would: a task with one review round-trip, a security
check, and a project audit, then repeats. Pause, stop and retry work on the demo agents too.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .control import ControlBox
from .events import EventLog, estimate_tokens

TICK_S = 0.2
# Real agents run for minutes; the demo stretches its scripted times so people reach their desks
PACE = 2.0
# Same CLI and model names that `agentrix install` writes for a three-agent setup
CLI = {
    "planner": ("claude", "opus"),
    "implementer": ("claude", "sonnet"),
    "reviewer_correctness": ("codex", "codex"),
    "reviewer_quality": ("gemini", "pro"),
    "reviewer_security": ("codex", "codex"),
    "auditor": ("gemini", "flash"),
    "synthesizer": ("claude", "opus"),
}
SAMPLE_REVIEW = (
    "## Blocking\n1. `reports/export.py:41` the CSV writer does not escape cells starting with "
    "`=`, so a crafted title runs as a formula in Excel. Prefix such cells with `'`.\n"
    "## Optional\nNone\nVERDICT: CHANGES"
)


@dataclass
class DemoAgent:
    """One scripted agent: who it is, how long it works and what it says at the end."""

    role: str
    label: str
    seconds: float
    summary: str
    prompt_chars: int = 18_000
    agent_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class Demo:
    """Plays scripted steps through the event log while honouring office controls."""

    def __init__(self, events: EventLog, control: ControlBox, stop: threading.Event) -> None:
        self.events = events
        self.control = control
        self.stop = stop

    def wait(self, seconds: float) -> None:
        """Sleep in small steps so closing the office stops the demo quickly."""
        end = time.monotonic() + seconds
        while time.monotonic() < end and not self.stop.is_set():
            time.sleep(TICK_S)

    def agents(self, *agents: DemoAgent) -> dict[str, bool]:
        """Run demo agents in parallel; returns label -> finished normally."""
        for agent in agents:
            cli, model = CLI[agent.role]
            agent.agent_id = self.events.new_agent_id(agent.label)
            self.events.emit(
                "agent_start",
                agent=agent.agent_id,
                role=agent.role,
                label=agent.label,
                cli=cli,
                model=model,
                prompt_chars=agent.prompt_chars,
                tokens_in=estimate_tokens(agent.prompt_chars),
            )
        remaining = {a.label: a.seconds * PACE for a in agents}
        paused: set[str] = set()
        results: dict[str, bool] = {}
        started = time.monotonic()
        while remaining and not self.stop.is_set():
            time.sleep(TICK_S)
            for agent in agents:
                if agent.label not in remaining:
                    continue
                self._controls(agent, paused, remaining, results)
                if agent.label in paused or agent.label not in remaining:
                    continue
                remaining[agent.label] -= TICK_S
                if remaining[agent.label] <= 0:
                    del remaining[agent.label]
                    results[agent.label] = True
                    self._end(agent, True, False, time.monotonic() - started)
        return results

    def _controls(
        self,
        agent: DemoAgent,
        paused: set[str],
        remaining: dict[str, float],
        results: dict[str, bool],
    ) -> None:
        command = self.control.take(agent.agent_id)
        if command is None:
            return
        status: Callable[[str], None] = lambda state: self.events.emit(
            "agent_status",
            agent=agent.agent_id,
            role=agent.role,
            label=agent.label,
            state=state,
            note=command.note,
        )
        if command.action == "pause":
            paused.add(agent.label)
            status("paused")
        elif command.action == "resume":
            paused.discard(agent.label)
            status("running")
        elif command.action == "retry":
            paused.discard(agent.label)
            remaining[agent.label] = agent.seconds * PACE
            status("restarting")
            status("running")
        elif command.action == "stop":
            del remaining[agent.label]
            results[agent.label] = False
            self._end(agent, False, True, 0.0)

    def _end(self, agent: DemoAgent, ok: bool, stopped: bool, seconds: float) -> None:
        self.events.emit(
            "agent_end",
            agent=agent.agent_id,
            role=agent.role,
            label=agent.label,
            ok=ok,
            timed_out=False,
            stopped=stopped,
            seconds=round(seconds, 1),
            tokens_out=estimate_tokens(len(agent.summary) * 6),
            summary=agent.summary + ("\n[Stopped from the AGentrix office]" if stopped else ""),
        )

    def task(self) -> None:
        """A feature task with one rejected review and a passing second attempt."""
        ev = self.events
        ev.emit("session", command="do", detail="Add CSV export to the reports page")
        ev.emit(
            "task_start",
            task="Add CSV export to the reports page",
            branch="agx/add-csv-export",
            quick=False,
            bug=False,
        )
        self.wait(2.5)
        self.agents(
            DemoAgent(
                "planner",
                "planner",
                14,
                "## Plan\n1. Add `export_csv()` in reports/export.py\n2. Route GET /reports/{id}.csv\n3. Tests first: escaping, empty report, unicode\nCOMPLEXITY: medium",
            )
        )
        ev.emit("plan", complexity="medium")
        self.wait(3)
        self.agents(
            DemoAgent(
                "implementer",
                "implementer",
                18,
                "Changed reports/export.py, api/routes.py, tests/test_export.py\n## Handoff\nCSV export with streaming writer.",
            )
        )
        self._gates()
        results = self.agents(
            DemoAgent("reviewer_correctness", "reviewer_correctness", 16, SAMPLE_REVIEW),
            DemoAgent(
                "reviewer_quality",
                "reviewer_quality",
                13,
                "## Blocking\nNone\n## Optional\nName the helper `write_rows`.\nVERDICT: APPROVE",
            ),
        )
        if results.get("reviewer_correctness"):
            ev.emit(
                "verdict",
                role="reviewer_quality",
                approved=True,
                notes="Clean and small. Optional: rename the helper.",
            )
            ev.emit(
                "verdict",
                role="reviewer_correctness",
                approved=False,
                notes="reports/export.py:41 cells starting with = run as Excel formulas. Prefix them with '.",
            )
            self.wait(1.5)
            ev.emit(
                "feedback",
                attempt=1,
                text="reviewer_correctness requested changes: escape cells starting with = in reports/export.py:41",
            )
            self.wait(4)
            self.agents(
                DemoAgent(
                    "implementer",
                    "implementer",
                    14,
                    "Escaped formula cells and added a regression test.",
                )
            )
            self._gates()
            self.agents(
                DemoAgent(
                    "reviewer_correctness",
                    "reviewer_correctness",
                    12,
                    "## Blocking\nNone\nVERDICT: APPROVE",
                )
            )
            ev.emit(
                "verdict",
                role="reviewer_correctness",
                approved=True,
                notes="Escaping fixed and covered by a test.",
            )
        self.wait(2)
        ev.emit(
            "task_end",
            outcome="DONE",
            detail="3 files, 142 lines changed, PR opened",
            branch="agx/add-csv-export",
            follow_up=[],
        )
        self.wait(6)

    def _gates(self) -> None:
        for gate in ("guards", "checks", "docs", "test-first"):
            self.wait(1.2)
            self.events.emit("gate", gate=gate, passed=True, detail="")
        self.wait(1.5)

    def security(self) -> None:
        """A standalone security check of a branch."""
        self.events.emit("session", command="security", detail="feature/upload-avatars")
        self.wait(2)
        self.agents(
            DemoAgent(
                "reviewer_security",
                "reviewer_security",
                14,
                "## Blocking\nNone\n## Optional\nLimit avatar size to 2 MB.\nVERDICT: APPROVE",
            )
        )
        self.events.emit(
            "verdict",
            role="reviewer_security",
            approved=True,
            notes="No exploitable risks. Optional: cap upload size.",
        )
        self.wait(6)

    def audit(self) -> None:
        """A project audit: six auditors in parallel, then the lead auditor."""
        dims = ["security", "reliability", "performance", "simplicity", "docs_tests", "production"]
        self.events.emit("session", command="audit", detail="whole project")
        self.events.emit("audit_start", dimensions=dims)
        self.wait(2)
        self.agents(
            *(
                DemoAgent(
                    "auditor", d, 12 + i * 1.5, f"## Findings for {d}\n- 2 issues, 1 quick win"
                )
                for i, d in enumerate(dims)
            )
        )
        self.agents(
            DemoAgent(
                "synthesizer",
                "synthesizer",
                12,
                "# Audit\n12 findings, 3 high. Suggested tasks written.",
            )
        )
        self.events.emit("audit_end", ok=True)
        self.wait(8)


def play_demo(events: EventLog, control: ControlBox, stop: threading.Event) -> None:
    """Loop the demo scenes until the office closes."""
    demo = Demo(events, control, stop)
    demo.wait(2)
    while not stop.is_set():
        for scene in (demo.task, demo.security, demo.audit):
            if stop.is_set():
                return
            scene()
