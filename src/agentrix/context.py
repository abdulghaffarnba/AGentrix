"""Shared runtime context: config, agent runner, prompt library and run folders."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from .agents import AgentRunner
from .config import LoopConfig
from .office.events import EventLog, OfficePaths
from .prompts import PromptLibrary
from .utils import slugify, utc_stamp


@dataclass(frozen=True)
class LoopContext:
    """Everything a pipeline step needs, built once per CLI invocation."""

    cfg: LoopConfig
    agents: AgentRunner
    prompts: PromptLibrary
    events: EventLog

    @classmethod
    def build(cls, cfg: LoopConfig) -> LoopContext:
        """Create the runner, prompt library and (office-only) event log from config."""
        limits = cfg.limits
        events = EventLog(OfficePaths.for_repo(cfg.repo_root))
        return cls(
            cfg=cfg,
            agents=AgentRunner(cfg.roles, limits.agent_timeout_s, limits.max_parallel, events),
            prompts=PromptLibrary(cfg.prompts_dir, limits.max_prompt_chars),
            events=events,
        )

    def new_run_dir(self, label: str) -> Path:
        """Create a unique folder under .agentrix/runs for one run's logs and artifacts."""
        base = self.cfg.runs_dir / f"{utc_stamp()}-{slugify(label, 30)}"
        path, n = base, 1
        while path.exists():
            n += 1
            path = base.with_name(f"{base.name}-{n}")
        path.mkdir(parents=True)
        return path

    def with_roles(self, overrides: dict[str, tuple[str, ...]]) -> LoopContext:
        """A copy of this context whose given roles run different commands."""
        if not overrides:
            return self
        return LoopContext.build(replace(self.cfg, roles={**self.cfg.roles, **overrides}))
