"""Tests for multi-provider team mode: allocation validation, parallel packages, merging, routing."""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import pytest
from conftest import git

from agentrix.context import LoopContext
from agentrix.loop_commands import cmd_team
from agentrix.pipeline import Outcome
from agentrix.providers import Provider, TeamSettings
from agentrix.runner import make_pipeline, run_queue
from agentrix.team import TeamPipeline
from agentrix.team_plan import build_team_plan, extract_allocation

STUB = Path(__file__).resolve().parent / "stub_provider.py"
PREFER = {
    "plan": ("codex", "claude", "gemini"),
    "code": ("claude", "codex", "gemini"),
    "review": ("gemini", "codex", "claude"),
    "audit": ("gemini", "claude", "codex"),
}
SETTINGS = TeamSettings(True, "auto", 4, PREFER)
ALL = ["claude", "codex", "gemini"]


def allocation(*packages: dict, reviewers: dict | None = None) -> str:
    """Planner output containing an allocation block."""
    data = {"packages": list(packages), "reviewers": reviewers or {}}
    return "## Goal\nx\n## Allocation\n```json\n" + json.dumps(data) + "\n```\nCOMPLEXITY: medium"


def pkg(pid: str, provider: str, files: list[str], deps: list[str] | None = None) -> dict:
    """One package entry."""
    return {
        "id": pid,
        "title": pid,
        "role": "code",
        "provider": provider,
        "files": files,
        "depends_on": deps or [],
    }


# Allocation validation


def test_extract_allocation_takes_last_valid_block():
    """Malformed blocks are skipped; the last valid one wins."""
    text = '```json\n{bad\n```\n```json\n{"packages": []}\n```'
    assert extract_allocation(text) == {"packages": []}
    assert extract_allocation("no json") is None


def test_parallel_packages_with_separate_files_share_a_wave():
    """Disjoint packages run together; dependent ones wait."""
    out = allocation(
        pkg("api", "claude", ["src/api.py"]),
        pkg("ui", "codex", ["web/ui.ts"]),
        pkg("docs", "gemini", ["README.md"], deps=["api"]),
    )
    plan = build_team_plan(out, SETTINGS, ALL, "medium", "t")
    assert [[p.id for p in w] for w in plan.waves] == [["api", "ui"], ["docs"]]


def test_shared_files_are_serialised():
    """Two packages on the same file never run at the same time."""
    out = allocation(pkg("a", "claude", ["src/x.py"]), pkg("b", "codex", ["src/x.py", "src/y.py"]))
    plan = build_team_plan(out, SETTINGS, ALL, "medium", "t")
    assert [[p.id for p in w] for w in plan.waves] == [["a"], ["b"]]
    assert any("shares files" in n for n in plan.notes)


def test_directory_overlap_and_undeclared_files_serialise():
    """A folder overlaps its files, and undeclared files overlap everything."""
    out = allocation(
        pkg("a", "claude", ["src/pkg"]),
        pkg("b", "codex", ["src/pkg/mod.py"]),
        pkg("c", "gemini", []),
    )
    plan = build_team_plan(out, SETTINGS, ALL, "medium", "t")
    assert all(len(w) == 1 for w in plan.waves)


def test_unavailable_provider_falls_back_by_preference():
    """A provider that is not installed is replaced with the preferred available one."""
    out = allocation(pkg("a", "gemini", ["a.py"]))
    plan = build_team_plan(out, SETTINGS, ["claude", "codex"], "medium", "t")
    assert plan.packages[0].provider == "claude"
    assert any("unavailable" in n for n in plan.notes)


def test_cycles_become_sequential():
    """A dependency cycle is broken by running packages in order."""
    out = allocation(pkg("a", "claude", ["a.py"], ["b"]), pkg("b", "codex", ["b.py"], ["a"]))
    plan = build_team_plan(out, SETTINGS, ALL, "medium", "t")
    assert [[p.id for p in w] for w in plan.waves] == [["a"], ["b"]]


def test_small_tasks_collapse_and_extra_packages_merge():
    """Small tasks use one package; plans over the cap merge their tail."""
    many = allocation(*[pkg(f"p{i}", "claude", [f"f{i}.py"]) for i in range(6)])
    assert len(build_team_plan(many, SETTINGS, ALL, "small", "t").packages) == 1
    capped = build_team_plan(many, SETTINGS, ALL, "medium", "t")
    assert len(capped.packages) == 4 and capped.packages[-1].id == "rest"


def test_reviewers_avoid_the_author_and_garbage_falls_back():
    """Reviewers come from another provider; no allocation means one package."""
    out = allocation(
        pkg("a", "claude", ["a.py"]), reviewers={"correctness": "claude", "quality": "nope"}
    )
    plan = build_team_plan(out, SETTINGS, ALL, "medium", "t")
    assert plan.main_provider == "claude" and "claude" not in plan.reviewers.values()
    fallback = build_team_plan("just prose", SETTINGS, ALL, "medium", "Do it")
    assert len(fallback.packages) == 1 and fallback.packages[0].provider == "claude"


# End to end with stub providers


@pytest.fixture
def team_ctx(make_ctx, tmp_path):
    """Factory: a context whose providers are stub CLIs, with a given scenario."""

    def build(scenario: dict, available: tuple[str, ...] = tuple(ALL), cap: int = 2) -> LoopContext:
        base = make_ctx()
        scen = tmp_path / "team_scenario.json"
        scen.write_text(json.dumps(scenario))
        providers = {
            name: Provider(
                name,
                *[
                    (sys.executable, str(STUB), f"{name}:{m}", "{prompt}", str(scen))
                    for m in ("strong", "cheap", "write")
                ],
                max_parallel=cap,
                strengths=(f"{name} things",),
            )
            for name in available
        }
        cfg = dataclasses.replace(base.cfg, providers=providers, team=SETTINGS)
        return LoopContext.build(cfg)

    return build


def calls(tmp_path: Path) -> list[tuple[str, str, float, float]]:
    """(provider, mode, start, end) for every stub call."""
    log = tmp_path / "provider_calls.log"
    rows = []
    for line in log.read_text().split() if log.exists() else []:
        provider, mode, start, end = line.split(":")
        rows.append((provider, mode, float(start), float(end)))
    return rows


def queue(ctx: LoopContext, text: str) -> None:
    """Replace the queue with one task."""
    ctx.cfg.tasks_file.write_text(f"- [ ] {text}\n")


def test_team_builds_packages_in_parallel_and_merges(team_ctx, repo, tmp_path):
    """Two providers build disjoint packages at the same time; both land on the task branch."""
    ctx = team_ctx(
        {
            "allocation": json.loads(
                extract_alloc_json(
                    pkg("api", "claude", ["app/api.py"]), pkg("ui", "codex", ["app/ui.py"])
                )
            )
        }
    )
    queue(ctx, "Add api and ui")
    assert isinstance(make_pipeline(ctx), TeamPipeline)
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS, result.detail

    files = git(repo, "ls-tree", "-r", "--name-only", result.branch).split()
    assert {"app/api.py", "app/ui.py"} <= set(files)
    writes = [c for c in calls(tmp_path) if c[1] == "write"]
    assert {c[0] for c in writes} == {"claude", "codex"}
    (_, _, s1, e1), (_, _, s2, e2) = writes[:2]
    assert s1 < e2 and s2 < e1, "packages should overlap in time"

    planners = [c[0] for c in calls(tmp_path) if c[1] == "strong"]
    reviewers = {c[0] for c in calls(tmp_path) if c[1] == "cheap"}
    assert planners == ["codex"] and "claude" not in reviewers
    assert "agx/" not in "".join(b for b in git(repo, "branch").split() if "--" in b)
    allocation_md = next(ctx.cfg.runs_dir.glob("*/allocation.md")).read_text()
    assert "| 1 | api | code | claude |" in allocation_md


def test_provider_cap_limits_concurrency(team_ctx, tmp_path):
    """A provider with max_parallel 1 never runs two packages at once."""
    ctx = team_ctx(
        {
            "allocation": json.loads(
                extract_alloc_json(
                    pkg("a", "claude", ["app/a.py"]), pkg("b", "claude", ["app/b.py"])
                )
            )
        },
        cap=1,
    )
    queue(ctx, "Two claude packages")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS
    (_, _, s1, e1), (_, _, s2, e2) = [c for c in calls(tmp_path) if c[1] == "write"]
    assert e1 <= s2 or e2 <= s1


def test_single_provider_still_works(team_ctx, tmp_path):
    """With only one CLI installed, team mode runs everything on it."""
    ctx = team_ctx({"allocation": {}}, available=("gemini",))
    queue(ctx, "Solo")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS
    assert {c[0] for c in calls(tmp_path)} == {"gemini"}


def test_dry_run_shows_allocation_without_building(team_ctx, tmp_path, capsys):
    """--dry-run plans and prints the table but writes no code."""
    ctx = team_ctx(
        {
            "allocation": json.loads(
                extract_alloc_json(
                    pkg("api", "claude", ["app/api.py"]), pkg("docs", "gemini", ["README.md"])
                )
            )
        }
    )
    assert cmd_team(ctx, "Add api", dry_run=True) == 0
    out = capsys.readouterr().out
    assert "| 1 | api | code | claude |" in out and "Planner: codex" in out
    assert not [c for c in calls(tmp_path) if c[1] == "write"]


def test_team_command_runs_one_task(team_ctx, repo, capsys):
    """`agentrix team` builds the task and logs it to PROGRESS."""
    ctx = team_ctx(
        {"allocation": json.loads(extract_alloc_json(pkg("api", "claude", ["app/api.py"])))}
    )
    assert cmd_team(ctx, "Add api", dry_run=False) == 0
    assert "DONE" in capsys.readouterr().out
    assert "[team] Add api" in ctx.cfg.progress_file.read_text()


def test_quick_tasks_skip_planning(team_ctx, tmp_path):
    """[quick] tasks make no planner call even in team mode."""
    ctx = team_ctx({"allocation": {}})
    queue(ctx, "[quick] Tiny fix")
    [result] = run_queue(ctx)
    assert result.outcome is Outcome.PASS
    assert not [c for c in calls(tmp_path) if c[1] == "strong"]


def test_auditors_are_spread_across_providers(team_ctx, repo, tmp_path):
    """In team mode each audit dimension goes to a provider in audit-preference order."""
    from agentrix.audit import run_audit

    ctx = team_ctx({"allocation": {}})
    run_audit(ctx, repo, repo / "docs" / "AUDIT.md", ("security", "reliability", "performance"))
    auditors = [c[0] for c in calls(tmp_path) if c[1] == "cheap"]
    assert auditors and set(auditors) == {"gemini", "claude", "codex"}


def extract_alloc_json(*packages: dict) -> str:
    """Allocation JSON text for the stub planner."""
    return json.dumps({"packages": list(packages), "reviewers": {}})


def test_generated_config_enables_team_for_two_or_more_agents(tmp_path):
    """Install-time config turns team mode on with 2+ CLIs and loads cleanly."""
    from agentrix import ASSETS
    from agentrix.config import load_config
    from agentrix.detect import render_loop_toml

    template = (ASSETS / "loop" / "loop.toml").read_text()
    for agents, enabled in ((["claude", "codex", "gemini"], True), (["claude"], False)):
        path = tmp_path / ".agentrix" / "loop.toml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(render_loop_toml(template, tmp_path, agents, "main"))
        cfg = load_config(path)
        assert set(cfg.providers) == set(agents) and cfg.team.enabled is enabled
        assert cfg.team.prefer["plan"][0] == ("codex" if enabled else "claude")
