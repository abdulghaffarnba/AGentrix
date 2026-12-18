"""The office server: a local page that shows agents at work, and takes control commands.

Binds to 127.0.0.1 only. Event streams and control commands need a random per-session token
(passed in the page URL's fragment), and requests with a foreign Host header are refused, so
other sites cannot read the events or drive the agents.
"""

from __future__ import annotations

import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Iterator
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .. import ASSETS, __version__
from .control import COMMANDS, MAX_NOTE_CHARS, ControlBox
from .events import EventLog, OfficePaths, read_server
from .supervise import CAN_PAUSE

DEFAULT_PORT = 7317
PORT_TRIES = 20
STREAM_POLL_S = 0.25
HEARTBEAT_S = 15.0
STARTUP_WAIT_S = 6.0
MAX_BODY = 8_192
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/office.css": ("office.css", "text/css; charset=utf-8"),
    "/office.js": ("office.js", "text/javascript; charset=utf-8"),
}


def office_url(info: dict[str, Any]) -> str:
    """Page address for a running office, token included."""
    return f"http://127.0.0.1:{info['port']}/#{info['token']}"


def tail_events(path: Path, stop: threading.Event) -> Iterator[str | None]:
    """Yield event lines from the start of the file, then new ones; None means 'idle tick'."""
    position = 0
    while not stop.is_set():
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        if size < position:
            position = 0
            yield '{"type": "reset"}'
        if size > position:
            with path.open("r", encoding="utf-8") as fh:
                fh.seek(position)
                chunk = fh.read()
            complete, _, _ = chunk.rpartition("\n")
            if complete:
                position += len((complete + "\n").encode("utf-8"))
                yield from (line for line in complete.splitlines() if line.strip())
                continue
        yield None
        time.sleep(STREAM_POLL_S)


class OfficeState:
    """What request handlers share: paths, token, and the helpers to log and control."""

    def __init__(self, repo_root: Path, port: int, token: str, demo: bool) -> None:
        self.repo_root = repo_root
        self.paths = OfficePaths.for_repo(repo_root)
        self.port = port
        self.token = token
        self.demo = demo
        self.events = EventLog(self.paths)
        self.control = ControlBox(self.paths)
        self.stop = threading.Event()

    def info(self) -> dict[str, Any]:
        """Details the page shows in its header."""
        return {
            "repo": self.repo_root.name,
            "version": __version__,
            "can_pause": CAN_PAUSE,
            "demo": self.demo,
        }

    def handle_control(self, body: dict[str, Any]) -> tuple[HTTPStatus, str]:
        """Carry out one control request from the page."""
        action = str(body.get("action", ""))
        agent = str(body.get("agent", ""))
        role = str(body.get("role", ""))
        label = str(body.get("label", role))
        note = str(body.get("note", ""))[:MAX_NOTE_CHARS]
        if action not in COMMANDS:
            return HTTPStatus.BAD_REQUEST, "Unknown action"
        if action == "pause" and not CAN_PAUSE:
            return HTTPStatus.CONFLICT, "Pausing is not supported on this system"
        if action == "note":
            if not role or not note.strip():
                return HTTPStatus.BAD_REQUEST, "A note needs a role and text"
            self.control.add_note(role, note)
            self.events.emit("note_queued", role=role, label=label, text=note)
            return HTTPStatus.OK, "Note will be added to its next prompt"
        if not agent:
            return HTTPStatus.BAD_REQUEST, "No agent given"
        self.control.send(agent, action, note)
        self.events.emit("control", agent=agent, role=role, label=label, action=action, note=note)
        return HTTPStatus.OK, f"{action} sent"


def make_handler(state: OfficeState) -> type[BaseHTTPRequestHandler]:
    """Request handler class bound to one office session."""

    class Handler(BaseHTTPRequestHandler):
        """Serves the page, the event stream and the control endpoint."""

        server_version = "AGentrixOffice"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def _token_ok(self, token: str | None) -> bool:
            return bool(token) and secrets.compare_digest(str(token), state.token)

        def _send(self, status: HTTPStatus, body: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
            self._send(status, json.dumps(payload).encode(), "application/json")

        def do_GET(self) -> None:
            """Static files, /api/info and the /events stream."""
            if not self._host_ok():
                self._send(HTTPStatus.FORBIDDEN, b"Forbidden", "text/plain")
                return
            url = urlparse(self.path)
            if url.path in STATIC:
                name, kind = STATIC[url.path]
                self._send(HTTPStatus.OK, (ASSETS / "office" / name).read_bytes(), kind)
                return
            token = parse_qs(url.query).get("token", [None])[0]
            if url.path == "/api/info" and self._token_ok(token):
                self._json(HTTPStatus.OK, state.info())
                return
            if url.path == "/events" and self._token_ok(token):
                self._stream()
                return
            self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")

        def do_POST(self) -> None:
            """Control commands from the page."""
            if not self._host_ok() or not self._token_ok(self.headers.get("X-AGX-Token")):
                self._send(HTTPStatus.FORBIDDEN, b"Forbidden", "text/plain")
                return
            if urlparse(self.path).path != "/control":
                self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, b"Too large", "text/plain")
                return
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                body = None
            if not isinstance(body, dict):
                self._json(HTTPStatus.BAD_REQUEST, {"message": "Invalid JSON"})
                return
            status, message = state.handle_control(body)
            self._json(status, {"message": message})

        def _stream(self) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            last_beat = time.monotonic()
            try:
                for line in tail_events(state.paths.events, state.stop):
                    if line is not None:
                        self.wfile.write(f"data: {line}\n\n".encode())
                        self.wfile.flush()
                    elif time.monotonic() - last_beat > HEARTBEAT_S:
                        self.wfile.write(b": beat\n\n")
                        self.wfile.flush()
                        last_beat = time.monotonic()
            except (BrokenPipeError, ConnectionResetError):
                return

    return Handler


def _bind(repo_root: Path, demo: bool, port: int) -> tuple[ThreadingHTTPServer, OfficeState]:
    token = secrets.token_urlsafe(24)
    last_error: OSError | None = None
    for candidate in range(port, port + PORT_TRIES):
        state = OfficeState(repo_root, candidate, token, demo)
        try:
            server = ThreadingHTTPServer(("127.0.0.1", candidate), make_handler(state))
        except OSError as exc:
            last_error = exc
            continue
        server.daemon_threads = True
        return server, state
    raise OSError(f"No free port from {port} to {port + PORT_TRIES - 1}: {last_error}")


def _prepare(paths: OfficePaths) -> None:
    """Start a fresh office session: empty event log, no stale commands, ignored by git."""
    paths.root.mkdir(parents=True, exist_ok=True)
    (paths.root / ".gitignore").write_text("*\n", encoding="utf-8")
    paths.events.write_text("", encoding="utf-8")
    ControlBox(paths).clear()


def serve(
    repo_root: Path, port: int = DEFAULT_PORT, open_page: bool = True, demo: bool = False
) -> int:
    """Run the office until Ctrl+C. Agents report to it only while it runs."""
    paths = OfficePaths.for_repo(repo_root)
    running = read_server(paths)
    if running is not None and not demo:
        print(f"The office is already open: {office_url(running)}")
        return 0
    _prepare(paths)
    server, state = _bind(repo_root, demo, port)
    info = {"pid": os.getpid(), "port": state.port, "token": state.token}
    paths.server.write_text(json.dumps(info), encoding="utf-8")
    url = office_url(info)
    print(f"AGentrix office is open: {url}\nAgents report here while it runs. Ctrl+C to close.")
    if open_page:
        webbrowser.open(url)
    if demo:
        from .demo import play_demo

        threading.Thread(
            target=play_demo, args=(state.events, state.control, state.stop), daemon=True
        ).start()
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nOffice closed.")
    finally:
        state.stop.set()
        server.server_close()
        paths.server.unlink(missing_ok=True)
    return 0


def open_in_background(repo_root: Path, port: int = DEFAULT_PORT) -> str | None:
    """Start the office as a detached process if it is not running; return its URL."""
    paths = OfficePaths.for_repo(repo_root)
    running = read_server(paths)
    if running is not None:
        return office_url(running)
    paths.root.mkdir(parents=True, exist_ok=True)
    log = (paths.root / "server.log").open("w", encoding="utf-8")
    subprocess.Popen(
        [sys.executable, "-m", "agentrix", "office", "--port", str(port)],
        cwd=repo_root,
        stdout=log,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=os.name == "posix",
    )
    deadline = time.monotonic() + STARTUP_WAIT_S
    while time.monotonic() < deadline:
        running = read_server(paths)
        if running is not None:
            return office_url(running)
        time.sleep(0.2)
    return None


def stop_office(repo_root: Path) -> bool:
    """Close a running office; True when one was running."""
    paths = OfficePaths.for_repo(repo_root)
    running = read_server(paths)
    if running is None:
        paths.server.unlink(missing_ok=True)
        return False
    try:
        os.kill(int(running["pid"]), signal.SIGINT if os.name == "posix" else signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    paths.server.unlink(missing_ok=True)
    return True
