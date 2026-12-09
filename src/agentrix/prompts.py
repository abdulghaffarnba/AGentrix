"""Loads role prompt templates and fills their placeholders.

Project prompts in .agentrix/prompts override the defaults packaged with AGentrix.
"""

from __future__ import annotations

from pathlib import Path

from . import ASSETS
from .utils import clip

PACKAGED_PROMPTS = ASSETS / "prompts"


class PromptLibrary:
    """Renders editable markdown prompt templates, clipped to a safe argv size."""

    def __init__(self, prompts_dir: Path, max_chars: int) -> None:
        self.search = (prompts_dir, PACKAGED_PROMPTS)
        self.max_chars = max_chars

    def path(self, name: str) -> Path | None:
        """Location of a template such as 'audit/security', project copy first."""
        for folder in self.search:
            candidate = folder / f"{name}.md"
            if candidate.is_file():
                return candidate
        return None

    def raw(self, name: str) -> str:
        """Return a template's text unchanged."""
        path = self.path(name)
        if path is None:
            raise FileNotFoundError(f"Prompt template missing: {name}.md")
        return path.read_text(encoding="utf-8")

    def render(self, name: str, **values: str) -> str:
        """Fill {placeholders} with plain replacement, so braces in values stay intact."""
        text = self.raw(name)
        for key, value in values.items():
            text = text.replace("{" + key + "}", value)
        return clip(text, self.max_chars)
