"""Installs AGentrix into one project or globally, for Claude Code, Codex and Gemini CLI.

Ownership rules keep re-runs safe:
- Kit-owned files (agx-* agents and skills, hooks) are always refreshed.
- Editable files (prompts, standards) are created once; --update refreshes them.
- Your files (loop.toml, tasks, AGENTS.md outside the managed block) are never overwritten.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import ASSETS
from .detect import available_agents, detect_checks, render_loop_toml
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
GITIGNORE_LINES = [
    ".agentrix/worktrees/",
    ".agentrix/runs/",
    ".agentrix/issues/",
    ".agentrix/office/",
]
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
    src: Path, dest: Path, log: ChangeLog, overwrite: bool, opts: InstallOptions
) -> None:
    for file in sorted(src.rglob("*")):
        if file.is_file() and "__pycache__" not in file.parts:
            text = _render(file.read_text(encoding="utf-8"), opts)
            write_file(dest / file.relative_to(src), text, log, overwrite)


# Install


def install(opts: InstallOptions) -> ChangeLog:
    """Install for the chosen scope and agents; returns what changed."""
    log = ChangeLog()
    _install_core(opts, log)
    if opts.scope == "project":
        _install_project_rules(opts, log)
    for agent in opts.agents:
        {"claude": _install_claude, "codex": _install_codex, "gemini": _install_gemini}[agent](
            opts, log
        )
    if {"codex", "gemini"} & set(opts.agents):
        _copy_tree(ASSETS / "skills", opts.target / ".agents" / "skills", log, True, opts)
    return log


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
    loop = render_loop_toml(_asset("loop/loop.toml"), root, role_agents, opts.base_branch)
    write_file(kit / "loop.toml", loop, log, overwrite=False)
    write_file(kit / "tasks.md", _asset("loop/tasks.md"), log, overwrite=False)
    ensure_lines(root / ".gitignore", GITIGNORE_LINES, log)


def _install_project_rules(opts: InstallOptions, log: ChangeLog) -> None:
    path = opts.target / "AGENTS.md"
    body = _asset("rules/block.project.md")
    if path.exists():
        upsert_block(path, body, log)
        return
    commands = "\n".join(f"- `{c}`" for c in detect_checks(opts.target))
    text = _asset("rules/AGENTS.project.md").replace("{{COMMANDS}}", commands)
    write_file(path, text.replace("{{BLOCK}}", wrap_block(body)), log, overwrite=False)


def _global_block(agent: str) -> str:
    return _asset("rules/block.global.md").rstrip() + "\n" + _asset(f"rules/global.{agent}.md")


def _install_claude(opts: InstallOptions, log: ChangeLog) -> None:
    home = opts.target / ".claude"
    _copy_tree(ASSETS / "claude" / "agents", home / "agents", log, True, opts)
    _copy_tree(ASSETS / "skills", home / "skills", log, True, opts)
    if opts.scope == "project":
        upsert_block(opts.target / "CLAUDE.md", _asset("rules/CLAUDE.notes.md"), log)
    else:
        upsert_block(home / "CLAUDE.md", _global_block("claude"), log)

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


def _install_codex(opts: InstallOptions, log: ChangeLog) -> None:
    home = opts.target / ".codex"
    _copy_tree(ASSETS / "codex" / "agents", home / "agents", log, True, opts)
    if opts.scope == "project":
        write_file(home / "config.toml", _asset("codex/config.toml"), log, overwrite=False)
    else:
        upsert_block(home / "AGENTS.md", _global_block("codex"), log)


def _install_gemini(opts: InstallOptions, log: ChangeLog) -> None:
    home = opts.target / ".gemini"
    _copy_tree(ASSETS / "gemini" / "agents", home / "agents", log, True, opts)
    if opts.scope == "global":
        upsert_block(home / "GEMINI.md", _global_block("gemini"), log)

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
