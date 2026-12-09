"""Installs AGentrix into one project or globally, for Claude Code, Codex and Gemini CLI.

Ownership rules keep re-runs safe:
- Kit-owned files (agx-* agents and skills, hooks) are always refreshed.
- Editable files (prompts, standards) are created once; --update refreshes them.
- Your files (loop.toml, tasks, AGENTS.md outside the managed block) are never overwritten.
  The one exception is the [team] enabled switch, which --team and --no-team flip in place.

Team mode (v1.3) is opt-in: without --team the install matches v1.2, with no team skill,
no team rule line and team mode off in loop.toml.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import ASSETS
from .detect import available_agents, detect_checks, render_loop_toml, render_team_toml
from .files import (
    ChangeLog,
    add_hook,
    add_unique,
    ensure_lines,
    load_json,
    remove_block,
    remove_hooks,
    remove_path,
    save_json,
    upsert_block,
    wrap_block,
    write_file,
)

HOOKS = ("_common.py", "guard_paths.py", "session_start.py", "format_on_edit.py")
CLAUDE_EDIT_TOOLS = "Edit|Write|MultiEdit"
GEMINI_EDIT_TOOLS = "write_file|replace"
TEAM_SKILL = "agx-team"
TEAM_SECTION = re.compile(r"^\[team\][ \t]*$", re.MULTILINE)
TEAM_ENABLED = re.compile(r"^(enabled[ \t]*=[ \t]*)(true|false)", re.MULTILINE)
GITIGNORE_LINES = [".agentrix/worktrees/", ".agentrix/runs/", ".agentrix/issues/"]
CLAUDE_DENY = [
    "Read(./.env)",
    "Read(./.env.*)",
    "Read(./secrets/**)",
    "Edit(./infra/**)",
    "Bash(git push:*)",
    "Bash(rm -rf:*)",
]


@dataclass(frozen=True)
class InstallOptions:
    """Where and for which agents to install."""

    scope: str  # "project" or "global"
    target: Path  # project root, or the home folder for global installs
    agents: tuple[str, ...]
    update: bool = False
    base_branch: str = "main"
    # True turns team mode on, False turns it off, None keeps whatever is installed
    team: bool | None = None

    @property
    def kit_dir(self) -> Path:
        """The .agentrix folder for this scope."""
        return self.target / ".agentrix"

    @property
    def prompts_ref(self) -> str:
        """How agent files refer to the prompts folder."""
        return ".agentrix/prompts" if self.scope == "project" else "~/.agentrix/prompts"

    def hook_command(self, script: str, env_var: str) -> str:
        """Shell command that runs one hook script for this scope."""
        if self.scope == "project":
            return f'python3 "${env_var}"/.agentrix/hooks/{script}'
        return f'python3 "{self.kit_dir / "hooks" / script}"'


def _asset(rel: str) -> str:
    return (ASSETS / rel).read_text(encoding="utf-8")


def _render(text: str, opts: InstallOptions) -> str:
    return text.replace("{{PROMPTS}}", opts.prompts_ref)


def _copy_tree(
    src: Path,
    dest: Path,
    log: ChangeLog,
    overwrite: bool,
    opts: InstallOptions,
    skip: frozenset[str] = frozenset(),
) -> None:
    for file in sorted(src.rglob("*")):
        rel_parts = file.relative_to(src).parts
        if file.is_file() and "__pycache__" not in file.parts and not skip & set(rel_parts):
            text = _render(file.read_text(encoding="utf-8"), opts)
            write_file(dest / file.relative_to(src), text, log, overwrite)


# Install


def install(opts: InstallOptions) -> ChangeLog:
    """Install for the chosen scope and agents; returns what changed."""
    log = ChangeLog()
    team = team_installed(opts.target, opts.scope) if opts.team is None else opts.team
    _install_core(opts, log)
    if opts.scope == "project":
        _install_project_rules(opts, log, team)
    for agent in opts.agents:
        {"claude": _install_claude, "codex": _install_codex, "gemini": _install_gemini}[agent](
            opts, log, team
        )
    if {"codex", "gemini"} & set(opts.agents):
        _install_skills(opts.target / ".agents" / "skills", opts, log, team)
    return log


def team_installed(target: Path, scope: str) -> bool:
    """True when team mode is already switched on under target (a project root or home)."""
    if scope == "project":
        loop = target / ".agentrix" / "loop.toml"
        if not loop.is_file():
            return False
        section = _team_section(loop.read_text(encoding="utf-8"))
        match = TEAM_ENABLED.search(section or "")
        return bool(match and match.group(2) == "true")
    return any(
        (target / folder / "skills" / TEAM_SKILL).is_dir() for folder in (".claude", ".agents")
    )


def _team_section(text: str) -> str | None:
    """Body of the [team] table, up to the next table header, or None if absent."""
    start = TEAM_SECTION.search(text)
    if start is None:
        return None
    rest = text[start.end() :]
    end = re.search(r"^\[", rest, re.MULTILINE)
    return rest[: end.start()] if end else rest


def set_team_enabled(text: str, enabled: bool, team_toml: str) -> str:
    """Flip [team] enabled in loop.toml text; append the team tables when they are missing."""
    value = "true" if enabled else "false"
    start = TEAM_SECTION.search(text)
    section = _team_section(text)
    if start is None or section is None:
        if not enabled:
            return text
        return text.rstrip() + "\n\n" + team_toml.replace("enabled = false", "enabled = true")
    head, body = text[: start.end()], text[start.end() :]
    if TEAM_ENABLED.search(section):
        new_section = TEAM_ENABLED.sub(lambda m: m.group(1) + value, section, count=1)
    else:
        new_section = f"\nenabled = {value}" + section
    return head + new_section + body[len(section) :]


def _install_skills(dest: Path, opts: InstallOptions, log: ChangeLog, team: bool) -> None:
    skip = frozenset() if team else frozenset({TEAM_SKILL})
    _copy_tree(ASSETS / "skills", dest, log, True, opts, skip)
    if not team:
        remove_path(dest / TEAM_SKILL, log)


def _install_core(opts: InstallOptions, log: ChangeLog) -> None:
    kit = opts.kit_dir
    _copy_tree(ASSETS / "prompts", kit / "prompts", log, opts.update, opts)
    for script in HOOKS:
        write_file(
            kit / "hooks" / script,
            _asset(f"hooks/{script}"),
            log,
            True,
            executable=not script.startswith("_"),
        )
    standards = _asset("standards/ENGINEERING_STANDARDS.md")
    if opts.scope == "global":
        write_file(kit / "ENGINEERING_STANDARDS.md", standards, log, opts.update)
        return
    root = opts.target
    write_file(root / "docs" / "ENGINEERING_STANDARDS.md", standards, log, opts.update)
    # Loop roles only use agent CLIs that are actually installed
    role_agents = available_agents(opts.agents) or list(opts.agents)
    loop_path = kit / "loop.toml"
    if loop_path.exists() and opts.team is not None:
        _switch_team(loop_path, opts.team, role_agents, log)
    else:
        team = bool(opts.team)
        loop = render_loop_toml(_asset("loop/loop.toml"), root, role_agents, opts.base_branch, team)
        write_file(loop_path, loop, log, overwrite=False)
    write_file(kit / "tasks.md", _asset("loop/tasks.md"), log, overwrite=False)
    ensure_lines(root / ".gitignore", GITIGNORE_LINES, log)


def _switch_team(path: Path, enabled: bool, agents: list[str], log: ChangeLog) -> None:
    """Turn team mode on or off in an existing loop.toml, leaving the rest of it alone."""
    text = path.read_text(encoding="utf-8")
    team_toml = render_team_toml(agents or ["claude"], detect_checks(path.parent.parent), True)
    updated = set_team_enabled(text, enabled, team_toml)
    if updated == text:
        log.add("skipped", path)
        return
    path.write_text(updated, encoding="utf-8")
    log.add("updated", path)


def _with_team_rule(body: str, team: bool) -> str:
    return body.rstrip() + "\n" + _asset("rules/team.md") if team else body


def _install_project_rules(opts: InstallOptions, log: ChangeLog, team: bool) -> None:
    path = opts.target / "AGENTS.md"
    body = _with_team_rule(_asset("rules/block.project.md"), team)
    if path.exists():
        upsert_block(path, body, log)
        return
    commands = "\n".join(f"- `{c}`" for c in detect_checks(opts.target))
    text = _asset("rules/AGENTS.project.md").replace("{{COMMANDS}}", commands)
    write_file(path, text.replace("{{BLOCK}}", wrap_block(body)), log, overwrite=False)


def _global_block(agent: str, team: bool) -> str:
    base = _with_team_rule(_asset("rules/block.global.md"), team)
    return base.rstrip() + "\n" + _asset(f"rules/global.{agent}.md")


def _install_claude(opts: InstallOptions, log: ChangeLog, team: bool) -> None:
    home = opts.target / ".claude"
    _copy_tree(ASSETS / "claude" / "agents", home / "agents", log, True, opts)
    _install_skills(home / "skills", opts, log, team)
    if opts.scope == "project":
        upsert_block(opts.target / "CLAUDE.md", _asset("rules/CLAUDE.notes.md"), log)
    else:
        upsert_block(home / "CLAUDE.md", _global_block("claude", team), log)

    path = home / "settings.json"
    settings = load_json(path)
    if settings is None:
        log.add("skipped (invalid JSON)", path)
        return
    env = "CLAUDE_PROJECT_DIR"
    add_hook(settings, "SessionStart", opts.hook_command("session_start.py", env), "startup")
    add_hook(
        settings,
        "PreToolUse",
        opts.hook_command("guard_paths.py", env),
        CLAUDE_EDIT_TOOLS,
    )
    add_hook(
        settings,
        "PostToolUse",
        opts.hook_command("format_on_edit.py", env),
        CLAUDE_EDIT_TOOLS,
    )
    if opts.scope == "project":
        perms = settings.setdefault("permissions", {})
        prefixes = sorted({" ".join(c.split()[:2]) for c in detect_checks(opts.target)})
        allow = [f"Bash({p}:*)" for p in prefixes] + [
            "Bash(git diff:*)",
            "Bash(git status)",
            "Bash(git log:*)",
            "Bash(git ls-files:*)",
            "Bash(agentrix docs-check:*)",
            "Bash(agentrix status)",
        ]
        perms["allow"] = add_unique(perms.get("allow", []), allow)
        perms["deny"] = add_unique(perms.get("deny", []), CLAUDE_DENY)
    save_json(path, settings, log)


def _install_codex(opts: InstallOptions, log: ChangeLog, team: bool) -> None:
    home = opts.target / ".codex"
    _copy_tree(ASSETS / "codex" / "agents", home / "agents", log, True, opts)
    if opts.scope == "project":
        write_file(home / "config.toml", _asset("codex/config.toml"), log, overwrite=False)
    else:
        upsert_block(home / "AGENTS.md", _global_block("codex", team), log)


def _install_gemini(opts: InstallOptions, log: ChangeLog, team: bool) -> None:
    home = opts.target / ".gemini"
    _copy_tree(ASSETS / "gemini" / "agents", home / "agents", log, True, opts)
    if opts.scope == "global":
        upsert_block(home / "GEMINI.md", _global_block("gemini", team), log)

    path = home / "settings.json"
    settings = load_json(path)
    if settings is None:
        log.add("skipped (invalid JSON)", path)
        return
    env = "GEMINI_PROJECT_DIR"
    add_hook(settings, "SessionStart", opts.hook_command("session_start.py", env), None)
    add_hook(
        settings,
        "BeforeTool",
        opts.hook_command("guard_paths.py", env),
        GEMINI_EDIT_TOOLS,
    )
    add_hook(
        settings,
        "AfterTool",
        opts.hook_command("format_on_edit.py", env),
        GEMINI_EDIT_TOOLS,
    )
    if opts.scope == "project":
        # Gemini reads AGENTS.md as context, so one rules file serves every agent
        context = settings.setdefault("context", {})
        names = context.get("fileName", ["GEMINI.md"])
        names = [names] if isinstance(names, str) else list(names)
        context["fileName"] = add_unique(names, ["AGENTS.md", "GEMINI.md"])
    save_json(path, settings, log)


# Uninstall


def uninstall(opts: InstallOptions) -> ChangeLog:
    """Remove AGentrix agents, skills, hooks and managed blocks. Project state and docs are kept."""
    log = ChangeLog()
    t = opts.target
    agent_dirs = [
        t / ".claude" / "agents",
        t / ".codex" / "agents",
        t / ".gemini" / "agents",
    ]
    skill_dirs = [t / ".claude" / "skills", t / ".agents" / "skills"]
    for folder in agent_dirs + skill_dirs:
        if folder.is_dir():
            for item in sorted(folder.glob("agx-*")):
                remove_path(item, log)
    for settings_path in (
        t / ".claude" / "settings.json",
        t / ".gemini" / "settings.json",
    ):
        settings = load_json(settings_path)
        if settings and remove_hooks(settings):
            save_json(settings_path, settings, log)
    blocks = (
        [t / "AGENTS.md", t / "CLAUDE.md"]
        if opts.scope == "project"
        else [
            t / ".claude" / "CLAUDE.md",
            t / ".codex" / "AGENTS.md",
            t / ".gemini" / "GEMINI.md",
        ]
    )
    for path in blocks:
        remove_block(path, log)
    if opts.scope == "global":
        remove_path(opts.kit_dir, log)
    else:
        remove_path(opts.kit_dir / "hooks", log)
    return log


def is_installed(target: Path) -> bool:
    """True when AGentrix hooks are present under target (a project root or home)."""
    return (target / ".agentrix" / "hooks" / "guard_paths.py").is_file()
