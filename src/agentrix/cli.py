"""Command line entry point for `agentrix`. Run `agentrix --help` for commands."""

from __future__ import annotations

import argparse
import logging
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from . import git_ops
from .banner import show_banner, signature
from .config import ConfigError, load_config
from .context import LoopContext
from .detect import SUPPORTED_AGENTS, available_agents
from .installer import InstallOptions, install, is_installed, uninstall
from .loop_commands import (
    cmd_audit,
    cmd_auto,
    cmd_bootstrap,
    cmd_docs_check,
    cmd_import_issues,
    cmd_run,
    cmd_status,
    preflight,
)
from .office.server import DEFAULT_PORT, open_in_background, serve, stop_office
from .standalone import (
    StandaloneError,
    cmd_do,
    cmd_plan,
    cmd_review,
    cmd_security,
    cmd_verify,
)

LOOP_COMMANDS = ("auto", "run", "audit", "bootstrap", "docs-check", "status", "import-issues")
STANDALONE_COMMANDS = ("do", "plan", "verify", "review", "security")
# Commands that call agents, so --office is worth offering on them
OFFICE_COMMANDS = ("auto", "run", "audit", "bootstrap", "do", "plan", "review", "security")
NO_SETUP_MSG = "AGentrix is not set up in this project. Run: agentrix install"


def build_parser() -> argparse.ArgumentParser:
    """Define every subcommand and its options."""
    parser = argparse.ArgumentParser(
        prog="agentrix",
        description="Plan-first agentic coding and loop engineering for Claude Code, Codex and Gemini CLI.",
        epilog=signature(),
    )
    parser.add_argument("--version", action="version", version=signature())
    sub = parser.add_subparsers(dest="command", metavar="command")

    for name, text in (
        ("install", "set up AGentrix for a project or globally"),
        ("uninstall", "remove AGentrix agents, skills, hooks and rule blocks"),
    ):
        p = sub.add_parser(name, help=text)
        p.add_argument(
            "--global",
            dest="global_scope",
            action="store_true",
            help="your user config, for every project",
        )
        p.add_argument(
            "--project",
            type=Path,
            default=None,
            help="project folder (default: current repo)",
        )
        p.add_argument(
            "--agents",
            default="auto",
            help="claude,codex,gemini, 'all', or 'auto' (the CLIs on your PATH)",
        )
        if name == "install":
            p.add_argument(
                "--update",
                action="store_true",
                help="also refresh prompts and standards",
            )

    sub.add_parser("doctor", help="check agent CLIs and where AGentrix is installed")

    p = sub.add_parser("office", help="open the 3D office: watch and steer agents live (optional)")
    p.add_argument("--demo", action="store_true", help="play a sample run; no agent is called")
    p.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"default: {DEFAULT_PORT}")
    p.add_argument("--no-open", action="store_true", help="do not open the browser")
    p.add_argument("--stop", action="store_true", help="close an office running in the background")

    loop_help = {
        "auto": "bootstrap if handoff docs are missing, otherwise work the queue (default)",
        "run": "work the task queue",
        "audit": "full project audit into docs/AUDIT.md",
        "bootstrap": "audit and write handoff docs on a review branch",
        "docs-check": "documentation gate on changed (or given) Python files",
        "status": "docs state, task queue and recent results",
        "import-issues": "queue labelled GitHub issues as tasks (needs gh)",
    }
    for name, text in loop_help.items():
        p = sub.add_parser(name, help=text)
        p.add_argument(
            "--config",
            type=Path,
            default=None,
            help="default: <repo>/.agentrix/loop.toml",
        )
        p.add_argument("-v", "--verbose", action="store_true")
        if name in ("auto", "run"):
            p.add_argument("--max-tasks", type=int, default=None, help="stop after N tasks")
        if name == "audit":
            p.add_argument("--dimensions", default="", help="comma list, e.g. security,performance")
            p.add_argument("--to-tasks", action="store_true", help="queue the suggested tasks")
        if name == "bootstrap":
            p.add_argument("--force", action="store_true", help="run even if the docs exist")
        if name == "import-issues":
            p.add_argument(
                "--label", default="agentrix", help="issue label to import (default: agentrix)"
            )
            p.add_argument("--limit", type=int, default=30, help="most issues to import")
            p.add_argument("--repo", default=None, help="owner/name (default: this repo's remote)")
        if name == "docs-check":
            p.add_argument("files", nargs="*", help="files to check (default: changed files)")
    add_standalone_parsers(sub)
    for name in OFFICE_COMMANDS:
        sub.choices[name].add_argument(
            "--office",
            action="store_true",
            help="also open the 3D office for this run (starts it in the background)",
        )
    return parser


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", type=Path, default=None, help="default: <repo>/.agentrix/loop.toml")
    p.add_argument("-v", "--verbose", action="store_true")


def _change_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "ref",
        nargs="?",
        default=None,
        help="branch or commit to check (default: your working tree, uncommitted changes included)",
    )
    p.add_argument(
        "--base", default=None, help="compare against this branch (default: base_branch)"
    )


def _agent_args(p: argparse.ArgumentParser, what: str) -> None:
    p.add_argument(
        "--with",
        dest="agent",
        choices=SUPPORTED_AGENTS,
        default=None,
        help=f"agent CLI for {what} (default: [roles] in loop.toml)",
    )
    p.add_argument(
        "--strong",
        action="store_true",
        help="use the agent's strongest model for reviewing (costs more)",
    )


def add_standalone_parsers(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Subcommands that run one pipeline step on demand, outside the task queue."""
    p = sub.add_parser("do", help="run one task through the full pipeline now, skipping the queue")
    _common(p)
    p.add_argument("task", help='the task, e.g. "[quick] Fix the typo in the footer"')
    p.add_argument(
        "--with",
        dest="agent",
        choices=SUPPORTED_AGENTS,
        default=None,
        help="agent CLI that plans and builds (default: [roles] in loop.toml)",
    )
    p.add_argument(
        "--review-with",
        dest="review_agent",
        choices=SUPPORTED_AGENTS,
        default=None,
        help="agent CLI that reviews (default: [roles] in loop.toml)",
    )
    p.add_argument("--strong", action="store_true", help="strongest model for the reviews")

    p = sub.add_parser("plan", help="plan a task without building it")
    _common(p)
    p.add_argument("task", help="the task to plan")
    p.add_argument(
        "--with",
        dest="agent",
        choices=SUPPORTED_AGENTS,
        default=None,
        help="agent CLI that plans (default: [roles] in loop.toml)",
    )
    p.add_argument("--out", type=Path, default=None, help="also save the plan to this file")

    p = sub.add_parser("verify", help="checks, docs gate and test-first gate on a change (no AI)")
    _common(p)
    _change_args(p)
    p.add_argument(
        "--require-tests",
        action="store_true",
        help="fail when source code changed but no tests did",
    )

    p = sub.add_parser("review", help="code review of a branch or your working tree")
    _common(p)
    _change_args(p)
    _agent_args(p, "the reviewers")
    p.add_argument("--task", default="", help="what the change is meant to do (helps the review)")
    p.add_argument(
        "--only",
        default="correctness,quality",
        help="reviewers: correctness, quality, security (comma list; default: correctness,quality)",
    )

    p = sub.add_parser("security", help="security check of a branch, your working tree, or --full")
    _common(p)
    _change_args(p)
    _agent_args(p, "the security reviewer")
    p.add_argument("--task", default="", help="what the change is meant to do")
    p.add_argument("--full", action="store_true", help="audit the whole project for security")


def repo_root(start: Path) -> Path | None:
    """Top of the git repo containing start, or None."""
    try:
        return Path(git_ops.git(["rev-parse", "--show-toplevel"], start).strip())
    except (git_ops.GitError, OSError):
        return None


def parse_agents(value: str) -> tuple[str, ...]:
    """Turn --agents into a tuple of supported agent names."""
    if value == "all":
        return SUPPORTED_AGENTS
    if value == "auto":
        found = available_agents()
        return tuple(found) or SUPPORTED_AGENTS
    names = tuple(a.strip().lower() for a in value.split(",") if a.strip())
    unknown = [a for a in names if a not in SUPPORTED_AGENTS]
    if unknown:
        raise SystemExit(
            f"Unknown agent(s): {', '.join(unknown)}. Choose from {', '.join(SUPPORTED_AGENTS)}."
        )
    return names


def install_options(args: argparse.Namespace) -> InstallOptions:
    """Resolve scope, target folder and agents for install or uninstall."""
    agents = parse_agents(args.agents)
    if args.global_scope:
        return InstallOptions("global", Path.home(), agents, getattr(args, "update", False))
    start = (args.project or Path.cwd()).resolve()
    root = repo_root(start)
    if root is None:
        raise SystemExit(
            f"{start} is not inside a git repo. Run `git init` first, or use --global."
        )
    base = "main"
    try:
        base = git_ops.git(["rev-parse", "--abbrev-ref", "HEAD"], root).strip() or "main"
    except git_ops.GitError:
        pass
    return InstallOptions("project", root, agents, getattr(args, "update", False), base)


def cmd_install(args: argparse.Namespace) -> int:
    """Install and print a short summary with next steps."""
    opts = install_options(args)
    log = install(opts)
    where = "globally (~)" if opts.scope == "global" else str(opts.target)
    print(f"AGentrix installed {where} for: {', '.join(opts.agents)}")
    print(
        f"  {log.count('created')} created, {log.count('updated')} updated, "
        f"{log.count('merged')} settings merged, {log.count('skipped')} kept as they were"
    )
    for action, path in log.entries:
        if action.startswith("skipped (invalid"):
            print(f"  ! {path} is not valid JSON; hooks were not added there")
    if opts.scope == "project":
        print(
            "\nNext:\n  1. Review .agentrix/loop.toml ([verify].checks and [roles])\n"
            '  2. git add -A && git commit -m "Add AGentrix"\n'
            "  3. agentrix   (first run audits the project and writes the handoff docs)"
        )
    else:
        print(
            "\nEvery new Claude/Codex/Gemini session now has the agx-* agents, skills and guards.\n"
            "For the unattended loop in a repo, run `agentrix install` inside it."
        )
    return 0


def cmd_uninstall(args: argparse.Namespace) -> int:
    """Uninstall and print what was removed."""
    opts = install_options(args)
    log = uninstall(opts)
    print(
        f"AGentrix removed {log.count('removed')} items and cleaned {log.count('merged')} settings files."
    )
    if opts.scope == "project":
        print(
            "Kept: .agentrix/ (config, tasks, prompts) and docs/. Delete them by hand if you want."
        )
    return 0


def _version_of(exe: str) -> str:
    try:
        out = subprocess.run(
            [exe, "--version"], capture_output=True, text=True, timeout=15, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return "found, version unknown"
    return (
        (out.stdout or out.stderr).strip().splitlines()[0]
        if (out.stdout or out.stderr)
        else "found"
    )


def cmd_doctor() -> int:
    """Report the environment: Python, git, agent CLIs and install locations."""
    print(signature() + "\n")
    print(f"Python   {platform.python_version()}")
    print(f"git      {'ok' if shutil.which('git') else 'MISSING'}")
    for agent in SUPPORTED_AGENTS:
        path = shutil.which(agent)
        print(f"{agent:<8} {_version_of(agent) if path else 'not installed'}")
    print(f"\nGlobal install:  {'yes' if is_installed(Path.home()) else 'no'}")
    root = repo_root(Path.cwd())
    if root is None:
        print("Project:         (not in a git repo)")
        return 0
    print(f"Project install: {'yes' if is_installed(root) else 'no'}  ({root})")
    config = root / ".agentrix" / "loop.toml"
    if config.is_file():
        try:
            problems = preflight(load_config(config, repo_root=root))
        except ConfigError as exc:
            problems = [str(exc)]
        print("Loop config:     " + ("ok" if not problems else "; ".join(problems)))
    return 0


def run_loop_command(args: argparse.Namespace) -> int:
    """Load the project's loop config and dispatch a loop command."""
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    root = repo_root(Path.cwd())
    config = args.config or (root / ".agentrix" / "loop.toml" if root else None)
    if config is None or not config.is_file():
        print(NO_SETUP_MSG, file=sys.stderr)
        return 2
    try:
        cfg = load_config(config, repo_root=root)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2
    ctx = LoopContext.build(cfg)
    if getattr(args, "office", False):
        url = open_in_background(cfg.repo_root)
        print(
            f"Office: {url}" if url else "The office did not start; see .agentrix/office/server.log"
        )
    ctx.events.emit("session", command=args.command, detail=session_detail(args))

    try:
        if args.command in STANDALONE_COMMANDS:
            return run_standalone(ctx, args)
        if args.command == "status":
            return cmd_status(ctx)
        if args.command == "docs-check":
            return cmd_docs_check(ctx, args.files)
        if args.command == "import-issues":
            return cmd_import_issues(ctx, args.label, args.limit, args.repo)
        problems = preflight(cfg)
        if problems:
            print(
                "Preflight failed:\n" + "\n".join(f"  - {p}" for p in problems),
                file=sys.stderr,
            )
            return 2
        if args.command == "audit":
            return cmd_audit(ctx, args.dimensions, args.to_tasks)
        if args.command == "bootstrap":
            return cmd_bootstrap(ctx, args.force)
        if args.command == "run":
            return cmd_run(ctx, args.max_tasks)
        return cmd_auto(ctx, args.max_tasks)
    except git_ops.GitError as exc:
        print(f"Git error: {exc}", file=sys.stderr)
        return 2
    except StandaloneError as exc:
        print(str(exc), file=sys.stderr)
        return 2


def run_standalone(ctx: LoopContext, args: argparse.Namespace) -> int:
    """Dispatch do, plan, verify, review and security."""
    if args.command == "do":
        return cmd_do(ctx, args.task, args.agent, args.review_agent, args.strong)
    if args.command == "plan":
        return cmd_plan(ctx, args.task, args.agent, args.out)
    if args.command == "verify":
        return cmd_verify(ctx, args.ref, args.base, args.require_tests)
    if args.command == "review":
        return cmd_review(ctx, args.ref, args.base, args.task, args.only, args.agent, args.strong)
    return cmd_security(ctx, args.ref, args.base, args.task, args.agent, args.strong, args.full)


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and dispatch. With no command, runs `auto`."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0].startswith("-") and argv[0] not in ("-h", "--help", "--version")):
        argv.insert(0, "auto")
    args = build_parser().parse_args(argv)

    if args.command not in ("docs-check",):
        show_banner()
    if args.command == "install":
        return cmd_install(args)
    if args.command == "uninstall":
        return cmd_uninstall(args)
    if args.command == "doctor":
        return cmd_doctor()
    if args.command == "office":
        return cmd_office(args)
    return run_loop_command(args)


def session_detail(args: argparse.Namespace) -> str:
    """Short description of what this command works on, for the office's header."""
    for attr in ("task", "ref"):
        value = getattr(args, attr, None)
        if value:
            return str(value)
    if args.command in ("review", "security", "verify"):
        return "working tree"
    return ""


def cmd_office(args: argparse.Namespace) -> int:
    """Open (or with --stop, close) the office for the current repo."""
    root = repo_root(Path.cwd())
    if root is None:
        print("Run this inside a git repository.", file=sys.stderr)
        return 2
    if args.stop:
        print("Office closed." if stop_office(root) else "No office is running.")
        return 0
    try:
        return serve(root, args.port, open_page=not args.no_open, demo=args.demo)
    except OSError as exc:
        print(f"Could not start the office: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
