"""Standalone commands: one step of the pipeline on demand, without the task queue.

- do: one task through the full pipeline now, without touching tasks.md
- plan: the planner only
- verify: the free gates (checks, docs gate, test-first) on a change, no model calls
- review: correctness, quality and security reviewers on a change
- security: scanners plus the security reviewer on a change, or a full security audit

Review, verify and security work on a throwaway copy of the change (see snapshot.py), so the
checkout is never modified. Their reports go under .agentrix/runs; only `do` writes PROGRESS.md.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from .agents import Job, parse_complexity, parse_verdict
from .checks import run_checks, run_scanners
from .context import LoopContext
from .detect import SUPPORTED_AGENTS, agent_commands
from .docs_gate import check_files, format_issues
from .facts import describe_repo
from .git_ops import tracked_files
from .loop_commands import cmd_audit, preflight
from .pipeline import DIFF_CHARS_FOR_REVIEW, Outcome, TaskPipeline, review_template
from .runner import progress_entry
from .snapshot import Change, change_snapshot
from .state import Task, TaskStatus, append_progress
from .tdd import check_test_first
from .utils import clip, tail

# Which command profile each role uses when --with picks a different agent CLI
ROLE_PROFILE = {
    "planner": "strong",
    "synthesizer": "strong",
    "implementer": "write",
    "doc_writer": "write",
    "auditor": "cheap",
    "reviewer_correctness": "cheap",
    "reviewer_quality": "cheap",
    "reviewer_security": "cheap",
}
REVIEWERS = {
    "correctness": "reviewer_correctness",
    "quality": "reviewer_quality",
    "security": "reviewer_security",
}
BUILD_ROLES = ("planner", "implementer")
NO_SCANS = "Not run."


class StandaloneError(ValueError):
    """Raised for invalid standalone command options."""


@dataclass(frozen=True)
class Finding:
    """One reviewer's answer: whether it ran, its verdict and its notes."""

    role: str
    ran: bool
    approved: bool
    notes: str


@dataclass(frozen=True)
class Report:
    """A standalone check's findings and where the full report was written."""

    findings: tuple[Finding, ...]
    path: Path

    @property
    def approved(self) -> bool:
        """True when every reviewer ran and approved."""
        return all(f.ran and f.approved for f in self.findings)

    @property
    def failed(self) -> bool:
        """True when a reviewer could not run at all."""
        return any(not f.ran for f in self.findings)


def with_agent(
    ctx: LoopContext, agent: str | None, roles: tuple[str, ...], strong: bool = False
) -> LoopContext:
    """Context whose given roles run on another agent CLI; strong upgrades cheap reviewers."""
    if agent is None:
        return ctx
    if agent not in SUPPORTED_AGENTS:
        raise StandaloneError(f"Unknown agent '{agent}'. Use one of: {', '.join(SUPPORTED_AGENTS)}")
    commands = agent_commands(agent, list(ctx.cfg.checks))
    overrides: dict[str, tuple[str, ...]] = {}
    for role in roles:
        profile = ROLE_PROFILE[role]
        if strong and profile == "cheap":
            profile = "strong"
        overrides[role] = tuple(commands[profile])
    return ctx.with_roles(overrides)


def missing_clis(ctx: LoopContext, roles: tuple[str, ...]) -> list[str]:
    """Agent CLIs needed by these roles that are not on PATH."""
    exes = {ctx.cfg.roles[role][0] for role in roles}
    return sorted(exe for exe in exes if shutil.which(exe) is None)


def _clis_missing(ctx: LoopContext, roles: tuple[str, ...]) -> bool:
    missing = missing_clis(ctx, roles)
    if missing:
        print(f"Not on PATH: {', '.join(missing)}. Install it, or pick another agent with --with.")
    return bool(missing)


def parse_reviewers(only: str) -> tuple[str, ...]:
    """Reviewer roles from a comma list such as 'correctness,security' ('' means all three)."""
    names = [n.strip().lower() for n in only.split(",") if n.strip()] or list(REVIEWERS)
    unknown = [n for n in names if n not in REVIEWERS]
    if unknown:
        raise StandaloneError(
            f"Unknown reviewer(s): {', '.join(unknown)}. Use: {', '.join(REVIEWERS)}"
        )
    return tuple(dict.fromkeys(REVIEWERS[n] for n in names))


def review_values(change: Change, task: str) -> dict[str, str]:
    """Prompt values for reviewing a change that did not come from the loop."""
    commits = "\n".join(f"- {c}" for c in change.commits) or "- (uncommitted changes only)"
    return {
        "task": task or "Not given. Infer the intent from the commits and the diff.",
        "context": "None",
        "task_rules": "",
        "plan": f"Not available: standalone review of {change.label}. Commits:\n{commits}",
        "diff": clip(change.diff, DIFF_CHARS_FOR_REVIEW),
    }


def review_change(
    ctx: LoopContext, change: Change, roles: tuple[str, ...], task: str, scans: str = NO_SCANS
) -> list[Finding]:
    """Run the reviewers in parallel on the change and collect their verdicts."""
    values = review_values(change, task)
    jobs = [
        Job(role, role, ctx.prompts.render(review_template(role), scans=scans, **values))
        for role in roles
    ]
    replies = ctx.agents.run_many(jobs, change.worktree)
    findings = []
    for role in roles:
        reply = replies[role]
        if not reply.ok:
            findings.append(Finding(role, False, False, tail(reply.output, 20)))
            continue
        verdict = parse_verdict(reply.output)
        ctx.events.emit("verdict", role=role, approved=verdict.approved, notes=verdict.notes[:600])
        findings.append(Finding(role, True, verdict.approved, verdict.notes))
    return findings


def write_report(
    run_dir: Path, title: str, change: Change, findings: list[Finding], scans: str = ""
) -> Report:
    """Write the findings as markdown in the run folder."""
    report = Report(tuple(findings), run_dir / "report.md")
    lines = [
        f"# {title}",
        "",
        f"- Change: {change.label} (base {change.base[:10]})",
        f"- Files: {len(change.files)}",
        f"- Result: {result_word(report)}",
    ]
    for f in findings:
        state = "did not run" if not f.ran else ("APPROVE" if f.approved else "CHANGES")
        lines += ["", f"## {f.role}: {state}", "", f.notes.strip() or "No notes."]
    if scans and scans != NO_SCANS:
        lines += ["", "## Scanner output", "", scans.strip()]
    report.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def result_word(report: Report) -> str:
    """One word for the overall result."""
    if report.failed:
        return "INCOMPLETE"
    return "APPROVED" if report.approved else "CHANGES REQUESTED"


def print_report(report: Report, repo_root: Path) -> int:
    """Print the verdicts and the report path; exit 0 approved, 1 changes, 2 a reviewer failed."""
    for f in report.findings:
        state = "did not run" if not f.ran else ("APPROVE" if f.approved else "CHANGES")
        print(f"  {f.role}: {state}")
    print(f"\n{result_word(report)}. Full report: {_rel(report.path, repo_root)}")
    if report.failed:
        return 2
    return 0 if report.approved else 1


def _rel(path: Path, root: Path) -> Path:
    return path.relative_to(root) if path.is_relative_to(root) else path


def _nothing_to_check(change: Change) -> bool:
    if change.empty:
        print(f"No changes in {change.label} compared with the base branch. Nothing to check.")
        return True
    print(f"Checking {change.label}: {len(change.files)} files changed.")
    return False


# Commands


def cmd_review(
    ctx: LoopContext,
    ref: str | None,
    base: str | None,
    task: str,
    only: str,
    agent: str | None,
    strong: bool,
) -> int:
    """Review a branch or your working tree with the chosen reviewers, without the loop."""
    roles = parse_reviewers(only)
    ctx = with_agent(ctx, agent, roles, strong)
    if _clis_missing(ctx, roles):
        return 2
    cfg = ctx.cfg
    with change_snapshot(cfg.repo_root, cfg.worktree_dir, base or cfg.base_branch, ref) as change:
        if _nothing_to_check(change):
            return 0
        run_dir = ctx.new_run_dir(f"review {change.label}")
        findings = review_change(ctx, change, roles, task)
        report = write_report(run_dir, "Code review", change, findings)
    return print_report(report, cfg.repo_root)


def cmd_security(
    ctx: LoopContext,
    ref: str | None,
    base: str | None,
    task: str,
    agent: str | None,
    strong: bool,
    full: bool,
) -> int:
    """Security check of a change (scanners plus the security reviewer), or of the whole project."""
    if full:
        ctx = with_agent(ctx, agent, ("auditor", "synthesizer"), strong)
        if _clis_missing(ctx, ("auditor", "synthesizer")):
            return 2
        return cmd_audit(ctx, "security", to_tasks=False)
    roles = ("reviewer_security",)
    ctx = with_agent(ctx, agent, roles, strong)
    if _clis_missing(ctx, roles):
        return 2
    cfg = ctx.cfg
    with change_snapshot(cfg.repo_root, cfg.worktree_dir, base or cfg.base_branch, ref) as change:
        if _nothing_to_check(change):
            return 0
        run_dir = ctx.new_run_dir(f"security {change.label}")
        scans = run_scanners(cfg.audit.scanners, change.worktree, cfg.limits.check_timeout_s)
        scans = scans.strip() or NO_SCANS
        findings = review_change(ctx, change, roles, task, scans)
        report = write_report(run_dir, "Security check", change, findings, scans)
    return print_report(report, cfg.repo_root)


def cmd_verify(ctx: LoopContext, ref: str | None, base: str | None, require_tests: bool) -> int:
    """Run the free gates on a change: checks, docs gate and test-first. No model is called."""
    cfg = ctx.cfg
    timeout = cfg.limits.check_timeout_s
    with change_snapshot(cfg.repo_root, cfg.worktree_dir, base or cfg.base_branch, ref) as change:
        if _nothing_to_check(change):
            return 0
        results: list[tuple[str, bool, str]] = []
        checks = run_checks(cfg.checks, change.worktree, timeout)
        results.append(
            (
                "checks",
                checks.passed,
                "" if checks.passed else f"`{checks.failed_command}`\n{checks.output_tail}",
            )
        )
        if cfg.docs_gate.enabled:
            issues = check_files(
                change.worktree,
                list(change.files),
                cfg.docs_gate.exclude,
                cfg.docs_gate.forbid_comment_patterns,
            )
            results.append(("docs gate", not issues, format_issues(issues) if issues else ""))
        gate = check_test_first(
            change.worktree, change.base, change.files, cfg.test_first, timeout, require_tests
        )
        results.append(("test-first", gate.passed, gate.feedback))
    for name, passed, detail in results:
        print(f"  {name}: {'pass' if passed else 'FAIL'}")
        if detail:
            print("    " + detail.strip().replace("\n", "\n    "))
    ok = all(passed for _, passed, _ in results)
    print("\nAll gates passed." if ok else "\nSome gates failed.")
    return 0 if ok else 1


def cmd_plan(ctx: LoopContext, text: str, agent: str | None, out: Path | None) -> int:
    """Run the planner on a task and print the plan. Nothing is built or queued."""
    ctx = with_agent(ctx, agent, ("planner",))
    if _clis_missing(ctx, ("planner",)):
        return 2
    cfg = ctx.cfg
    task = Task(0, text, TaskStatus.PENDING)
    run_dir = ctx.new_run_dir(f"plan {task.description}")
    prompt = ctx.prompts.render(
        "plan",
        task=task.description,
        context="None",
        task_rules=ctx.prompts.raw("debug").strip() if task.bug else "",
        repo_facts=describe_repo(tracked_files(cfg.repo_root)),
    )
    reply = ctx.agents.run("planner", prompt, cfg.repo_root)
    target = out or run_dir / "plan.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(reply.output, encoding="utf-8")
    if not reply.ok:
        print(f"Planner failed to run.\n{tail(reply.output, 10)}")
        return 2
    print(reply.output.strip())
    print(
        f"\nComplexity: {parse_complexity(reply.output) or 'not given'}. "
        f"Plan saved to {_rel(target, cfg.repo_root)}"
    )
    return 0


def cmd_do(
    ctx: LoopContext, text: str, agent: str | None, review_agent: str | None, strong: bool
) -> int:
    """Run one task through the full pipeline now, outside the queue."""
    ctx = with_agent(ctx, agent, BUILD_ROLES)
    ctx = with_agent(ctx, review_agent, tuple(REVIEWERS.values()), strong)
    cfg = ctx.cfg
    problems = preflight(cfg, BUILD_ROLES + cfg.pipeline.reviewers + cfg.pipeline.reviewers_small)
    if problems:
        print("Preflight failed:\n" + "\n".join(f"  - {p}" for p in problems))
        return 2
    task = Task(0, text, TaskStatus.PENDING)
    result = TaskPipeline(ctx).run(task)
    append_progress(
        cfg.progress_file,
        result.outcome.value,
        f"[instant] {task.description}",
        progress_entry(result, cfg.repo_root),
    )
    print(f"\n{result.outcome.value}: {result.detail.strip()}\nBranch: {result.branch}")
    if result.follow_up_tasks:
        print("\nThe planner suggests splitting it. Run these one at a time:")
        for item in result.follow_up_tasks:
            print(f'  agentrix do "{item}"')
    return 0 if result.outcome is Outcome.PASS else 1
