"""Standalone commands: do, plan, verify, review and security, run outside the task queue."""

from __future__ import annotations

import pytest
from conftest import calls, git

from agentrix.cli import build_parser
from agentrix.standalone import (
    StandaloneError,
    cmd_do,
    cmd_plan,
    cmd_review,
    cmd_security,
    cmd_verify,
    parse_reviewers,
    with_agent,
)

DOCUMENTED = '"""Greeting."""\n\n\ndef hello() -> str:\n    """Say hi."""\n    return "hi"\n'
UNDOCUMENTED = "def hello():\n    return 'hi'\n"


def status(repo) -> str:
    """Porcelain status, to prove a command left the checkout alone."""
    return git(repo, "status", "--porcelain")


def worktrees(repo) -> int:
    """Number of git worktrees, including the main checkout."""
    return git(repo, "worktree", "list").count("\n")


def test_review_working_tree_includes_uncommitted_and_untracked(make_ctx, repo, tmp_path):
    """Uncommitted edits and new files are reviewed, and the checkout is left untouched."""
    (repo / "README_SEED.txt").write_text("seed\nedited by codex\n")
    (repo / "app").mkdir()
    (repo / "app" / "new.py").write_text(DOCUMENTED)
    before = status(repo)

    code = cmd_review(make_ctx(), None, None, "Greet users", "correctness,quality", None, False)

    assert code == 0
    assert sorted(calls(tmp_path)) == ["reviewer_correctness", "reviewer_quality"]
    prompt = (tmp_path / "reviewer_correctness_prompt.txt").read_text()
    assert "app/new.py" in prompt and "edited by codex" in prompt and "Greet users" in prompt
    assert status(repo) == before
    assert worktrees(repo) == 1
    reports = list((repo / ".agentrix" / "runs").glob("*/report.md"))
    assert len(reports) == 1 and "APPROVED" in reports[0].read_text()


def test_review_branch_uses_merge_base_and_commit_subjects(make_ctx, repo, tmp_path):
    """A branch is reviewed against where it split from base, with its commits as intent."""
    git(repo, "switch", "-q", "-c", "feature")
    (repo / "feature.py").write_text(DOCUMENTED)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Add the greeting feature")
    git(repo, "switch", "-q", "main")
    (repo / "main_only.txt").write_text("later on main\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Unrelated main commit")

    code = cmd_review(make_ctx(), "feature", None, "", "correctness", None, False)

    assert code == 0 and calls(tmp_path) == ["reviewer_correctness"]
    prompt = (tmp_path / "reviewer_correctness_prompt.txt").read_text()
    assert "feature.py" in prompt and "Add the greeting feature" in prompt
    assert "main_only.txt" not in prompt
    assert git(repo, "branch", "--show-current").strip() == "main"


def test_review_requesting_changes_exits_one(make_ctx, repo):
    """A CHANGES verdict gives exit code 1 and lands in the report."""
    (repo / "x.py").write_text(DOCUMENTED)
    ctx = make_ctx({"reviewer_correctness": "changes_once"})
    assert cmd_review(ctx, None, None, "", "correctness", None, False) == 1
    report = next((repo / ".agentrix" / "runs").glob("*/report.md")).read_text()
    assert "CHANGES REQUESTED" in report and "add input validation" in report


def test_nothing_to_review_calls_no_agent(make_ctx, repo, tmp_path):
    """With no changes, no agent runs and no tokens are spent."""
    assert cmd_review(make_ctx(), None, None, "", "correctness,quality", None, False) == 0
    assert calls(tmp_path) == []


def test_security_runs_scanners_and_only_the_security_reviewer(make_ctx, repo, tmp_path):
    """Scanner output reaches the security reviewer and the report."""
    (repo / "api.py").write_text(DOCUMENTED)
    assert cmd_security(make_ctx(), None, None, "", None, False, full=False) == 0
    assert calls(tmp_path) == ["reviewer_security"]
    prompt = (tmp_path / "reviewer_security_prompt.txt").read_text()
    assert "SECURITY reviewer" in prompt and "scanner-ok" in prompt and "api.py" in prompt
    report = next((repo / ".agentrix" / "runs").glob("*/report.md")).read_text()
    assert "Security check" in report and "scanner-ok" in report


def test_security_full_runs_a_security_audit(make_ctx, repo, tmp_path):
    """--full audits the whole project for security only."""
    assert cmd_security(make_ctx(), None, None, "", None, False, full=True) == 0
    assert calls(tmp_path) == ["auditor", "synthesizer"]
    assert (repo / "docs" / "AUDIT.md").is_file()


def test_verify_runs_free_gates_without_any_agent(make_ctx, repo, tmp_path, capsys):
    """Checks and the docs gate run on the change; no model is called."""
    (repo / "good.py").write_text(DOCUMENTED)
    assert cmd_verify(make_ctx(), None, None, require_tests=False) == 0
    (repo / "bad.py").write_text(UNDOCUMENTED)
    assert cmd_verify(make_ctx(), None, None, require_tests=False) == 1
    assert "docs gate: FAIL" in capsys.readouterr().out
    assert calls(tmp_path) == []
    assert worktrees(repo) == 1


def test_verify_reports_a_failing_check(make_ctx, repo):
    """A failing project check fails verify."""
    (repo / "good.py").write_text(DOCUMENTED)
    assert cmd_verify(make_ctx(checks=("false",)), None, None, require_tests=False) == 1


def test_plan_prints_and_saves_without_building(make_ctx, repo, tmp_path, capsys):
    """Only the planner runs; the plan is saved and nothing in the repo changes."""
    before = status(repo)
    out = repo / ".agentrix" / "runs" / "my-plan.md"
    assert cmd_plan(make_ctx(), "[bug] Fix the greeting", None, out) == 0
    assert calls(tmp_path) == ["planner"]
    assert "COMPLEXITY" in out.read_text()
    assert "Complexity: medium" in capsys.readouterr().out
    assert status(repo) == before


def test_do_runs_one_task_without_touching_the_queue(make_ctx, repo, tmp_path):
    """An instant task goes through the whole pipeline; tasks.md is not read or changed."""
    tasks = repo / ".agentrix" / "tasks.md"
    queue = tasks.read_text()
    assert cmd_do(make_ctx(), "Add a hello function", None, None, False) == 0
    assert tasks.read_text() == queue
    assert calls(tmp_path)[:2] == ["planner", "implementer"]
    progress = (repo / "docs" / "PROGRESS.md").read_text()
    assert "DONE: [instant] Add a hello function" in progress


def test_do_prints_split_suggestions_for_large_tasks(make_ctx, repo, capsys):
    """A large task is blocked and the suggested parts are printed, not queued."""
    tasks = repo / ".agentrix" / "tasks.md"
    queue = tasks.read_text()
    assert cmd_do(make_ctx({"planner": "large"}), "Rewrite everything", None, None, False) == 1
    out = capsys.readouterr().out
    assert 'agentrix do "Part one of the work"' in out
    assert tasks.read_text() == queue


def test_with_agent_swaps_role_commands(make_ctx):
    """--with points the chosen roles at another CLI; --strong upgrades cheap reviewers."""
    ctx = make_ctx()
    swapped = with_agent(ctx, "codex", ("implementer", "reviewer_quality"))
    assert swapped.cfg.roles["implementer"][:4] == ("codex", "exec", "--sandbox", "workspace-write")
    assert swapped.cfg.roles["reviewer_quality"][:4] == ("codex", "exec", "--sandbox", "read-only")
    assert swapped.cfg.roles["planner"] == ctx.cfg.roles["planner"]
    strong = with_agent(ctx, "claude", ("reviewer_correctness",), strong=True)
    assert "opus" in strong.cfg.roles["reviewer_correctness"]
    assert with_agent(ctx, None, ("planner",)) is ctx
    with pytest.raises(StandaloneError):
        with_agent(ctx, "copilot", ("planner",))


def test_parse_reviewers():
    """Reviewer names map to roles; unknown names are rejected."""
    assert parse_reviewers("") == (
        "reviewer_correctness",
        "reviewer_quality",
        "reviewer_security",
    )
    assert parse_reviewers("security, correctness") == ("reviewer_security", "reviewer_correctness")
    with pytest.raises(StandaloneError):
        parse_reviewers("style")


def test_cli_parses_standalone_commands():
    """The new subcommands and their options parse as documented."""
    parser = build_parser()
    args = parser.parse_args(["review", "feature", "--with", "claude", "--only", "security"])
    assert (args.ref, args.agent, args.only) == ("feature", "claude", "security")
    args = parser.parse_args(["do", "Fix it", "--with", "codex", "--review-with", "claude"])
    assert (args.task, args.agent, args.review_agent) == ("Fix it", "codex", "claude")
    args = parser.parse_args(["security", "--full"])
    assert args.full and args.ref is None
    args = parser.parse_args(["verify", "--require-tests"])
    assert args.require_tests


def test_install_adds_security_reviewer_and_review_skill(repo):
    """Every agent gets the security reviewer, and the review skill is installed."""
    for path in (
        ".claude/agents/agx-security-reviewer.md",
        ".gemini/agents/agx-security-reviewer.md",
        ".codex/agents/agx-security-reviewer.toml",
        ".claude/skills/agx-review/SKILL.md",
        ".agents/skills/agx-review/SKILL.md",
    ):
        assert (repo / path).is_file(), path
    assert "agx-review" in (repo / "AGENTS.md").read_text()
