"""Team pipeline: one task, several providers, parallel work packages.

Flow per task:
1. The planner (best available provider for planning) writes the plan and an allocation.
2. team_plan validates it: providers that exist, no cycles, no two parallel packages on one file.
3. Each wave of packages runs in parallel, every package in its own worktree, within a global
   cap and a per-provider cap. Finished packages are merged into the task branch.
4. The merged change goes through the same gates as any task: guards, checks, docs gate,
   test-first gate, then reviewers allocated to providers that did not write the code.
5. Feedback from failed gates goes to the main implementer, as in the single-agent pipeline.
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import git_ops
from .agents import (
    AgentReply,
    AgentRunner,
    extract_section,
    extract_tasks,
    parse_complexity,
    render_cmd,
)
from .context import LoopContext
from .facts import describe_repo
from .pipeline import Outcome, TaskPipeline, TaskResult
from .providers import Provider
from .state import Task
from .team_plan import TeamPlan, WorkPackage, build_team_plan
from .utils import run_command, tail

log = logging.getLogger(__name__)

# Review roles used by the shared gates, mapped to the allocation's review kinds
REVIEW_ROLES = {"correctness": "reviewer_correctness", "quality": "reviewer_quality"}


@dataclass(frozen=True)
class PackageResult:
    """What one package run produced."""

    package: WorkPackage
    output: str
    ok: bool
    timed_out: bool
    merged: bool
    branch: str = ""
    note: str = ""


def available_providers(ctx: LoopContext) -> list[str]:
    """Configured providers whose CLI is installed, in preference order for coding."""
    names = [p.name for p in ctx.cfg.providers.values() if p.available]
    return ctx.cfg.team.ranked("code", names)


def describe_providers(providers: list[Provider]) -> str:
    """Bullet list of providers and their strengths for the allocation prompt."""
    return "\n".join(
        f"- {p.name}: {', '.join(p.strengths) or 'general coding'} (up to {p.max_parallel} at once)"
        for p in providers
    )


class TeamPipeline(TaskPipeline):
    """TaskPipeline that plans an allocation and builds work packages in parallel."""

    def __init__(self, ctx: LoopContext, providers: list[str] | None = None) -> None:
        super().__init__(ctx)
        self.available = providers if providers is not None else available_providers(ctx)
        if not self.available:
            raise RuntimeError(
                "Team mode needs at least one installed provider (claude, codex, gemini)"
            )
        self.planner_name = self._planner_name()
        self.team_plan: TeamPlan | None = None
        self._caps = {
            name: threading.Semaphore(ctx.cfg.providers[name].max_parallel)
            for name in self.available
        }

    def _planner_name(self) -> str:
        chosen = self.cfg.team.planner
        if chosen != "auto" and chosen in self.available:
            return chosen
        return self.cfg.team.ranked("plan", self.available)[0]

    def _provider(self, name: str) -> Provider:
        return self.cfg.providers[name]

    # Planning

    def _plan(
        self, task: Task, worktree: Path, run_dir: Path, branch: str
    ) -> tuple[str, str, TaskResult | None]:
        if task.quick:
            # Quick tasks: no planning call; one package for the preferred coder
            self.team_plan = build_team_plan(
                "", self.cfg.team, self.available, "small", task.description
            )
            self._use_allocation(self.team_plan)
            return super()._plan(task, worktree, run_dir, branch)

        facts = describe_repo(git_ops.tracked_files(worktree))
        prompt = self.ctx.prompts.render("plan", repo_facts=facts, **self._values)
        prompt += "\n\n" + self.ctx.prompts.render(
            "team_allocation",
            providers=describe_providers([self._provider(n) for n in self.available]),
            max_packages=str(self.cfg.team.max_packages),
        )
        planner = AgentRunner(
            {"planner": self._provider(self.planner_name).strong},
            self.cfg.limits.agent_timeout_s,
            1,
        )
        reply = planner.run("planner", prompt, worktree)
        (run_dir / "plan.md").write_text(reply.output, encoding="utf-8")
        if not reply.ok:
            return (
                "",
                "",
                TaskResult(
                    Outcome.STUCK,
                    branch,
                    0,
                    f"Planner ({self.planner_name}) failed to run.\n{tail(reply.output, 10)}",
                    run_dir,
                ),
            )

        complexity = parse_complexity(reply.output) or "medium"
        early = self._blocked_if_large(reply.output, complexity, branch, run_dir)
        if early is not None:
            return "", complexity, early

        self.team_plan = build_team_plan(
            reply.output, self.cfg.team, self.available, complexity, task.description
        )
        (run_dir / "allocation.md").write_text(
            f"Planner: {self.planner_name}\n\n{self.team_plan.summary()}\n", encoding="utf-8"
        )
        log.info("Allocation:\n%s", self.team_plan.summary())
        self._use_allocation(self.team_plan)
        return reply.output, complexity, None

    def plan_only(self, task: Task) -> tuple[str, TeamPlan | None, str]:
        """Plan and allocate without building (dry run). Returns (complexity, plan, planner output)."""
        run_dir = self.ctx.new_run_dir(f"team-plan-{task.description}")
        self._values = self._task_values(task, self.cfg.repo_root)
        _, complexity, early = self._plan(task, self.cfg.repo_root, run_dir, "(dry run)")
        if early is not None:
            return complexity or "large", None, early.detail
        return complexity, self.team_plan, (run_dir / "plan.md").read_text(encoding="utf-8")

    def _blocked_if_large(
        self, output: str, complexity: str, branch: str, run_dir: Path
    ) -> TaskResult | None:
        if complexity != "large" or not self.cfg.pipeline.block_large:
            return None
        split = tuple(extract_tasks(output, "Split"))
        detail = "Planner rated this task large; no code was written."
        if split:
            detail += " Split tasks were added to the queue."
        return TaskResult(Outcome.BLOCKED, branch, 0, detail, run_dir, follow_up_tasks=split)

    def _use_allocation(self, plan: TeamPlan) -> None:
        """Point the shared gates' roles at the allocated providers."""
        main = self._provider(plan.main_provider)
        roles = dict(self.cfg.roles)
        roles["planner"] = self._provider(self.planner_name).strong
        roles["implementer"] = main.write
        for kind, role in REVIEW_ROLES.items():
            roles[role] = self._provider(plan.reviewers[kind]).cheap
        self.agents = AgentRunner(
            roles, self.cfg.limits.agent_timeout_s, self.cfg.limits.max_parallel
        )

    def _reviewers(self, complexity: str) -> tuple[str, ...]:
        # Small tasks: one reviewer from another provider; otherwise both review kinds
        if complexity == "small":
            return (REVIEW_ROLES["correctness"],)
        return tuple(REVIEW_ROLES.values())

    # Building

    def _implement(
        self, plan: str, worktree: Path, run_dir: Path, attempt: int, note: str
    ) -> AgentReply:
        # Packages on the first attempt; feedback rounds go to the main implementer
        if attempt == 1 and self.team_plan is not None:
            return self._run_waves(plan, worktree, run_dir)
        return super()._implement(plan, worktree, run_dir, attempt, note)

    def _run_waves(self, plan: str, worktree: Path, run_dir: Path) -> AgentReply:
        assert self.team_plan is not None
        branch = git_ops.git(["rev-parse", "--abbrev-ref", "HEAD"], worktree).strip()
        results: list[PackageResult] = []
        merged: list[str] = []
        for number, wave in enumerate(self.team_plan.waves, 1):
            log.info("Wave %d: %s", number, ", ".join(f"{p.id}@{p.provider}" for p in wave))
            workers = min(self.cfg.limits.max_parallel, len(wave))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [
                    pool.submit(
                        self._run_package, pkg, plan, worktree, branch, run_dir, list(merged)
                    )
                    for pkg in wave
                ]
                wave_results = [f.result() for f in futures]
            # Merge one at a time; a conflicting package is rebuilt on top of the merged work
            for result in wave_results:
                result = self._merge(result, plan, worktree, branch, run_dir, merged)
                results.append(result)
                if result.merged:
                    merged.append(result.package.title)
        return self._combined_reply(results, run_dir)

    def _package_prompt(self, pkg: WorkPackage, plan: str, done: list[str]) -> str:
        base = self.ctx.prompts.render(
            "implement",
            plan=plan,
            attempt="1",
            max_tries=str(self.cfg.limits.max_tries),
            feedback="",
            **self._values,
        )
        if len(self.team_plan.packages if self.team_plan else []) == 1:
            return base
        return (
            base
            + "\n\n"
            + self.ctx.prompts.render(
                "team_package",
                package_title=pkg.title,
                package_id=pkg.id,
                package_instructions=pkg.instructions or "See the plan.",
                package_files=", ".join(pkg.files) or "(not declared; keep the change small)",
                package_done=", ".join(done) or "nothing yet",
            )
        )

    def _run_agent(self, pkg: WorkPackage, prompt: str, cwd: Path) -> tuple[str, bool, bool]:
        provider = self._provider(pkg.provider)
        with self._caps[pkg.provider]:
            result = run_command(
                render_cmd(provider.write, prompt), cwd, self.cfg.limits.agent_timeout_s
            )
        return result.output, result.ok, result.timed_out

    def _run_package(
        self,
        pkg: WorkPackage,
        plan: str,
        worktree: Path,
        branch: str,
        run_dir: Path,
        done: list[str],
    ) -> PackageResult:
        prompt = self._package_prompt(pkg, plan, done)
        if len(self.team_plan.packages if self.team_plan else []) == 1:
            output, ok, timed_out = self._run_agent(pkg, prompt, worktree)
            (run_dir / f"package-{pkg.id}-{pkg.provider}.log").write_text(output, encoding="utf-8")
            return PackageResult(pkg, output, ok, timed_out, merged=True)

        pkg_branch = git_ops.unique_branch(self.cfg.repo_root, f"{branch}--{pkg.id}")
        pkg_tree = self.cfg.worktree_dir / pkg_branch.replace("/", "__")
        git_ops.create_worktree(self.cfg.repo_root, pkg_tree, pkg_branch, branch)
        try:
            output, ok, timed_out = self._run_agent(pkg, prompt, pkg_tree)
            (run_dir / f"package-{pkg.id}-{pkg.provider}.log").write_text(output, encoding="utf-8")
            changed = git_ops.changed_files(pkg_tree, branch)
            outside = [f for f in changed if pkg.files and f not in pkg.files]
            note = f"also changed {', '.join(outside)}" if outside else ""
            if changed:
                git_ops.commit(pkg_tree, f"agx package {pkg.id} ({pkg.provider})")
        finally:
            git_ops.remove_worktree(self.cfg.repo_root, pkg_tree, pkg_branch, delete_branch=False)
        return PackageResult(pkg, output, ok, timed_out, merged=False, branch=pkg_branch, note=note)

    def _merge(
        self,
        result: PackageResult,
        plan: str,
        worktree: Path,
        branch: str,
        run_dir: Path,
        merged: list[str],
    ) -> PackageResult:
        """Merge a package branch into the task branch; rebuild it there on a conflict."""
        if result.merged:
            return result
        pkg = result.package
        try:
            ahead = git_ops.git(["rev-list", "--count", f"{branch}..{result.branch}"], worktree)
            if ahead.strip() != "0":
                git_ops.git(
                    ["merge", "--no-ff", "--no-edit", "-m", f"agx: merge {pkg.id}", result.branch],
                    worktree,
                )
            return PackageResult(
                pkg, result.output, result.ok, result.timed_out, True, note=result.note
            )
        except git_ops.GitError:
            _abort_merge(worktree)
            log.warning("Package %s conflicted; rebuilding it on the merged work", pkg.id)
            prompt = self._package_prompt(pkg, plan, merged)
            output, ok, timed_out = self._run_agent(pkg, prompt, worktree)
            (run_dir / f"package-{pkg.id}-rebuild.log").write_text(output, encoding="utf-8")
            git_ops.commit(worktree, f"agx package {pkg.id} (rebuilt after conflict)")
            return PackageResult(
                pkg, output, ok, timed_out, True, note="rebuilt after a merge conflict"
            )
        finally:
            git_ops.git(["branch", "-D", result.branch], self.cfg.repo_root)

    def _combined_reply(self, results: list[PackageResult], run_dir: Path) -> AgentReply:
        lines = ["## Handoff", "Work packages:"]
        for r in results:
            status = "done" if r.ok else ("timed out" if r.timed_out else "agent error")
            extra = f"; {r.note}" if r.note else ""
            lines.append(f"- {r.package.title} ({r.package.provider}): {status}{extra}")
            handoff = extract_section(r.output, "Handoff")
            if handoff:
                lines += ["  " + line for line in handoff.splitlines()]
        output = "\n\n".join(r.output for r in results) + "\n\n" + "\n".join(lines)
        (run_dir / "attempt1-implementer.log").write_text(output, encoding="utf-8")
        return AgentReply(
            "implementer",
            output,
            ok=all(r.ok for r in results),
            timed_out=all(r.timed_out for r in results),
        )


def _abort_merge(worktree: Path) -> None:
    """Abort a half-done merge, if one is in progress."""
    try:
        git_ops.git(["merge", "--abort"], worktree)
    except git_ops.GitError:
        pass
