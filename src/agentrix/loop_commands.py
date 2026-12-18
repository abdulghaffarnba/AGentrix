"""Loop commands behind the CLI: auto, run, audit, bootstrap, docs-check and status."""

from __future__ import annotations

import shutil

from . import git_ops
from .audit import run_audit
from .bootstrap import missing_docs, pending_bootstrap_branch, run_bootstrap
from .config import LoopConfig
from .context import LoopContext
from .docs_gate import check_files, format_issues
from .issues import IssueImportError, fetch_issues, import_issues
from .pipeline import Outcome
from .runner import run_queue
from .state import TaskStatus, add_tasks, append_progress, read_tasks


def preflight(cfg: LoopConfig, roles: tuple[str, ...] | None = None) -> list[str]:
    """Catch setup mistakes before any tokens are spent; roles limits which CLIs are checked."""
    problems = []
    names = cfg.roles if roles is None else roles
    for exe in sorted({cfg.roles[name][0] for name in names} | {"git"}):
        if shutil.which(exe) is None:
            problems.append(f"'{exe}' is not on PATH")
    if cfg.open_pr and shutil.which("gh") is None:
        problems.append("open_pr is true but 'gh' is not on PATH")
    try:
        git_ops.git(["rev-parse", "--verify", "--quiet", cfg.base_branch], cfg.repo_root)
    except git_ops.GitError:
        problems.append(f"Base branch '{cfg.base_branch}' not found")
    return problems


def cmd_status(ctx: LoopContext) -> int:
    """Print docs state, queue counts, the next task and recent log entries."""
    cfg = ctx.cfg
    missing = missing_docs(ctx)
    pending = pending_bootstrap_branch(ctx)
    tasks = read_tasks(cfg.tasks_file)
    counts = {s: sum(t.status is s for t in tasks) for s in TaskStatus}
    print(f"Repo: {cfg.repo_root}")
    print(f"Missing handoff docs: {', '.join(missing) or 'none'}")
    if pending:
        print(f"Bootstrap branch awaiting review: {pending}")
    print(
        f"Tasks: {counts[TaskStatus.PENDING]} pending, {counts[TaskStatus.DONE]} done, "
        f"{counts[TaskStatus.STUCK]} stuck, {counts[TaskStatus.BLOCKED]} blocked"
    )
    nxt = next((t for t in tasks if t.status is TaskStatus.PENDING), None)
    print(f"Next: {nxt.text if nxt else '(queue empty)'}")
    if cfg.progress_file.is_file():
        heads = [
            ln
            for ln in cfg.progress_file.read_text(encoding="utf-8").splitlines()
            if ln.startswith("### ")
        ]
        if heads:
            print("Recent:\n" + "\n".join(f"  {h[4:]}" for h in heads[-5:]))
    return 0


def cmd_docs_check(ctx: LoopContext, files: list[str]) -> int:
    """Run the documentation gate on given files, or on files changed versus the base branch."""
    cfg = ctx.cfg
    targets = files or git_ops.working_changes(cfg.repo_root, cfg.base_branch)
    issues = check_files(
        cfg.repo_root,
        targets,
        cfg.docs_gate.exclude,
        cfg.docs_gate.forbid_comment_patterns,
    )
    if issues:
        print("Documentation gate failed:\n" + format_issues(issues, limit=200))
        return 1
    print(
        f"Documentation gate passed ({len([f for f in targets if f.endswith('.py')])} Python files)."
    )
    return 0


def cmd_audit(ctx: LoopContext, dimensions: str, to_tasks: bool) -> int:
    """Audit the working tree and write the report; optionally queue its suggested tasks."""
    cfg = ctx.cfg
    dims = tuple(d.strip() for d in dimensions.split(",") if d.strip()) or None
    report = run_audit(ctx, cfg.repo_root, cfg.repo_root / cfg.audit.report_file, dims)
    added = add_tasks(cfg.tasks_file, report.suggested_tasks, "audit") if to_tasks else 0
    append_progress(
        cfg.progress_file,
        "AUDIT",
        ", ".join(dims or cfg.audit.dimensions),
        f"- Report: `{cfg.audit.report_file}`\n- Tasks queued: {added}\n\n{report.summary}",
    )
    print(
        f"Audit written to {cfg.audit.report_file}. Suggested tasks: {len(report.suggested_tasks)}, queued: {added}"
    )
    return 0


def cmd_bootstrap(ctx: LoopContext, force: bool) -> int:
    """Full audit plus handoff docs on a review branch."""
    pending = pending_bootstrap_branch(ctx)
    if pending and not force:
        print(
            f"Bootstrap branch '{pending}' is waiting for review. Merge or delete it, then run again."
        )
        return 0
    if not missing_docs(ctx) and not force:
        print(
            "Handoff docs already exist. Use --force to rebuild them, or 'audit' for a fresh audit."
        )
        return 0
    result = run_bootstrap(ctx)
    print(f"\nBootstrap done on branch {result.branch} (commit {result.commit}).")
    print(f"Tasks queued from the audit: {result.tasks_added}")
    if result.reverted:
        print(f"Reverted non-doc edits: {', '.join(result.reverted)}")
    print("Next: review and merge that branch, then run `agentrix run` to work the queue.")
    return 0


def cmd_run(ctx: LoopContext, max_tasks: int | None) -> int:
    """Work the queue and print a summary. Exit 1 if anything needs a human."""
    results = run_queue(ctx, max_tasks)
    counts = {o: sum(r.outcome is o for r in results) for o in Outcome}
    print(
        f"\nLoop finished: {counts[Outcome.PASS]} done, {counts[Outcome.STUCK]} stuck, "
        f"{counts[Outcome.BLOCKED]} blocked. Handoff log: {ctx.cfg.progress_file.relative_to(ctx.cfg.repo_root)}"
    )
    return 0 if counts[Outcome.STUCK] == counts[Outcome.BLOCKED] == 0 else 1


def cmd_auto(ctx: LoopContext, max_tasks: int | None) -> int:
    """Bootstrap when handoff docs are missing; otherwise run the queue."""
    missing = missing_docs(ctx)
    if missing:
        print(f"Missing handoff docs: {', '.join(missing)}. Starting full audit and bootstrap.")
        return cmd_bootstrap(ctx, force=False)
    return cmd_run(ctx, max_tasks)


def cmd_import_issues(ctx: LoopContext, label: str, limit: int, repo: str | None) -> int:
    """Queue open GitHub issues carrying the label as loop tasks."""
    cfg = ctx.cfg
    try:
        issues = fetch_issues(cfg.repo_root, label, limit, repo)
    except IssueImportError as exc:
        print(str(exc))
        return 2
    added, existing = import_issues(cfg.tasks_file, cfg.repo_root / ".agentrix" / "issues", issues)
    print(
        f"Found {len(issues)} open issue(s) labelled '{label}': {added} queued, {existing} already queued."
    )
    if added:
        print("Run `agentrix run` to work them. PRs opened by the loop close their issue on merge.")
    return 0


def cmd_team(ctx: LoopContext, text: str, dry_run: bool) -> int:
    """Run one task with the multi-provider team, or show its allocation with --dry-run."""
    from .runner import progress_entry
    from .state import Task as QueueTask
    from .team import TeamPipeline, available_providers

    if not ctx.cfg.providers:
        print("Team mode has no providers in loop.toml yet. Run: agentrix install --team")
        return 2
    providers = available_providers(ctx)
    if not providers:
        print("No configured provider CLI is installed. Run `agentrix doctor`.")
        return 2
    task = QueueTask(0, text, TaskStatus.PENDING)
    pipeline = TeamPipeline(ctx, providers)
    print(f"Providers: {', '.join(providers)}. Planner: {pipeline.planner_name}.")
    if dry_run:
        complexity, plan, detail = pipeline.plan_only(task)
        if plan is None:
            print(f"Not allocated ({complexity}): {detail}")
            return 1
        print(f"Complexity: {complexity}\n\n{plan.summary()}")
        return 0
    result = pipeline.run(task)
    append_progress(
        ctx.cfg.progress_file,
        result.outcome.value,
        f"[team] {task.description}",
        progress_entry(result, ctx.cfg.repo_root),
    )
    print(f"\n{result.outcome.value}: {result.detail}\nBranch: {result.branch}")
    if pipeline.team_plan is not None:
        print(f"\n{pipeline.team_plan.summary()}")
    return 0 if result.outcome is Outcome.PASS else 1
