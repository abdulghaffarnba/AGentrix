"""Tests for v1.1 pipeline features: task tags and context, the test-first gate, issue-aware PRs."""

from __future__ import annotations

import dataclasses
import subprocess
import sys

import pytest
from conftest import calls, git

from agentrix.detect import detect_test_command
from agentrix.pipeline import Outcome, pr_body, task_context
from agentrix.runner import run_queue
from agentrix.state import Task, TaskStatus
from agentrix.tdd import TestFirstSettings, base_versions, split_changes

PYTEST = f"{sys.executable} -m pytest -q -p no:cacheprovider {{files}}"


def task(text: str) -> Task:
    """A pending task with the given text."""
    return Task(0, text, TaskStatus.PENDING)


def gate_on(ctx_factory, scenario: dict[str, str], **overrides):
    """A context with the test-first gate enabled and pytest as its runner."""
    base = ctx_factory(scenario, **overrides)
    settings = dataclasses.replace(base.cfg.test_first, enabled=True, command=PYTEST)
    return ctx_factory(scenario, test_first=settings, **overrides)


def queue(ctx, *tasks: str) -> None:
    """Replace the task queue."""
    ctx.cfg.tasks_file.write_text("".join(f"- [ ] {t}\n" for t in tasks))


def test_task_tags_and_references():
    """Leading tags, spec and issue references are parsed; description drops the tags."""
    t = task("[bug] [quick] Fix login crash (issue #42) (spec: docs/specs/login.md)")
    assert t.bug and t.quick and t.issue_number == 42
    assert t.spec_path == "docs/specs/login.md"
    assert t.description.startswith("Fix login crash")
    plain = task("Add [brackets] in the middle")
    assert not plain.tags and plain.description == "Add [brackets] in the middle"


def test_task_context_reads_spec_and_issue(repo, tmp_path):
    """Context combines a committed spec and an imported issue file."""
    (repo / "docs" / "specs").mkdir(parents=True)
    (repo / "docs" / "specs" / "x.md").write_text("# Spec X\nAC1")
    (repo / ".agentrix" / "issues").mkdir(parents=True)
    (repo / ".agentrix" / "issues" / "7.md").write_text("Issue body")
    text = task_context(task("Do X (spec: docs/specs/x.md) (issue #7)"), repo, repo)
    assert "# Spec X" in text and "Issue body" in text
    assert "not found" in task_context(task("Y (spec: nope.md)"), repo, repo)
    assert task_context(task("Plain"), repo, repo) == ""


def test_pr_body_closes_issue():
    """PRs for issue tasks close the issue on merge."""
    assert "Closes #9" in pr_body(task("Fix it (issue #9)"), "done")
    assert "Closes" not in pr_body(task("Fix it"), "done")


def test_split_changes_classifies_files():
    """Tests, code and other files are told apart."""
    settings = TestFirstSettings(True, True, "x", ("tests/*", "*_test.go"), (), (".py", ".go"))
    tests, code = split_changes(
        ["tests/test_a.py", "app/a.py", "README.md", "pkg/a_test.go", "pkg/a.go"], settings
    )
    assert tests == ["tests/test_a.py", "pkg/a_test.go"] and code == ["app/a.py", "pkg/a.go"]


def test_base_versions_swaps_and_restores(repo):
    """Changed files go back to base content, new files disappear, and both are restored."""
    (repo / "README_SEED.txt").write_text("changed\n")
    (repo / "new.py").write_text("new\n")
    with base_versions(repo, "main", ["README_SEED.txt", "new.py"]):
        assert (repo / "README_SEED.txt").read_text() == "seed\n"
        assert not (repo / "new.py").exists()
    assert (repo / "README_SEED.txt").read_text() == "changed\n"
    assert (repo / "new.py").read_text() == "new\n"


def test_detect_test_command(tmp_path):
    """Test runners are detected per stack, and unknown stacks disable the gate."""
    (tmp_path / "pyproject.toml").write_text("")
    assert detect_test_command(tmp_path) == "python -m pytest -q {files}"
    node = tmp_path / "node"
    node.mkdir()
    (node / "package.json").write_text('{"devDependencies": {"vitest": "1"}}')
    assert detect_test_command(node) == "npx vitest run {files}"
    assert detect_test_command(tmp_path / "missing") == ""


def test_gate_accepts_tests_that_fail_on_old_code(make_ctx):
    """A real test (fails without the change) passes the gate first time."""
    ctx = gate_on(make_ctx, {"implementer": "tdd_good"})
    queue(ctx, "Add hello")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS and result.attempts == 1


def test_gate_rejects_tests_that_pass_on_old_code(make_ctx, tmp_path):
    """A test that passes without the change is sent back, then the real test passes."""
    ctx = gate_on(make_ctx, {"implementer": "tdd_weak_then_good"})
    queue(ctx, "Add hello")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS and result.attempts == 2
    assert "also pass on the old code" in (tmp_path / "implementer_prompt.txt").read_text()


def test_gate_requires_tests_for_code_changes(make_ctx):
    """Code without tests is rejected until stuck; [quick] tasks are exempt."""
    ctx = gate_on(make_ctx, {"implementer": "code_only"})
    queue(ctx, "Add hello")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.STUCK and "no tests were added" in result.detail

    quick = gate_on(make_ctx, {"implementer": "code_only"})
    queue(quick, "[quick] Add hello")
    [result] = run_queue(quick)
    assert result.outcome is Outcome.PASS


def test_bug_tasks_get_debug_rules_and_must_have_tests(make_ctx, tmp_path):
    """[bug] tasks carry the reproduce-first rules and always need a test, even with [quick]."""
    ctx = gate_on(make_ctx, {"implementer": "code_only"})
    queue(ctx, "[bug] [quick] Fix greeting")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.STUCK
    assert "Reproduce first" in (tmp_path / "implementer_prompt.txt").read_text()


def test_spec_reaches_every_role(repo, make_ctx, tmp_path):
    """The planner, implementer and reviewers all receive the referenced spec."""
    (repo / "docs" / "specs").mkdir(parents=True)
    (repo / "docs" / "specs" / "hello.md").write_text("# Hello spec\nAC: greets")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "spec")
    ctx = make_ctx()
    queue(ctx, "Add hello (spec: docs/specs/hello.md)")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS
    assert "# Hello spec" in (tmp_path / "implementer_prompt.txt").read_text()
    assert {"planner", "implementer", "reviewer_correctness"} <= set(calls(tmp_path))


@pytest.mark.parametrize("mode", ["tdd_good"])
def test_worktree_is_clean_after_gate(make_ctx, mode):
    """The gate restores every file, so the committed change is intact."""
    ctx = gate_on(make_ctx, {"implementer": mode})
    queue(ctx, "Add hello")
    [result] = run_queue(ctx)
    files = subprocess.run(
        ["git", "show", "--name-only", "--format=", result.branch],
        cwd=ctx.cfg.repo_root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert {"app/hello.py", "tests/test_hello.py"} <= set(files)
