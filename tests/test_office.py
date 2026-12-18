"""The optional office: event log, controls, supervised agents, server and demo."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from conftest import git

from agentrix.agents import AgentRunner
from agentrix.cli import build_parser
from agentrix.office.control import NOTE_HEADER, ControlBox
from agentrix.office.demo import Demo, DemoAgent
from agentrix.office.events import EventLog, OfficePaths, model_of, read_server
from agentrix.office.server import _bind, _prepare, tail_events
from agentrix.office.supervise import CAN_PAUSE, run_supervised
from agentrix.pipeline import TaskPipeline
from agentrix.state import Task, TaskStatus

SLEEPER = "import sys,time\nfor i in range(200):\n    print(i, flush=True); time.sleep(0.05)\nprint('end')"


def open_office(root: Path) -> OfficePaths:
    """Pretend an office server is running for root (this test process is its pid)."""
    paths = OfficePaths.for_repo(root)
    _prepare(paths)
    paths.server.write_text(json.dumps({"pid": os.getpid(), "port": 1, "token": "t"}))
    return paths


def events_of(paths: OfficePaths) -> list[dict]:
    """Events written so far."""
    lines = paths.events.read_text().splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def test_event_log_writes_nothing_while_the_office_is_closed(tmp_path):
    """Without a running office, emitting is a no-op and creates no files."""
    log = EventLog(OfficePaths.for_repo(tmp_path))
    assert not log.live
    log.emit("task_start", task="x")
    assert not (tmp_path / ".agentrix").exists()


def test_event_log_ignores_a_stale_server_file(tmp_path):
    """A server.json left by a dead process does not switch event logging on."""
    paths = OfficePaths.for_repo(tmp_path)
    paths.root.mkdir(parents=True)
    paths.server.write_text(json.dumps({"pid": 999_999_999, "port": 1, "token": "t"}))
    if os.name == "posix":
        assert read_server(paths) is None and not EventLog(paths).live


def test_event_log_writes_while_open(tmp_path):
    """With the office open, each event is one JSON line with a type and time."""
    paths = open_office(tmp_path)
    log = EventLog(paths)
    log.emit("gate", gate="checks", passed=True)
    (event,) = events_of(paths)
    assert event["type"] == "gate" and event["passed"] is True and event["t"] > 0
    assert log.new_agent_id("planner") != log.new_agent_id("planner")


def test_model_of_reads_model_flags():
    """The office shows the model from --model or -m, else the CLI."""
    assert model_of(("claude", "-p", "{prompt}", "--model", "opus")) == "opus"
    assert model_of(("gemini", "-m", "flash", "-p", "{prompt}")) == "flash"
    assert model_of(("codex", "exec", "{prompt}")) == "codex"


def test_control_box_round_trip_and_notes(tmp_path):
    """Commands are taken once; notes collect per role and are taken once."""
    box = ControlBox(OfficePaths.for_repo(tmp_path))
    box.send("run-1-planner", "retry", "keep it small")
    command = box.take("run-1-planner")
    assert command is not None and (command.action, command.note) == ("retry", "keep it small")
    assert box.take("run-1-planner") is None
    with pytest.raises(ValueError):
        box.send("x", "explode")
    box.add_note("implementer", "Use pathlib")
    box.add_note("implementer", "No new deps")
    assert box.take_notes("implementer") == "- Use pathlib\n- No new deps"
    assert box.take_notes("implementer") == ""


def _supervise(tmp_path, commands, delay=0.4):
    """Run the sleeper under supervision and send commands after a short delay."""
    box = ControlBox(OfficePaths.for_repo(tmp_path))
    statuses: list[str] = []

    def sender():
        for action, note in commands:
            time.sleep(delay)
            box.send("agent-1", action, note)

    threading.Thread(target=sender, daemon=True).start()
    result = run_supervised(
        [sys.executable, "-c", SLEEPER],
        tmp_path,
        60,
        box,
        "agent-1",
        lambda state, note: statuses.append(state),
    )
    return result, statuses


def test_supervised_run_finishes_normally(tmp_path):
    """Without commands the agent runs to the end and its output is kept."""
    result, statuses = _supervise(tmp_path, [])
    assert result.returncode == 0 and "end" in result.output and statuses == []


def test_supervised_stop_ends_the_agent(tmp_path):
    """Stop ends the process early and is reported as stopped."""
    result, statuses = _supervise(tmp_path, [("stop", "")])
    assert result.stopped and result.restart_note is None
    assert "end" not in result.output and statuses == ["stopped"]


def test_supervised_retry_returns_the_note(tmp_path):
    """Retry ends this run and hands the note back so the runner can restart."""
    result, statuses = _supervise(tmp_path, [("retry", "use the cache")])
    assert result.restart_note == "use the cache" and statuses == ["restarting"]


@pytest.mark.skipif(not CAN_PAUSE, reason="pausing needs POSIX signals")
def test_supervised_pause_and_resume(tmp_path):
    """A paused agent stops producing output until it is resumed, then completes."""
    result, statuses = _supervise(tmp_path, [("pause", ""), ("resume", "")], delay=0.5)
    assert statuses == ["paused", "running"]
    assert result.returncode == 0 and "end" in result.output


def test_supervised_timeout_kills_the_agent(tmp_path):
    """The timeout still applies under supervision."""
    box = ControlBox(OfficePaths.for_repo(tmp_path))
    result = run_supervised([sys.executable, "-c", SLEEPER], tmp_path, 1, box, "a", lambda *_: None)
    assert result.timed_out and result.returncode == 124


def test_runner_reports_to_the_office_and_delivers_notes(tmp_path):
    """With the office open, runs are reported and queued notes join the prompt."""
    paths = open_office(tmp_path)
    script = tmp_path / "echo_agent.py"
    script.write_text("import sys\nprint(sys.argv[1][-200:])\nprint('VERDICT: APPROVE')\n")
    events = EventLog(paths)
    runner = AgentRunner(
        {"reviewer_quality": (sys.executable, str(script), "{prompt}", "--model", "sonnet")},
        30,
        2,
        events,
    )
    ControlBox(paths).add_note("reviewer_quality", "Focus on naming")
    reply = runner.run("reviewer_quality", "Review this.", tmp_path)
    assert reply.ok and "Focus on naming" in reply.output
    kinds = [e["type"] for e in events_of(paths)]
    assert kinds == ["note_delivered", "agent_start", "agent_end"]
    start, end = events_of(paths)[1:]
    assert start["model"] == "sonnet" and start["tokens_in"] > 0
    assert end["ok"] is True and "VERDICT: APPROVE" in end["summary"]
    assert NOTE_HEADER.strip() in reply.output


def test_runner_is_unchanged_when_the_office_is_closed(tmp_path):
    """No office: the plain subprocess path runs and nothing is written."""
    script = tmp_path / "a.py"
    script.write_text("print('hi')\n")
    runner = AgentRunner(
        {"planner": (sys.executable, str(script), "{prompt}")},
        30,
        1,
        EventLog(OfficePaths.for_repo(tmp_path)),
    )
    assert runner.run("planner", "p", tmp_path).output.strip() == "hi"
    assert not (tmp_path / ".agentrix" / "office").exists()


def test_pipeline_emits_the_task_story(make_ctx, repo):
    """A task run with the office open reports plan, gates, verdicts and the outcome."""
    paths = open_office(repo)
    ctx = make_ctx()
    result = TaskPipeline(ctx).run(Task(0, "Add a hello function", TaskStatus.PENDING))
    assert result.outcome.value == "DONE"
    kinds = [e["type"] for e in events_of(paths)]
    for kind in ("task_start", "agent_start", "plan", "gate", "verdict", "agent_end", "task_end"):
        assert kind in kinds, kind
    assert kinds[0] == "task_start" and kinds[-1] == "task_end"
    gates = {e["gate"]: e["passed"] for e in events_of(paths) if e["type"] == "gate"}
    assert gates == {"guards": True, "checks": True, "docs": True, "test-first": True}


def test_office_files_stay_out_of_git(make_ctx, repo):
    """The office folder ignores itself, so reviews of the working tree never see it."""
    open_office(repo)
    assert ".agentrix/office" not in git(repo, "status", "--porcelain")


@pytest.fixture
def server(tmp_path):
    """A real office server on a free port, serving a temporary repo."""
    paths = OfficePaths.for_repo(tmp_path)
    _prepare(paths)
    srv, state = _bind(tmp_path, False, 47_100)
    paths.server.write_text(
        json.dumps({"pid": os.getpid(), "port": state.port, "token": state.token})
    )
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
    thread.start()
    yield state
    state.stop.set()
    srv.shutdown()
    srv.server_close()


def _request(state, path, method="GET", body=None, token=None, host=None):
    """Make a request to the test server; returns (status, body)."""
    url = f"http://127.0.0.1:{state.port}{path}"
    req = urllib.request.Request(
        url, method=method, data=json.dumps(body).encode() if body else None
    )
    if token:
        req.add_header("X-AGX-Token", token)
    if host:
        req.add_header("Host", host)
    if body:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=3) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def test_server_serves_the_page_and_guards_the_api(server):
    """Static files are public; info, events and control need the token and a local Host."""
    status, body = _request(server, "/")
    assert status == 200 and b"AGentrix Office" in body
    assert _request(server, "/office.js")[0] == 200
    assert _request(server, "/api/info")[0] == 404
    status, body = _request(server, f"/api/info?token={server.token}")
    assert status == 200 and json.loads(body)["repo"]
    assert _request(server, f"/api/info?token={server.token}", host="evil.example")[0] == 403
    assert _request(server, "/control", "POST", {"action": "stop", "agent": "a"})[0] == 403
    assert _request(server, "/control", "POST", {"action": "stop", "agent": "a"}, "wrong")[0] == 403


def test_server_control_writes_commands_and_notes(server):
    """Control requests become command files or notes, and are logged as events."""
    ok = _request(
        server,
        "/control",
        "POST",
        {"action": "stop", "agent": "run-1-x", "role": "implementer"},
        server.token,
    )
    assert ok[0] == 200
    assert ControlBox(server.paths).take("run-1-x").action == "stop"
    note = _request(
        server,
        "/control",
        "POST",
        {"action": "note", "role": "planner", "note": "Prefer stdlib"},
        server.token,
    )
    assert note[0] == 200
    assert ControlBox(server.paths).take_notes("planner") == "- Prefer stdlib"
    bad = _request(server, "/control", "POST", {"action": "explode", "agent": "a"}, server.token)
    assert bad[0] == 400
    assert [e["type"] for e in events_of(server.paths)] == ["control", "note_queued"]


def test_event_stream_replays_then_follows(tmp_path):
    """The stream sends existing events, then new ones as they are appended."""
    path = tmp_path / "events.jsonl"
    path.write_text('{"type": "a"}\n{"type": "b"}\n')
    stop = threading.Event()
    stream = tail_events(path, stop)
    assert next(stream) == '{"type": "a"}' and next(stream) == '{"type": "b"}'
    assert next(stream) is None
    with path.open("a") as fh:
        fh.write('{"type": "c"}\n{"type": "partial"')
    assert next(stream) == '{"type": "c"}'
    stop.set()


def test_demo_agents_honour_stop_and_finish(tmp_path, monkeypatch):
    """Demo agents finish on time, and a stop command ends one early."""
    import agentrix.office.demo as demo_mod

    monkeypatch.setattr(demo_mod, "TICK_S", 0.01)
    monkeypatch.setattr(demo_mod, "PACE", 1.0)
    paths = open_office(tmp_path)
    events = EventLog(paths)
    box = ControlBox(paths)
    demo = Demo(events, box, threading.Event())
    slow = DemoAgent("reviewer_quality", "reviewer_quality", 5, "VERDICT: APPROVE")
    fast = DemoAgent("planner", "planner", 0.05, "COMPLEXITY: small")

    def stop_slow():
        while not slow.agent_id:
            time.sleep(0.01)
        box.send(slow.agent_id, "stop")

    threading.Thread(target=stop_slow, daemon=True).start()
    results = demo.agents(slow, fast)
    assert results == {"planner": True, "reviewer_quality": False}
    ends = {e["label"]: e for e in events_of(paths) if e["type"] == "agent_end"}
    assert ends["reviewer_quality"]["stopped"] and ends["planner"]["ok"]


def test_cli_parses_office_options():
    """`agentrix office` and the --office flag parse as documented."""
    parser = build_parser()
    args = parser.parse_args(["office", "--demo", "--port", "8000", "--no-open"])
    assert args.demo and args.port == 8000 and args.no_open
    assert parser.parse_args(["office", "--stop"]).stop
    assert parser.parse_args(["do", "Fix it", "--office"]).office
    assert parser.parse_args(["run", "--office"]).office
    assert not hasattr(parser.parse_args(["status"]), "office")
