"""Shared runtime context: config, agent runner, prompt library and run folders."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .agents import AgentRunner
from .config import LoopConfig
from .prompts import PromptLibrary
from .utils import slugify, utc_stamp


@dataclass(frozen=True)
class LoopContext:
    """Everything a pipeline step needs, built once per CLI invocation."""

    cfg: LoopConfig
    agents: AgentRunner
    prompts: PromptLibrary

    @classmethod
    def build(cls, cfg: LoopConfig) -> LoopContext:
        """Create the runner and prompt library from config."""
        limits = cfg.limits
        return cls(
            cfg=cfg,
            agents=AgentRunner(cfg.roles, limits.agent_timeout_s, limits.max_parallel),
            prompts=PromptLibrary(cfg.prompts_dir, limits.max_prompt_chars),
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
