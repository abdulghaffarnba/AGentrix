"""Agent providers (Claude, Codex, Gemini) and team settings for multi-provider orchestration.

Each provider has three command shapes, so a role can be given the right capability and cost:
- strong: read-only, strongest model (planning)
- cheap:  read-only, cheaper model (reviews, audits)
- write:  allowed to edit files (implementation)
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from typing import Any

from .config_types import ConfigError

PROMPT_PLACEHOLDER = "{prompt}"
MODES = ("strong", "cheap", "write")
WORK_ROLES = ("plan", "code", "tests", "docs", "review", "audit")


@dataclass(frozen=True)
class Provider:
    """One agent CLI: its commands per mode, concurrency cap and declared strengths."""

    name: str
    strong: tuple[str, ...]
    cheap: tuple[str, ...]
    write: tuple[str, ...]
    max_parallel: int
    strengths: tuple[str, ...]

    def command(self, mode: str) -> tuple[str, ...]:
        """Argv template for a mode: strong, cheap or write."""
        if mode not in MODES:
            raise ValueError(f"Unknown mode {mode!r}")
        return {"strong": self.strong, "cheap": self.cheap, "write": self.write}[mode]

    @property
    def available(self) -> bool:
        """True when the provider's CLI is on PATH."""
        return shutil.which(self.write[0]) is not None


@dataclass(frozen=True)
class TeamSettings:
    """How the team pipeline plans and parallelises work."""

    enabled: bool
    planner: str
    max_packages: int
    prefer: dict[str, tuple[str, ...]]

    def ranked(self, role: str, candidates: list[str]) -> list[str]:
        """Candidates ordered by the preference list for a role; unlisted ones last."""
        order = list(self.prefer.get(role, ()))
        return sorted(candidates, key=lambda n: order.index(n) if n in order else len(order))


def _argv(table: dict[str, Any], key: str, owner: str) -> tuple[str, ...]:
    value = table.get(key)
    if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"providers.{owner}.{key} must be a non-empty list of strings")
    if not any(PROMPT_PLACEHOLDER in part for part in value):
        raise ConfigError(f"providers.{owner}.{key} must contain {PROMPT_PLACEHOLDER}")
    return tuple(value)


def load_providers(table: dict[str, Any]) -> dict[str, Provider]:
    """Parse [providers.<name>] tables."""
    providers: dict[str, Provider] = {}
    for name, raw in table.items():
        if not isinstance(raw, dict):
            raise ConfigError(f"[providers.{name}] must be a table")
        cap = raw.get("max_parallel", 2)
        if not isinstance(cap, int) or isinstance(cap, bool) or cap < 1:
            raise ConfigError(f"providers.{name}.max_parallel must be a positive integer")
        strengths = raw.get("strengths", [])
        if not isinstance(strengths, list) or not all(isinstance(s, str) for s in strengths):
            raise ConfigError(f"providers.{name}.strengths must be a list of strings")
        providers[name] = Provider(
            name=name,
            strong=_argv(raw, "strong", name),
            cheap=_argv(raw, "cheap", name),
            write=_argv(raw, "write", name),
            max_parallel=cap,
            strengths=tuple(strengths),
        )
    return providers


def load_team(table: dict[str, Any], providers: dict[str, Provider]) -> TeamSettings:
    """Parse [team] and [team.prefer]; team mode needs at least one provider."""
    prefer_raw = table.get("prefer", {})
    if not isinstance(prefer_raw, dict):
        raise ConfigError("[team.prefer] must be a table")
    prefer: dict[str, tuple[str, ...]] = {}
    for role, names in prefer_raw.items():
        if role not in WORK_ROLES:
            raise ConfigError(f"team.prefer.{role}: unknown role (use {', '.join(WORK_ROLES)})")
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise ConfigError(f"team.prefer.{role} must be a list of provider names")
        prefer[role] = tuple(names)
    max_packages = table.get("max_packages", 4)
    if not isinstance(max_packages, int) or isinstance(max_packages, bool) or max_packages < 1:
        raise ConfigError("team.max_packages must be a positive integer")
    planner = str(table.get("planner", "auto"))
    if planner != "auto" and planner not in providers:
        raise ConfigError(f"team.planner {planner!r} is not a configured provider")
    return TeamSettings(
        enabled=bool(table.get("enabled", False)) and bool(providers),
        planner=planner,
        max_packages=max_packages,
        prefer=prefer,
    )
