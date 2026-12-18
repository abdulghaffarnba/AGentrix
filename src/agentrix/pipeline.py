"""One task through the full pipeline: plan, implement, verify, review, decide.

Cheap deterministic gates run before expensive model reviews, so failures cost as little as possible.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from . import COMMIT_TRAILER, git_ops
from .agents import Job, extract_section, extract_tasks, parse_complexity, parse_verdict
from .checks import run_checks
from .context import LoopContext
from .docs_gate import check_files, format_issues
from .facts import describe_repo
from .guards import protected_hits
from .state import Task
from .tdd import check_test_first
from .utils import clip, fingerprint, slugify, tail, utc_stamp

log = logging.getLogger(__name__)

QUICK_PLAN = "Quick task: no separate plan. Make the smallest correct change, with a test if behaviour changes."
DIFF_CHARS_FOR_REVIEW = 60_000
# The loop has already run the project's checks; scanners run only in standalone security checks
LOOP_SCANS = "Not run here; the project's checks passed before this review."


class Outcome(str, Enum):
    """Final state of a task."""

    PASS = "DONE"
    STUCK = "STUCK"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class TaskResult:
    """What happened to a task, with everything needed for the handoff log."""

    outcome: Outcome
    branch: str
    attempts: int
    detail: str
    run_dir: Path
    handoff: str = ""
    follow_up_tasks: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class _Attempt:
    # Either a final outcome, or feedback (plus a failure key) for the next attempt
    final: Outcome | None
    feedback: str = ""
    key: str = ""
    detail: str = ""
    handoff: str = ""


def review_template(role: str) -> str:
    """Prompt template for a reviewer role: reviewer_<x> uses review_<x>.md."""
    return role.replace("reviewer_", "review_", 1)


class TaskPipeline:
    """Runs a single task in its own worktree and returns a TaskResult."""

    def __init__(self, ctx: LoopContext) -> None:
        self.ctx = ctx
        self.cfg = ctx.cfg
        self._trailer = COMMIT_TRAILER if ctx.cfg.commit_trailer else ""

    def run(self, task: Task) -> TaskResult:
        """Plan, implement with retries, and finalise the branch."""
        run_dir = self.ctx.new_run_dir(task.description)
        branch = git_ops.unique_branch(
            self.cfg.repo_root,
            f"{self.cfg.branch_prefix}/{slugify(task.description)}-{utc_stamp()}",
        )
        worktree = self.cfg.worktree_dir / branch.replace("/", "__")
        git_ops.create_worktree(self.cfg.repo_root, worktree, branch, self.cfg.base_branch)
        log.info("Task on %s: %s", branch, task.description)

        self._values = self._task_values(task, worktree)
        events = self.ctx.events
        events.emit(
            "task_start", task=task.description, branch=branch, quick=task.quick, bug=task.bug
        )
        try:
            plan, complexity, early = self._plan(task, worktree, run_dir, branch)
            if early is not None:
                return self._announce(self._finalise(task, worktree, early))
            reviewers = (
                self.cfg.pipeline.reviewers_small
                if complexity == "small"
                else self.cfg.pipeline.reviewers
            )
            result = self._build(task, plan, reviewers, worktree, run_dir, branch)
            return self._announce(self._finalise(task, worktree, result))
        except Exception:
            log.exception("Loop error; worktree kept for inspection at %s", worktree)
            raise

    def _announce(self, result: TaskResult) -> TaskResult:
        """Tell the office how the task ended."""
        self.ctx.events.emit(
            "task_end",
            outcome=result.outcome.value,
            detail=tail(result.detail, 6),
            branch=result.branch,
            follow_up=list(result.follow_up_tasks),
        )
        return result

    def _gate(self, name: str, passed: bool, detail: str = "") -> None:
        """Report one gate result to the office."""
        self.ctx.events.emit("gate", gate=name, passed=passed, detail=tail(detail, 8))

    def _task_values(self, task: Task, worktree: Path) -> dict[str, str]:
        """Prompt values shared by every role: the task, its context, and task-type rules."""
        return {
            "task": task.description,
            "context": task_context(task, worktree, self.cfg.repo_root) or "None",
            "task_rules": self.ctx.prompts.raw("debug").strip() if task.bug else "",
        }

    def _plan(
        self, task: Task, worktree: Path, run_dir: Path, branch: str
    ) -> tuple[str, str, TaskResult | None]:
        if task.quick:
            (run_dir / "plan.md").write_text(QUICK_PLAN, encoding="utf-8")
            return QUICK_PLAN, "small", None

        facts = describe_repo(git_ops.tracked_files(worktree))
        prompt = self.ctx.prompts.render("plan", repo_facts=facts, **self._values)
        reply = self.ctx.agents.run("planner", prompt, worktree)
        (run_dir / "plan.md").write_text(reply.output, encoding="utf-8")

        if not reply.ok:
            return (
                "",
                "",
                TaskResult(
                    Outcome.STUCK,
                    branch,
                    0,
                    f"Planner failed to run.\n{tail(reply.output, 10)}",
                    run_dir,
                ),
            )

        complexity = parse_complexity(reply.output) or "medium"
        log.info("Planner rated the task %s", complexity)
        self.ctx.events.emit("plan", complexity=complexity)
        if complexity == "large" and self.cfg.pipeline.block_large:
            split = tuple(extract_tasks(reply.output, "Split"))
            detail = "Planner rated this task large; no code was written."
            if split:
                detail += " Split tasks were added to the queue."
            return (
                "",
                complexity,
                TaskResult(Outcome.BLOCKED, branch, 0, detail, run_dir, follow_up_tasks=split),
            )
        return reply.output, complexity, None

    def _build(
        self,
        task: Task,
        plan: str,
        reviewers: tuple[str, ...],
        worktree: Path,
        run_dir: Path,
        branch: str,
    ) -> TaskResult:
        max_tries = self.cfg.limits.max_tries
        feedback, last_key = "", ""
        for attempt in range(1, max_tries + 1):
            step = self._attempt(task, plan, reviewers, worktree, run_dir, attempt, feedback)
            if step.final is not None:
                return TaskResult(step.final, branch, attempt, step.detail, run_dir, step.handoff)
            self.ctx.events.emit("feedback", attempt=attempt, text=tail(step.feedback, 12))
            # The same failure twice means the agent is circling; stop paying for it
            if step.key and step.key == last_key:
                return TaskResult(
                    Outcome.STUCK,
                    branch,
                    attempt,
                    f"Same failure repeated.\n{tail(step.feedback, 15)}",
                    run_dir,
                )
            log.info("Attempt %d rejected; retrying with feedback", attempt)
            feedback, last_key = step.feedback, step.key
        return TaskResult(
            Outcome.STUCK,
            branch,
            max_tries,
            f"Retry limit reached.\n{tail(feedback, 15)}",
            run_dir,
        )

    def _attempt(
        self,
        task: Task,
        plan: str,
        reviewers: tuple[str, ...],
        worktree: Path,
        run_dir: Path,
        attempt: int,
        feedback: str,
    ) -> _Attempt:
        cfg, ctx = self.cfg, self.ctx
        base = cfg.base_branch

        # Implement
        note = (
            "Your previous attempt was rejected. Fix exactly this; do not start over:\n" + feedback
            if feedback
            else ""
        )
        prompt = ctx.prompts.render(
            "implement",
            plan=plan,
            attempt=str(attempt),
            max_tries=str(cfg.limits.max_tries),
            feedback=note,
            **self._values,
        )
        reply = ctx.agents.run("implementer", prompt, worktree)
        (run_dir / f"attempt{attempt}-implementer.log").write_text(reply.output, encoding="utf-8")
        if reply.timed_out:
            return _Attempt(None, "Your run timed out. Make a smaller, focused change.", "timeout")

        # Guards: hard rules first
        files = git_ops.changed_files(worktree, base)
        hits = protected_hits(files, cfg.worktree_protected)
        self._gate("guards", not hits, ", ".join(hits))
        if hits:
            return _Attempt(Outcome.BLOCKED, detail=f"Touched protected paths: {', '.join(hits)}")
        if not files:
            if not reply.ok:
                return _Attempt(
                    Outcome.STUCK,
                    detail=f"Implementer failed to run.\n{tail(reply.output, 10)}",
                )
            return _Attempt(None, "No files were changed. Implement the plan.", "no-change")
        size = git_ops.diff_line_count(worktree, base)
        if size > cfg.limits.max_diff_lines:
            return _Attempt(
                Outcome.BLOCKED,
                detail=f"Diff is {size} lines (limit {cfg.limits.max_diff_lines}). Split the task.",
            )

        # Deterministic checks: free compared with a model review
        report = run_checks(cfg.checks, worktree, cfg.limits.check_timeout_s)
        self._gate("checks", report.passed, "" if report.passed else report.output_tail)
        if not report.passed:
            text = f"Check failed: `{report.failed_command}`\n{report.output_tail}"
            return _Attempt(None, text, fingerprint(report.failed_command + report.output_tail))

        if cfg.docs_gate.enabled:
            issues = check_files(
                worktree,
                files,
                cfg.docs_gate.exclude,
                cfg.docs_gate.forbid_comment_patterns,
            )
            self._gate("docs", not issues, format_issues(issues) if issues else "")
            if issues:
                text = "Documentation gate failed:\n" + format_issues(issues)
                return _Attempt(None, text, fingerprint(text))

        # Test-first: new tests must fail on the old code ([quick] tasks may skip tests)
        gate = check_test_first(
            worktree,
            base,
            files,
            cfg.test_first,
            cfg.limits.check_timeout_s,
            tests_required=task.bug or not task.quick,
        )
        self._gate("test-first", gate.passed, gate.feedback)
        if not gate.passed:
            return _Attempt(None, gate.feedback, fingerprint(gate.feedback))

        # Independent reviewers, in parallel
        diff = clip(git_ops.diff_text(worktree, base), DIFF_CHARS_FOR_REVIEW)
        jobs = [
            Job(
                r,
                r,
                ctx.prompts.render(
                    review_template(r), plan=plan, diff=diff, scans=LOOP_SCANS, **self._values
                ),
            )
            for r in reviewers
        ]
        replies = ctx.agents.run_many(jobs, worktree)

        rejections: list[str] = []
        for role, rev in replies.items():
            (run_dir / f"attempt{attempt}-{role}.log").write_text(rev.output, encoding="utf-8")
            if not rev.ok:
                return _Attempt(
                    Outcome.STUCK,
                    detail=f"Reviewer {role} failed to run.\n{tail(rev.output, 10)}",
                )
            verdict = parse_verdict(rev.output)
            self.ctx.events.emit(
                "verdict", role=role, approved=verdict.approved, notes=verdict.notes[:600]
            )
            if not verdict.approved:
                rejections.append(f"{role} requested changes:\n{verdict.notes}")
        if rejections:
            text = "\n\n".join(rejections)
            return _Attempt(None, text, fingerprint(text))

        handoff = extract_section(reply.output, "Handoff")
        return _Attempt(
            Outcome.PASS,
            detail=f"{len(files)} files, {size} lines changed",
            handoff=handoff,
        )

    def _finalise(self, task: Task, worktree: Path, result: TaskResult) -> TaskResult:
        repo = self.cfg.repo_root
        if result.handoff:
            (result.run_dir / "handoff.md").write_text(result.handoff, encoding="utf-8")

        if result.outcome is Outcome.PASS:
            sha = git_ops.commit(
                worktree,
                f"agx: {task.description}"[:72],
                f"Task: {task.description}\n\n{result.handoff}",
                self._trailer,
            )
            detail = f"{result.detail}, commit {sha}"
            if self.cfg.open_pr:
                url = git_ops.push_and_open_pr(
                    worktree,
                    result.branch,
                    self.cfg.base_branch,
                    title=f"agx: {task.description}"[:72],
                    body=pr_body(task, result.handoff),
                )
                detail += f", PR {url}"
            git_ops.remove_worktree(repo, worktree, result.branch, delete_branch=False)
            return _replace_detail(result, detail)

        if result.outcome is Outcome.STUCK:
            # Keep the partial work on its branch so a human can continue it
            git_ops.commit(
                worktree,
                f"agx WIP (stuck): {task.description}"[:72],
                trailer=self._trailer,
            )
            git_ops.remove_worktree(repo, worktree, result.branch, delete_branch=False)
            return result

        # BLOCKED: nothing worth keeping, or a hard rule was broken
        git_ops.remove_worktree(repo, worktree, result.branch, delete_branch=True)
        return _replace_detail(result, result.detail, branch="(discarded)")


def _replace_detail(result: TaskResult, detail: str, branch: str | None = None) -> TaskResult:
    return TaskResult(
        result.outcome,
        branch or result.branch,
        result.attempts,
        detail,
        result.run_dir,
        result.handoff,
        result.follow_up_tasks,
    )


def task_context(task: Task, worktree: Path, repo_root: Path) -> str:
    """Spec or issue text referenced by the task, or '' when it references neither."""
    parts: list[str] = []
    if task.spec_path:
        for root in (worktree, repo_root):
            spec = root / task.spec_path
            if spec.is_file():
                parts.append(f"Spec ({task.spec_path}):\n{spec.read_text(encoding='utf-8')}")
                break
        else:
            parts.append(f"Spec {task.spec_path} was referenced but not found.")
    if task.issue_number is not None:
        issue = repo_root / ".agentrix" / "issues" / f"{task.issue_number}.md"
        if issue.is_file():
            parts.append(f"GitHub issue #{task.issue_number}:\n{issue.read_text(encoding='utf-8')}")
    return "\n\n".join(parts)


def pr_body(task: Task, handoff: str) -> str:
    """Pull request description: task, handoff, and a closing reference to its issue."""
    body = f"Task: {task.description}\n\n## Handoff\n{handoff}"
    if task.issue_number is not None:
        body += f"\n\nCloses #{task.issue_number}"
    return body
