"""Installer tests: project and global scope for Claude, Codex and Gemini, re-runs and uninstall."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from conftest import ROOT, git

from agentrix import COMMIT_TRAILER
from agentrix.config import load_config
from agentrix.detect import detect_checks, role_commands
from agentrix.files import BLOCK_START
from agentrix.installer import InstallOptions, install, uninstall

ALL = ("claude", "codex", "gemini")


def hook_commands(settings_path: Path) -> list[str]:
    """Every hook command in a settings file."""
    data = json.loads(settings_path.read_text())
    return [
        h["command"]
        for groups in data.get("hooks", {}).values()
        for g in groups
        for h in g["hooks"]
    ]


def test_project_install_writes_every_agent(bare_repo):
    """One install sets up rules, agents, skills, hooks and loop config for all three CLIs."""
    install(InstallOptions("project", bare_repo, ALL))
    r = bare_repo
    for path in (
        "AGENTS.md",
        "CLAUDE.md",
        "docs/ENGINEERING_STANDARDS.md",
        ".agentrix/loop.toml",
        ".agentrix/tasks.md",
        ".agentrix/prompts/plan.md",
        ".agentrix/hooks/guard_paths.py",
        ".claude/agents/agx-planner.md",
        ".claude/skills/agx-project-audit/SKILL.md",
        ".agents/skills/agx-plan-and-implement/SKILL.md",
        ".codex/agents/agx-reviewer.toml",
        ".codex/config.toml",
        ".gemini/agents/agx-auditor.md",
    ):
        assert (r / path).is_file(), path
    assert "@AGENTS.md" in (r / "CLAUDE.md").read_text()
    assert "`.agentrix/prompts/plan.md`" in (r / ".claude/agents/agx-planner.md").read_text()
    assert "uv run" not in (r / "AGENTS.md").read_text()  # pyproject without uv.lock
    gemini = json.loads((r / ".gemini/settings.json").read_text())
    assert "AGENTS.md" in gemini["context"]["fileName"]
    assert any("guard_paths.py" in c for c in hook_commands(r / ".gemini/settings.json"))
    claude = json.loads((r / ".claude/settings.json").read_text())
    assert "Bash(python -m:*)" in claude["permissions"]["allow"]
    assert ".agentrix/worktrees/" in (r / ".gitignore").read_text()
    load_config(r / ".agentrix" / "loop.toml")


def test_reinstall_is_idempotent_and_keeps_user_edits(bare_repo):
    """Re-running install never duplicates hooks or overwrites user-owned content."""
    opts = InstallOptions("project", bare_repo, ALL)
    install(opts)
    agents_md = bare_repo / "AGENTS.md"
    agents_md.write_text(agents_md.read_text().replace("<project-name>", "demo"))
    (bare_repo / ".agentrix/loop.toml").write_text(
        (bare_repo / ".agentrix/loop.toml").read_text().replace("max_tries = 3", "max_tries = 5")
    )
    install(opts)
    assert "Name: demo" in agents_md.read_text()
    assert agents_md.read_text().count(BLOCK_START) == 1
    assert "max_tries = 5" in (bare_repo / ".agentrix/loop.toml").read_text()
    commands = hook_commands(bare_repo / ".claude/settings.json")
    assert len(commands) == len(set(commands)) == 3


def test_existing_files_are_merged_not_replaced(bare_repo):
    """Existing AGENTS.md and settings keep their content; AGentrix adds a block and hooks."""
    (bare_repo / "AGENTS.md").write_text("# Mine\n\nKeep this.\n")
    (bare_repo / ".claude").mkdir()
    (bare_repo / ".claude/settings.json").write_text(
        json.dumps({"model": "opus", "permissions": {"allow": ["Bash(make:*)"]}})
    )
    install(InstallOptions("project", bare_repo, ("claude",)))
    text = (bare_repo / "AGENTS.md").read_text()
    assert text.startswith("# Mine") and "Keep this." in text and BLOCK_START in text
    settings = json.loads((bare_repo / ".claude/settings.json").read_text())
    assert settings["model"] == "opus" and "Bash(make:*)" in settings["permissions"]["allow"]
    assert (bare_repo / ".claude/settings.json.agentrix.bak").is_file()
    assert not (bare_repo / ".gemini").exists() and not (bare_repo / ".codex").exists()


def test_invalid_settings_json_is_left_alone(bare_repo):
    """A settings file that is not valid JSON is never overwritten."""
    (bare_repo / ".claude").mkdir()
    (bare_repo / ".claude/settings.json").write_text("{ not json")
    log = install(InstallOptions("project", bare_repo, ("claude",)))
    assert (bare_repo / ".claude/settings.json").read_text() == "{ not json"
    assert any(a.startswith("skipped (invalid") for a, _ in log.entries)


def test_project_uninstall_keeps_user_content(bare_repo):
    """Uninstall removes agents, skills, hooks and the managed block but keeps user text and state."""
    (bare_repo / "AGENTS.md").write_text("# Mine\n")
    opts = InstallOptions("project", bare_repo, ALL)
    install(opts)
    uninstall(opts)
    assert (bare_repo / "AGENTS.md").read_text() == "# Mine\n"
    assert not (bare_repo / "CLAUDE.md").exists()
    assert not list((bare_repo / ".claude/agents").glob("agx-*"))
    assert not list((bare_repo / ".agents/skills").glob("agx-*"))
    assert hook_commands(bare_repo / ".claude/settings.json") == []
    assert (bare_repo / ".agentrix/loop.toml").is_file()


def test_global_install_and_uninstall(fake_home):
    """Global scope writes user-level rules, agents, skills and absolute hook paths, and cleans up."""
    opts = InstallOptions("global", fake_home, ALL)
    install(opts)
    for path in (
        ".claude/CLAUDE.md",
        ".claude/agents/agx-planner.md",
        ".claude/skills/agx-project-audit/SKILL.md",
        ".codex/AGENTS.md",
        ".codex/agents/agx-auditor.toml",
        ".gemini/GEMINI.md",
        ".gemini/agents/agx-planner.md",
        ".agents/skills/agx-project-audit/SKILL.md",
        ".agentrix/ENGINEERING_STANDARDS.md",
        ".agentrix/prompts/audit/security.md",
    ):
        assert (fake_home / path).is_file(), path
    assert "~/.agentrix/prompts" in (fake_home / ".codex/agents/agx-planner.toml").read_text()
    assert all(str(fake_home) in c for c in hook_commands(fake_home / ".claude/settings.json"))
    assert not (fake_home / ".codex/config.toml").exists()

    uninstall(opts)
    assert not (fake_home / ".agentrix").exists()
    assert not (fake_home / ".claude/CLAUDE.md").exists()
    assert hook_commands(fake_home / ".gemini/settings.json") == []


def test_detection_and_roles(tmp_path):
    """Checks follow the stack; roles prefer a different model family for review."""
    (tmp_path / "pyproject.toml").write_text("")
    (tmp_path / "uv.lock").write_text("")
    (tmp_path / "src").mkdir()
    (tmp_path / "package.json").write_text('{"scripts": {"lint": "x", "test": "y"}}')
    checks = detect_checks(tmp_path)
    assert checks[0] == "uv sync --quiet" and "uv run mypy src" in checks
    assert "npm run lint --silent" in checks and "npm run test --silent" in checks
    assert detect_checks(tmp_path / "missing") == ["git diff --check"]

    three = role_commands(["claude", "codex", "gemini"], checks)
    assert three["implementer"][0] == "claude"
    assert three["reviewer_correctness"][0] == "codex" and three["reviewer_quality"][0] == "gemini"
    solo = role_commands(["gemini"], checks)
    assert {cmd[0] for cmd in solo.values()} == {"gemini"}
    assert "auto_edit" in solo["implementer"] and "plan" in solo["reviewer_correctness"]


def test_cli_install_status_and_trailer(bare_repo, make_ctx, repo):
    """The CLI installs into a repo, and loop commits carry the AGentrix signature."""
    env = {
        "PYTHONPATH": str(ROOT / "src"),
        "AGENTRIX_NO_BANNER": "1",
        "PATH": "/usr/bin:/bin",
    }
    run = subprocess.run(
        [sys.executable, "-m", "agentrix", "install", "--agents", "claude"],
        cwd=bare_repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    assert (
        "AGentrix installed" in run.stdout
        and (bare_repo / ".claude/agents/agx-planner.md").is_file()
    )
    status = subprocess.run(
        [sys.executable, "-m", "agentrix", "status"],
        cwd=bare_repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert "Missing handoff docs" in status.stdout

    from agentrix.runner import run_queue

    ctx = make_ctx()
    ctx.cfg.tasks_file.write_text("- [ ] Add hello\n")
    [result] = run_queue(ctx)
    assert COMMIT_TRAILER in git(repo, "log", "-1", "--format=%B", result.branch)


def test_loop_roles_use_only_installed_clis(bare_repo, monkeypatch):
    """Files are written for every agent, but loop roles only use CLIs on PATH."""
    monkeypatch.setattr("shutil.which", lambda name: "/bin/x" if name == "claude" else None)
    install(InstallOptions("project", bare_repo, ALL))
    cfg = load_config(bare_repo / ".agentrix" / "loop.toml")
    assert {cmd[0] for cmd in cfg.roles.values()} == {"claude"}
    assert (bare_repo / ".gemini/agents/agx-planner.md").is_file()


def test_team_mode_is_opt_in(bare_repo):
    """A default install matches v1.2: no team skill, no team rule, team mode off."""
    install(InstallOptions("project", bare_repo, ALL))
    r = bare_repo
    assert not (r / ".claude" / "skills" / "agx-team").exists()
    assert not (r / ".agents" / "skills" / "agx-team").exists()
    assert "agx-team" not in (r / "AGENTS.md").read_text()
    cfg = load_config(r / ".agentrix" / "loop.toml")
    assert cfg.team.enabled is False and cfg.providers


def test_team_flag_switches_on_and_off_in_place(bare_repo):
    """--team adds the skill and rule and enables [team]; --no-team undoes it, keeping edits."""
    r = bare_repo
    install(InstallOptions("project", r, ALL))
    loop = r / ".agentrix" / "loop.toml"
    loop.write_text(loop.read_text().replace("max_packages = 4", "max_packages = 3"))

    install(InstallOptions("project", r, ALL, team=True))
    assert (r / ".claude" / "skills" / "agx-team" / "SKILL.md").is_file()
    assert (r / ".agents" / "skills" / "agx-team" / "SKILL.md").is_file()
    assert "agx-team" in (r / "AGENTS.md").read_text()
    cfg = load_config(loop)
    assert cfg.team.enabled is True and cfg.team.max_packages == 3

    # A plain re-run keeps team mode as it is
    install(InstallOptions("project", r, ALL))
    assert load_config(loop).team.enabled is True
    assert (r / ".claude" / "skills" / "agx-team").is_dir()

    install(InstallOptions("project", r, ALL, team=False))
    assert not (r / ".claude" / "skills" / "agx-team").exists()
    assert "agx-team" not in (r / "AGENTS.md").read_text()
    cfg = load_config(loop)
    assert cfg.team.enabled is False and cfg.team.max_packages == 3


def test_set_team_enabled_edits_only_the_team_switch():
    """The switch flips [team] enabled only, and appends the team tables when absent."""
    from agentrix.installer import set_team_enabled

    text = (
        "[verify]\nenabled = true\n\n[team]\nenabled = false\nmax_packages = 3\n\n[team.prefer]\n"
    )
    on = set_team_enabled(text, True, "unused")
    assert on == text.replace("[team]\nenabled = false", "[team]\nenabled = true")
    assert set_team_enabled(on, False, "unused") == text

    old = "[verify]\nchecks = []\n"
    assert set_team_enabled(old, False, "unused") == old
    upgraded = set_team_enabled(old, True, "[team]\nenabled = true\n")
    assert upgraded == old + "\n[team]\nenabled = true\n"


def test_global_team_flag(fake_home):
    """Global installs add the team skill and rule only with --team."""
    install(InstallOptions("global", fake_home, ALL))
    assert not (fake_home / ".claude" / "skills" / "agx-team").exists()
    assert "agx-team" not in (fake_home / ".claude" / "CLAUDE.md").read_text()
    install(InstallOptions("global", fake_home, ALL, team=True))
    assert (fake_home / ".claude" / "skills" / "agx-team").is_dir()
    assert "agx-team" in (fake_home / ".codex" / "AGENTS.md").read_text()
    install(InstallOptions("global", fake_home, ALL))
    assert (fake_home / ".claude" / "skills" / "agx-team").is_dir()
    install(InstallOptions("global", fake_home, ALL, team=False))
    assert not (fake_home / ".agents" / "skills" / "agx-team").exists()
