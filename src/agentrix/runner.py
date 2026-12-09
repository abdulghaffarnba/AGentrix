"""Works through the task queue: run each task, record the outcome, decide what is next."""

from __future__ import annotations

import logging
from pathlib import Path

from .context import LoopContext
from .notify import notify
from .pipeline import Outcome, TaskPipeline, TaskResult
from .state import TaskStatus, add_tasks, append_progress, next_pending, set_status
from .team import TeamPipeline, available_providers

log = logging.getLogger(__name__)

_STATUS_FOR = {
    Outcome.PASS: TaskStatus.DONE,
    Outcome.STUCK: TaskStatus.STUCK,
    Outcome.BLOCKED: TaskStatus.BLOCKED,
}


def progress_entry(result: TaskResult, repo_root: Path) -> str:
    """Format a task result as a PROGRESS.md entry body."""
    run_dir = (
        result.run_dir.relative_to(repo_root)
        if result.run_dir.is_relative_to(repo_root)
        else result.run_dir
    )
    lines = [
        f"- Branch: `{result.branch}`",
        f"- Attempts: {result.attempts}",
        f"- Run logs: `{run_dir}`",
        f"- Result: {result.detail.strip()}",
    ]
    if result.handoff:
        lines += ["", "Handoff:", result.handoff.strip()]
    return "\n".join(lines)


def make_pipeline(ctx: LoopContext) -> TaskPipeline:
    """Team pipeline when team mode is on and a provider is installed; else the single-agent one."""
    if ctx.cfg.team.enabled and available_providers(ctx):
        return TeamPipeline(ctx)
    return TaskPipeline(ctx)


def run_queue(ctx: LoopContext, max_tasks: int | None = None) -> list[TaskResult]:
    """Process pending tasks until the queue is empty or max_tasks is reached."""
    cfg = ctx.cfg
    pipeline = make_pipeline(ctx)
    results: list[TaskResult] = []

    while max_tasks is None or len(results) < max_tasks:
        task = next_pending(cfg.tasks_file)
        if task is None:
            log.info("No pending tasks left")
            break

        result = pipeline.run(task)
        results.append(result)

        set_status(cfg.tasks_file, task, _STATUS_FOR[result.outcome])
        append_progress(
            cfg.progress_file,
            result.outcome.value,
            task.description,
            progress_entry(result, cfg.repo_root),
        )
        if result.follow_up_tasks:
            added = add_tasks(
                cfg.tasks_file,
                list(result.follow_up_tasks),
                f"split of: {task.description}",
            )
            log.info("Queued %d split tasks", added)
        log.info("%s: %s (%s)", result.outcome.value, task.description, result.branch)

        if result.outcome is not Outcome.PASS:
            notify(
                cfg.webhook_env,
                f"AGentrix {result.outcome.value}: {task.description}\n{result.detail}",
            )

    return results
