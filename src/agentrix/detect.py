"""Detects a project's stack and the installed agent CLIs, to generate sensible defaults."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

SUPPORTED_AGENTS = ("claude", "codex", "gemini")

# Read-only tools Claude may use without prompting in headless runs
_CLAUDE_READ = "Read,Grep,Glob,Bash(git diff:*),Bash(git log:*),Bash(git ls-files:*)"


def available_agents(selected: tuple[str, ...] = SUPPORTED_AGENTS) -> list[str]:
    """Selected agent CLIs that are on PATH, in preference order."""
    return [a for a in SUPPORTED_AGENTS if a in selected and shutil.which(a)]


def _package_scripts(root: Path) -> dict[str, str]:
    try:
        data = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    scripts = data.get("scripts", {})
    return scripts if isinstance(scripts, dict) else {}


def _python_runner(root: Path) -> str | None:
    if not (root / "pyproject.toml").is_file() and not (root / "requirements.txt").is_file():
        return None
    return "uv run " if (root / "uv.lock").is_file() else "python -m "


def detect_checks(root: Path) -> list[str]:
    """Commands that prove the project is healthy, based on files present."""
    checks: list[str] = []
    py = _python_runner(root)
    if py is not None:
        if py.startswith("uv"):
            checks.append("uv sync --quiet")
        checks += [f"{py}ruff check .", f"{py}ruff format --check ."]
        if (root / "src").is_dir():
            checks.append(f"{py}mypy src")
        checks.append(f"{py}pytest -q")
    scripts = _package_scripts(root)
    for name in ("lint", "typecheck", "test", "build"):
        if name in scripts:
            checks.append(f"npm run {name} --silent")
    if (root / "go.mod").is_file():
        checks += ["go vet ./...", "go test ./..."]
    if (root / "Cargo.toml").is_file():
        checks += ["cargo clippy -q -- -D warnings", "cargo test -q"]
    return checks or ["git diff --check"]


def _node_deps(root: Path) -> set[str]:
    try:
        data = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    deps: set[str] = set()
    for key in ("dependencies", "devDependencies"):
        if isinstance(data.get(key), dict):
            deps |= set(data[key])
    return deps


def detect_test_command(root: Path) -> str:
    """Command that runs specific test files ({files}), or '' when unknown."""
    py = _python_runner(root)
    if py is not None:
        return f"{py}pytest -q {{files}}"
    deps = _node_deps(root)
    if "vitest" in deps:
        return "npx vitest run {files}"
    if "jest" in deps:
        return "npx jest {files}"
    if (root / "go.mod").is_file():
        return "go test ./..."
    return ""


def detect_scanners(root: Path) -> list[str]:
    """Audit scanners for the stack; missing ones are skipped at run time."""
    scanners: list[str] = []
    py = _python_runner(root)
    if py is not None:
        scanners += [f"{py}ruff check . --statistics", f"{py}pytest -q -x --no-header"]
        if (root / "src").is_dir():
            scanners.append(f"{py}mypy src")
        target = "src" if (root / "src").is_dir() else ". -x ./.venv,./node_modules,./tests"
        scanners += [f"uvx bandit -q -r {target}", "uvx pip-audit"]
    if (root / "package.json").is_file():
        scanners += ["npm audit --omit=dev", "npx --no-install tsc --noEmit"]
    if (root / "go.mod").is_file():
        scanners.append("go vet ./...")
    return scanners


def _bash_allow(checks: list[str]) -> str:
    # Let the implementer run the project's own check commands, nothing broader
    prefixes = sorted({" ".join(c.split()[:2]) for c in checks if len(c.split()) >= 2})
    return ",".join(f"Bash({p}:*)" for p in prefixes)


def agent_commands(agent: str, checks: list[str]) -> dict[str, list[str]]:
    """Command templates for one agent CLI: strong and cheap read-only, and write."""
    if agent == "claude":
        write_tools = f"Read,Grep,Glob,Edit,Write,MultiEdit,Bash(git status),{_bash_allow(checks)}"
        return {
            "strong": [
                "claude",
                "-p",
                "{prompt}",
                "--model",
                "opus",
                "--allowedTools",
                _CLAUDE_READ,
            ],
            "cheap": [
                "claude",
                "-p",
                "{prompt}",
                "--model",
                "sonnet",
                "--allowedTools",
                _CLAUDE_READ,
            ],
            "write": [
                "claude",
                "-p",
                "{prompt}",
                "--model",
                "sonnet",
                "--permission-mode",
                "acceptEdits",
                "--allowedTools",
                write_tools.rstrip(","),
            ],
        }
    if agent == "codex":
        return {
            "strong": ["codex", "exec", "--sandbox", "read-only", "{prompt}"],
            "cheap": ["codex", "exec", "--sandbox", "read-only", "{prompt}"],
            "write": ["codex", "exec", "--sandbox", "workspace-write", "{prompt}"],
        }
    # Gemini: plan mode is read-only; auto_edit approves edits but not shell commands
    return {
        "strong": ["gemini", "-p", "{prompt}", "-m", "pro", "--approval-mode", "plan"],
        "cheap": ["gemini", "-p", "{prompt}", "-m", "flash", "--approval-mode", "plan"],
        "write": [
            "gemini",
            "-p",
            "{prompt}",
            "-m",
            "pro",
            "--approval-mode",
            "auto_edit",
        ],
    }


def role_commands(agents: list[str], checks: list[str]) -> dict[str, list[str]]:
    """Assign loop roles across the available agents, preferring a different family for review."""
    if not agents:
        agents = ["claude"]
    primary = agent_commands(agents[0], checks)
    second = agent_commands(agents[1], checks) if len(agents) > 1 else primary
    third = agent_commands(agents[2], checks) if len(agents) > 2 else None
    return {
        "planner": primary["strong"],
        "implementer": primary["write"],
        "reviewer_correctness": second["cheap"] if second is not primary else primary["cheap"],
        "reviewer_quality": third["cheap"] if third else primary["cheap"],
        "reviewer_security": second["cheap"] if second is not primary else primary["cheap"],
        "auditor": primary["cheap"],
        "synthesizer": primary["strong"],
        "doc_writer": primary["write"],
    }


# Default strengths: a starting point the planner uses for allocation, editable per project
PROVIDER_STRENGTHS = {
    "claude": ["multi-file implementation", "refactoring", "following repo conventions"],
    "codex": ["planning and task breakdown", "precise code review", "tests and edge cases"],
    "gemini": ["reading large codebases", "reviews and audits", "documentation"],
}
# Who to try first for each kind of work, when the planner does not say otherwise
TEAM_PREFERENCES = {
    "plan": ["codex", "claude", "gemini"],
    "code": ["claude", "codex", "gemini"],
    "tests": ["codex", "claude", "gemini"],
    "docs": ["gemini", "claude", "codex"],
    "review": ["gemini", "codex", "claude"],
    "audit": ["gemini", "claude", "codex"],
}


def render_team_toml(agents: list[str], checks: list[str], enabled: bool = False) -> str:
    """[team] and [providers.*] sections for the available agents. Team mode is opt-in."""
    lines = [
        "[team]",
        "# Optional multi-provider mode (agentrix install --team to turn on, --no-team to turn off).",
        "# The planner allocates each work package to the best provider, packages that touch",
        "# separate files run in parallel, and reviews go to another provider",
        f"enabled = {'true' if enabled else 'false'}",
        '# "auto" picks the first available provider in [team.prefer].plan',
        'planner = "auto"',
        "# Upper bound on parallel work packages per task (small tasks always use one)",
        "max_packages = 4",
        "",
        "[team.prefer]",
    ]
    for role, order in TEAM_PREFERENCES.items():
        lines.append(f"{role} = {toml_list([a for a in order if a in agents] or order)}")
    for agent in agents:
        cmds = agent_commands(agent, checks)
        lines += [
            "",
            f"[providers.{agent}]",
            "# Concurrent agents for this provider; keeps you inside plan rate limits",
            "max_parallel = 2",
            f"strengths = {toml_list(PROVIDER_STRENGTHS.get(agent, []))}",
            f"strong = {toml_list(cmds['strong'])}",
            f"cheap = {toml_list(cmds['cheap'])}",
            f"write = {toml_list(cmds['write'])}",
        ]
    return "\n".join(lines) + "\n"


def toml_list(items: list[str]) -> str:
    """Render strings as a TOML array (JSON string escaping is valid TOML)."""
    return "[" + ", ".join(json.dumps(i) for i in items) + "]"


def render_loop_toml(
    template: str, root: Path, agents: list[str], base_branch: str, team: bool = False
) -> str:
    """Fill the loop.toml template for this project."""
    checks = detect_checks(root)
    roles = role_commands(agents, checks)
    role_lines = "\n".join(f"{name} = {toml_list(cmd)}" for name, cmd in roles.items())
    return (
        template.replace("{{BASE_BRANCH}}", base_branch)
        .replace("{{CHECKS}}", toml_list(checks))
        .replace("{{SCANNERS}}", toml_list(detect_scanners(root)))
        .replace("{{TEST_COMMAND}}", json.dumps(detect_test_command(root)))
        .replace("{{TEAM}}", render_team_toml(agents or ["claude"], checks, team))
        .replace("{{ROLES}}", role_lines)
    )
