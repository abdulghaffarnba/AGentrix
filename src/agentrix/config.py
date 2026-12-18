"""Loads .agentrix/loop.toml into typed, validated settings for every loop component."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config_types import ConfigError
from .providers import Provider, TeamSettings, load_providers, load_team
from .tdd import TestFirstSettings

__all__ = ["ConfigError", "LoopConfig", "load_config"]

PROMPT_PLACEHOLDER = "{prompt}"
REQUIRED_ROLES = (
    "planner",
    "implementer",
    "reviewer_correctness",
    "reviewer_quality",
    "auditor",
    "synthesizer",
    "doc_writer",
)
# Optional roles and the required role whose command they reuse when not configured
OPTIONAL_ROLES = {"reviewer_security": "reviewer_correctness"}


@dataclass(frozen=True)
class Limits:
    """Retry, size, time and concurrency limits."""

    max_tries: int
    max_diff_lines: int
    agent_timeout_s: int
    check_timeout_s: int
    max_parallel: int
    max_prompt_chars: int


@dataclass(frozen=True)
class DocsGate:
    """Settings for the deterministic documentation check."""

    enabled: bool
    exclude: tuple[str, ...]
    forbid_comment_patterns: tuple[str, ...]


@dataclass(frozen=True)
class Pipeline:
    """Which reviewers run, and whether large tasks are stopped at planning."""

    block_large: bool
    reviewers: tuple[str, ...]
    reviewers_small: tuple[str, ...]


@dataclass(frozen=True)
class Audit:
    """Audit report location, dimensions and deterministic scanners."""

    report_file: Path
    dimensions: tuple[str, ...]
    scanners: tuple[str, ...]


@dataclass(frozen=True)
class Bootstrap:
    """Which documents must exist, and what the doc writer may touch."""

    required_docs: tuple[str, ...]
    doc_allowed_paths: tuple[str, ...]
    queue_suggested_tasks: bool


DEFAULT_TEST_GLOBS = (
    "tests/*",
    "*/tests/*",
    "test_*.py",
    "*_test.py",
    "*.test.ts",
    "*.test.tsx",
    "*.test.js",
    "*.test.jsx",
    "*.spec.ts",
    "*.spec.js",
    "*_test.go",
    "__tests__/*",
)
DEFAULT_NOT_RUNNABLE = ("conftest.py", "__init__.py", "*/fixtures/*", "fixtures/*")
DEFAULT_CODE_SUFFIXES = (".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".kt")


@dataclass(frozen=True)
class LoopConfig:
    """All loop settings, with paths resolved against the repo root."""

    repo_root: Path
    base_branch: str
    worktree_dir: Path
    branch_prefix: str
    tasks_file: Path
    progress_file: Path
    runs_dir: Path
    prompts_dir: Path
    limits: Limits
    protected_paths: tuple[str, ...]
    loop_only_protected: tuple[str, ...]
    checks: tuple[str, ...]
    docs_gate: DocsGate
    test_first: TestFirstSettings
    pipeline: Pipeline
    roles: dict[str, tuple[str, ...]]
    audit: Audit
    bootstrap: Bootstrap
    open_pr: bool
    commit_trailer: bool
    providers: dict[str, Provider]
    team: TeamSettings
    webhook_env: str

    @property
    def worktree_protected(self) -> tuple[str, ...]:
        """Paths no agent may change inside a loop worktree."""
        return self.protected_paths + self.loop_only_protected


def _table(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name, {})
    if not isinstance(value, dict):
        raise ConfigError(f"[{name}] must be a table")
    return value


def _pos_int(table: dict[str, Any], key: str, default: int) -> int:
    value = table.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ConfigError(f"{key} must be a positive integer, got {value!r}")
    return value


def _strings(
    table: dict[str, Any],
    key: str,
    default: list[str] | None = None,
    required: bool = False,
) -> tuple[str, ...]:
    value = table.get(key, default or [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{key} must be a list of strings")
    if required and not value:
        raise ConfigError(f"{key} must not be empty")
    return tuple(value)


def _roles(table: dict[str, Any]) -> dict[str, tuple[str, ...]]:
    roles: dict[str, tuple[str, ...]] = {}
    for name in REQUIRED_ROLES:
        cmd = _strings(table, name, required=True)
        if not any(PROMPT_PLACEHOLDER in part for part in cmd):
            raise ConfigError(f"roles.{name} must contain {PROMPT_PLACEHOLDER}")
        roles[name] = cmd
    for name, fallback in OPTIONAL_ROLES.items():
        cmd = _strings(table, name) or roles[fallback]
        if not any(PROMPT_PLACEHOLDER in part for part in cmd):
            raise ConfigError(f"roles.{name} must contain {PROMPT_PLACEHOLDER}")
        roles[name] = cmd
    return roles


def _test_first(table: dict[str, Any]) -> TestFirstSettings:
    command = str(table.get("command", ""))
    return TestFirstSettings(
        # The gate needs a way to run tests; without a command it stays off
        enabled=bool(table.get("enabled", True)) and bool(command),
        require_tests=bool(table.get("require_tests", True)),
        command=command,
        test_globs=_strings(table, "test_globs", list(DEFAULT_TEST_GLOBS)),
        not_runnable=_strings(table, "not_runnable", list(DEFAULT_NOT_RUNNABLE)),
        code_suffixes=_strings(table, "code_suffixes", list(DEFAULT_CODE_SUFFIXES)),
    )


def load_config(config_path: Path, repo_root: Path | None = None) -> LoopConfig:
    """Parse and validate loop.toml. The repo root defaults to the config's grandparent."""
    config_path = config_path.resolve()
    if not config_path.is_file():
        raise ConfigError(f"Config not found: {config_path}")
    with config_path.open("rb") as handle:
        data = tomllib.load(handle)

    root = (repo_root or config_path.parent.parent).resolve()
    git, state, limits = (
        _table(data, "git"),
        _table(data, "state"),
        _table(data, "limits"),
    )
    guards, verify, gate = (
        _table(data, "guards"),
        _table(data, "verify"),
        _table(data, "docs_gate"),
    )
    pipe, audit, boot = (
        _table(data, "pipeline"),
        _table(data, "audit"),
        _table(data, "bootstrap"),
    )
    roles = _roles(_table(data, "roles"))
    providers = load_providers(_table(data, "providers"))

    pipeline = Pipeline(
        block_large=bool(pipe.get("block_large", True)),
        reviewers=_strings(pipe, "reviewers", ["reviewer_correctness", "reviewer_quality"]),
        reviewers_small=_strings(pipe, "reviewers_small", ["reviewer_correctness"]),
    )
    unknown = set(pipeline.reviewers + pipeline.reviewers_small) - roles.keys()
    if unknown:
        raise ConfigError(f"pipeline reviewers not defined in [roles]: {sorted(unknown)}")

    return LoopConfig(
        repo_root=root,
        base_branch=str(git.get("base_branch", "main")),
        worktree_dir=root / str(git.get("worktree_dir", ".agentrix/worktrees")),
        branch_prefix=str(git.get("branch_prefix", "agx")),
        tasks_file=root / str(state.get("tasks_file", ".agentrix/tasks.md")),
        progress_file=root / str(state.get("progress_file", "docs/PROGRESS.md")),
        runs_dir=root / str(state.get("runs_dir", ".agentrix/runs")),
        prompts_dir=root / str(state.get("prompts_dir", ".agentrix/prompts")),
        limits=Limits(
            max_tries=_pos_int(limits, "max_tries", 3),
            max_diff_lines=_pos_int(limits, "max_diff_lines", 400),
            agent_timeout_s=_pos_int(limits, "agent_timeout_s", 1500),
            check_timeout_s=_pos_int(limits, "check_timeout_s", 900),
            max_parallel=_pos_int(limits, "max_parallel", 3),
            max_prompt_chars=_pos_int(limits, "max_prompt_chars", 100_000),
        ),
        protected_paths=_strings(guards, "protected_paths"),
        loop_only_protected=_strings(
            guards, "loop_only_protected", [".agentrix/*", "docs/PROGRESS.md"]
        ),
        checks=_strings(verify, "checks", required=True),
        docs_gate=DocsGate(
            enabled=bool(gate.get("enabled", True)),
            exclude=_strings(gate, "exclude"),
            forbid_comment_patterns=_strings(gate, "forbid_comment_patterns"),
        ),
        test_first=_test_first(_table(data, "test_first")),
        pipeline=pipeline,
        roles=roles,
        audit=Audit(
            report_file=Path(str(audit.get("report_file", "docs/AUDIT.md"))),
            dimensions=_strings(audit, "dimensions", required=True),
            scanners=_strings(audit, "scanners"),
        ),
        bootstrap=Bootstrap(
            required_docs=_strings(boot, "required_docs", ["README.md", "docs/ARCHITECTURE.md"]),
            doc_allowed_paths=_strings(boot, "doc_allowed_paths", ["*.md"]),
            queue_suggested_tasks=bool(boot.get("queue_suggested_tasks", True)),
        ),
        open_pr=bool(_table(data, "delivery").get("open_pr", False)),
        commit_trailer=bool(_table(data, "delivery").get("commit_trailer", True)),
        providers=providers,
        team=load_team(_table(data, "team"), providers),
        webhook_env=str(_table(data, "notify").get("webhook_env", "")),
    )
