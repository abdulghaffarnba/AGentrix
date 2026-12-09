"""End-to-end tests in a real git repo with stub agents: pipeline, audit, bootstrap, hooks."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from conftest import calls, git

from agentrix.audit import run_audit
from agentrix.loop_commands import cmd_auto, cmd_bootstrap, cmd_status
from agentrix.pipeline import Outcome
from agentrix.runner import run_queue
from agentrix.state import TaskStatus, read_tasks


def run(*args, **kwargs) -> subprocess.CompletedProcess:
    """subprocess.run that never raises on a non-zero exit."""
    return subprocess.run(*args, check=False, **kwargs)


def queue(ctx, *tasks: str) -> None:
    """Replace the task queue with the given tasks."""
    ctx.cfg.tasks_file.write_text("".join(f"- [ ] {t}\n" for t in tasks))


def branch_has(repo, branch: str, path: str) -> bool:
    """True if path exists on branch."""
    return run(["git", "show", f"{branch}:{path}"], cwd=repo, capture_output=True).returncode == 0


def test_medium_task_passes_with_both_reviewers_and_handoff(repo, make_ctx, tmp_path):
    """Plan, implement, checks, docs gate and two parallel reviewers lead to a commit and a handoff."""
    ctx = make_ctx()
    queue(ctx, "Add hello")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS and result.attempts == 1
    assert branch_has(repo, result.branch, "app/hello.py")
    assert {"reviewer_correctness", "reviewer_quality"} <= set(calls(tmp_path))
    progress = ctx.cfg.progress_file.read_text()
    assert "DONE: Add hello" in progress and "Changed: app/hello.py" in progress
    assert "Changed: app/hello.py" in git(repo, "log", "-1", "--format=%B", result.branch)
    assert read_tasks(ctx.cfg.tasks_file)[0].status is TaskStatus.DONE
    assert not any(ctx.cfg.worktree_dir.iterdir())


def test_small_task_uses_one_reviewer(make_ctx, tmp_path):
    """Small plans get the cheaper review path."""
    ctx = make_ctx({"planner": "small"})
    queue(ctx, "Add hello")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS
    assert "reviewer_quality" not in calls(tmp_path)


def test_quick_task_skips_planner(make_ctx, tmp_path):
    """[quick] tasks never call the planner, even if it would fail."""
    ctx = make_ctx({"planner": "fail"})
    queue(ctx, "[quick] Add hello")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS
    assert "planner" not in calls(tmp_path)


def test_large_task_blocked_before_implementation_and_split_queued(make_ctx, tmp_path):
    """Large plans stop before any implementation tokens are spent; split tasks are queued."""
    ctx = make_ctx({"planner": "large"})
    queue(ctx, "Rewrite everything")
    [result] = run_queue(ctx, max_tasks=1)
    assert result.outcome is Outcome.BLOCKED
    assert "implementer" not in calls(tmp_path)
    texts = [t.text for t in read_tasks(ctx.cfg.tasks_file)]
    assert "Part one of the work" in texts and "Part two of the work" in texts


def test_docs_gate_feedback_then_pass(make_ctx, tmp_path):
    """Missing docstrings are caught deterministically and fixed on the next attempt."""
    ctx = make_ctx({"implementer": "undocumented_then_fixed"})
    queue(ctx, "Add hello")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS and result.attempts == 2
    last_prompt = (tmp_path / "implementer_prompt.txt").read_text()
    assert (
        "Documentation gate failed" in last_prompt
        and "'hello' has no purpose docstring" in last_prompt
    )


def test_reviewer_changes_then_pass(make_ctx):
    """Reviewer feedback goes back to the implementer and the retry passes."""
    ctx = make_ctx({"reviewer_quality": "changes_once"})
    queue(ctx, "Add hello")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS and result.attempts == 2


def test_protected_and_loop_paths_block(repo, make_ctx):
    """Touching secrets or the loop's own files discards the work."""
    for mode in ("protected", "loop_edit"):
        ctx = make_ctx({"implementer": mode})
        queue(ctx, f"Task {mode}")
        [result] = run_queue(ctx)
        assert result.outcome is Outcome.BLOCKED, mode
    assert "agx/" not in git(repo, "branch")


def test_repeated_failure_is_stuck_and_kept(repo, make_ctx):
    """Same check failure twice stops early and keeps the WIP branch."""
    ctx = make_ctx({"implementer": "always_fail"}, checks=("grep -q fixed out.txt",))
    queue(ctx, "Fix output")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.STUCK and result.attempts == 2
    assert branch_has(repo, result.branch, "out.txt")


def test_check_failure_then_pass(make_ctx):
    """A failing check is fed back and the retry passes."""
    ctx = make_ctx({"implementer": "retry"}, checks=("grep -q fixed out.txt",))
    queue(ctx, "Fix output")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS and result.attempts == 2


def test_audit_writes_report_and_skips_missing_scanners(repo, make_ctx):
    """Audit runs scanners and auditors, writes the merged report and extracts tasks."""
    ctx = make_ctx()
    report = run_audit(ctx, repo, repo / "docs" / "AUDIT.md")
    assert report.text.startswith("# Project audit")
    assert report.summary.startswith("Healthy")
    assert len(report.suggested_tasks) == 2
    scans = next(ctx.cfg.runs_dir.glob("*-audit")) / "scanners.md"
    assert "Skipped: tool not available" in scans.read_text()


def test_audit_falls_back_when_synthesis_fails(repo, make_ctx):
    """Raw findings are kept if the synthesizer fails."""
    ctx = make_ctx({"synthesizer": "fail"})
    report = run_audit(ctx, repo, repo / "docs" / "AUDIT.md", ("security",))
    assert "Synthesis failed" in report.text and "no timeout" in report.text


def test_auto_bootstraps_once_then_waits_for_merge(repo, make_ctx, capsys):
    """Missing docs trigger a full audit and docs on a review branch; non-doc edits are reverted."""
    ctx = make_ctx({"doc_writer": "sneaky"})
    assert cmd_auto(ctx, None) == 0
    [branch] = [b.strip(" *") for b in git(repo, "branch").splitlines() if "bootstrap" in b]
    for doc in ("README.md", "docs/ARCHITECTURE.md", "docs/AUDIT.md"):
        assert branch_has(repo, branch, doc), doc
    assert not branch_has(repo, branch, "app/evil.py")
    assert git(repo, "show", f"{branch}:README_SEED.txt") == "seed\n"

    progress = ctx.cfg.progress_file.read_text()
    assert "## Where we are" in progress and "Healthy" in progress and branch in progress
    assert len(read_tasks(ctx.cfg.tasks_file)) >= 2

    # Second run: docs still unmerged, so it waits instead of re-auditing
    assert cmd_bootstrap(ctx, force=False) == 0
    assert "waiting for review" in capsys.readouterr().out
    assert cmd_status(ctx) == 0


def test_hooks(repo):
    """guard_paths blocks protected files from loop.toml; session_start asks for the audit."""
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(repo)}
    guard = repo / ".agentrix" / "hooks" / "guard_paths.py"
    blocked = run(
        [sys.executable, str(guard)],
        input=json.dumps({"tool_input": {"file_path": str(repo / "infra" / "main.tf")}}),
        env=env,
        capture_output=True,
        text=True,
    )
    allowed = run(
        [sys.executable, str(guard)],
        input=json.dumps({"tool_input": {"file_path": str(repo / "src" / "a.py")}}),
        env=env,
        capture_output=True,
        text=True,
    )
    assert blocked.returncode == 2 and allowed.returncode == 0

    start = repo / ".agentrix" / "hooks" / "session_start.py"
    out = run(
        [sys.executable, str(start)],
        env=env,
        input="",
        capture_output=True,
        text=True,
    ).stdout
    assert json.loads(out)["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert "run the agx-project-audit skill" in out
    quiet = run(
        [sys.executable, str(start)],
        env={**env, "AGENTRIX_SKIP_AUDIT": "1"},
        input="",
        capture_output=True,
        text=True,
    ).stdout
    assert quiet == ""


def test_session_hook_only_offers_audit_without_project_config(bare_repo, repo):
    """Global installs offer the audit in unconfigured repos instead of running it."""
    start = repo / ".agentrix" / "hooks" / "session_start.py"
    payload = json.dumps({"cwd": str(bare_repo)})
    env = {k: v for k, v in os.environ.items() if not k.endswith("_PROJECT_DIR")}
    out = run(
        [sys.executable, str(start)],
        env=env,
        input=payload,
        capture_output=True,
        text=True,
    ).stdout
    assert "offer once" in out and "Do not run it unasked" in out
