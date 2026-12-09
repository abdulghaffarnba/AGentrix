#!/usr/bin/env python3
"""Pre-edit hook: blocks edits to protected paths. Works for Claude Code and Gemini CLI.

Protected globs come from [guards].protected_paths in .agentrix/loop.toml, with safe defaults.
Exit code 2 blocks the tool call; stderr is shown to the agent as the reason.
"""

import fnmatch
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _common import (
    DEFAULT_PROTECTED,
    load_config,
    project_root,
    read_payload,
    tool_file_path,
)


def relative_path(file_path: str, root: str) -> str:
    """Repo-relative POSIX path for a tool's file argument."""
    absolute = file_path if os.path.isabs(file_path) else os.path.join(root, file_path)
    try:
        return os.path.relpath(absolute, root).replace(os.sep, "/")
    except ValueError:
        return file_path


def main() -> int:
    """Exit 2 when the edit targets a protected path."""
    payload = read_payload()
    file_path = tool_file_path(payload)
    if not file_path:
        return 0
    root = project_root(payload)
    patterns = load_config(root).get("guards", {}).get("protected_paths", DEFAULT_PROTECTED)
    rel = relative_path(file_path, root)
    if any(fnmatch.fnmatch(rel, p) for p in patterns):
        print(
            f"AGentrix blocked an edit to '{rel}': it is a protected path. Ask the human instead.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
