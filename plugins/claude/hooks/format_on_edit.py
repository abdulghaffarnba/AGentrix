#!/usr/bin/env python3
"""Post-edit hook: formats the edited file with the project's own formatter, if it has one.

Python uses ruff (via uv when available); JS/TS uses the project's local prettier.
Best effort: never fails the agent's turn.
"""

import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _common import project_root, read_payload, tool_file_path

JS_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".css", ".json", ".md")


def commands_for(path: str, root: str) -> list[list[str]]:
    """Formatter commands to run for this file, based on what the project has."""
    if path.endswith(".py"):
        if shutil.which("uv") and os.path.isfile(os.path.join(root, "pyproject.toml")):
            ruff = ["uv", "run", "--quiet", "ruff"]
        elif shutil.which("ruff"):
            ruff = ["ruff"]
        else:
            return []
        return [
            [*ruff, "format", "--quiet", path],
            [*ruff, "check", "--fix", "--quiet", path],
        ]
    prettier = os.path.join(root, "node_modules", ".bin", "prettier")
    if path.endswith(JS_SUFFIXES) and os.path.isfile(prettier):
        return [[prettier, "--write", "--log-level", "silent", path]]
    return []


def main() -> int:
    """Run the formatters quietly, ignoring every failure."""
    payload = read_payload()
    path = tool_file_path(payload)
    if not path:
        return 0
    root = project_root(payload)
    for cmd in commands_for(path, root):
        try:
            subprocess.run(cmd, cwd=root, capture_output=True, timeout=60, check=False)
        except (OSError, subprocess.SubprocessError):
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
