"""Shared helpers for AGentrix hooks (Claude Code and Gemini CLI). Standard library only."""

import json
import os
import sys
import tomllib
from typing import Any

CONFIG_REL = os.path.join(".agentrix", "loop.toml")
DEFAULT_PROTECTED = (".env", ".env.*", "secrets/*", "infra/*")
DEFAULT_DOCS = ("README.md", "docs/ARCHITECTURE.md", "docs/AUDIT.md")


def read_payload() -> dict[str, Any]:
    """Hook input JSON from stdin, or {} if absent or invalid."""
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def project_root(payload: dict[str, Any]) -> str:
    """Project root from Claude/Gemini env vars, the payload's cwd, or the process cwd."""
    for key in ("CLAUDE_PROJECT_DIR", "GEMINI_PROJECT_DIR"):
        if os.environ.get(key):
            return os.environ[key]
    return str(payload.get("cwd") or os.getcwd())


def load_config(root: str) -> dict[str, Any]:
    """The project's .agentrix/loop.toml as a dict, or {} when the project has none."""
    try:
        with open(os.path.join(root, CONFIG_REL), "rb") as handle:
            return tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def tool_file_path(payload: dict[str, Any]) -> str:
    """File path argument of an edit tool call (Claude and Gemini both use file_path)."""
    tool_input = payload.get("tool_input") or {}
    return str(tool_input.get("file_path") or tool_input.get("path") or "")
