"""Test-first gate: new tests must fail on the old code and pass on the new code.

Runs after the normal checks pass. It swaps the changed source files back to their base
versions inside the task worktree, runs only the changed tests, then restores the change.
A test that passes without the change proves nothing, so the attempt is sent back.
"""

from __future__ import annotations

import fnmatch
import logging
import shlex
import subprocess
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .utils import run_shell, tail

log = logging.getLogger(__name__)

FILES_PLACEHOLDER = "{files}"


@dataclass(frozen=True)
class TestFirstSettings:
    """What counts as a test or code file, and how to run tests."""

    __test__ = False  # not a pytest test class, despite the name

    enabled: bool
    require_tests: bool
    command: str
    test_globs: tuple[str, ...]
    not_runnable: tuple[str, ...]
    code_suffixes: tuple[str, ...]


@dataclass(frozen=True)
class GateResult:
    """Outcome of the gate: passed, or feedback for the implementer."""

    passed: bool
    feedback: str = ""


def _matches(path: str, globs: Iterable[str]) -> bool:
    name = PurePosixPath(path).name
    return any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch(name, g) for g in globs)


def split_changes(files: Sequence[str], settings: TestFirstSettings) -> tuple[list[str], list[str]]:
    """Split changed files into (test files, source code files)."""
    tests = [f for f in files if _matches(f, settings.test_globs)]
    code = [
        f for f in files if f not in tests and PurePosixPath(f).suffix in settings.code_suffixes
    ]
    return tests, code


def _git_bytes(cwd: Path, *args: str) -> bytes | None:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=False)
    return proc.stdout if proc.returncode == 0 else None


@contextmanager
def base_versions(worktree: Path, base: str, files: Sequence[str]) -> Iterator[None]:
    """Temporarily put files back to their base-branch content; always restore them."""
    saved: dict[str, bytes | None] = {}
    try:
        for rel in files:
            path = worktree / rel
            saved[rel] = path.read_bytes() if path.exists() else None
            original = _git_bytes(worktree, "show", f"{base}:{rel}")
            if original is None:
                path.unlink(missing_ok=True)  # file is new in this change
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(original)
        yield
    finally:
        for rel, content in saved.items():
            path = worktree / rel
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)


def _command(settings: TestFirstSettings, runnable: Sequence[str]) -> str:
    targets = " ".join(shlex.quote(t) for t in runnable)
    return settings.command.replace(FILES_PLACEHOLDER, targets).strip()


def check_test_first(
    worktree: Path,
    base: str,
    files: Sequence[str],
    settings: TestFirstSettings,
    timeout_s: int,
    tests_required: bool,
) -> GateResult:
    """Run the gate for one attempt. Docs-only or test-only changes pass straight through."""
    if not settings.enabled:
        return GateResult(True)
    tests, code = split_changes(files, settings)
    if not code:
        return GateResult(True)
    # Support files such as conftest.py or fixtures do not count as tests on their own
    runnable = [t for t in tests if not _matches(t, settings.not_runnable)]
    if not runnable:
        if tests_required and settings.require_tests:
            return GateResult(
                False,
                "Test-first gate: source code changed but no tests were added or changed. "
                "Add a test that fails without your change and passes with it.",
            )
        return GateResult(True)

    command = _command(settings, runnable)
    with base_versions(worktree, base, code):
        result = run_shell(command, worktree, timeout_s)
    if result.timed_out:
        log.warning("Test-first gate timed out; not blocking the attempt")
        return GateResult(True)
    if result.ok:
        return GateResult(
            False,
            "Test-first gate: your tests also pass on the old code, so they do not prove the "
            f"change. Tests run: {', '.join(runnable)}. Add or tighten a test that fails "
            "without your change.\n" + tail(result.output, 15),
        )
    return GateResult(True)
