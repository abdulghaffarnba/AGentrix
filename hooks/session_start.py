#!/usr/bin/env python3
"""Session-start hook: points the agent at the project audit when handoff docs are missing.

Prints JSON with hookSpecificOutput.additionalContext, which Claude Code and Gemini CLI both
add to the session. Projects with .agentrix/loop.toml run the audit first; other git repos
(global installs) only get it offered. Set AGENTRIX_SKIP_AUDIT=1 to silence it.
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _common import DEFAULT_DOCS, load_config, project_root, read_payload


def git_output(root: str, *args: str) -> str:
    """Stdout of a git command in root, or '' on any failure."""
    try:
        proc = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    except OSError:
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def build_message(root: str) -> str:
    """Instruction for the agent, or '' when nothing is missing."""
    if not git_output(root, "rev-parse", "--show-toplevel"):
        return ""
    config = load_config(root)
    docs = config.get("bootstrap", {}).get("required_docs", DEFAULT_DOCS)
    progress = config.get("state", {}).get("progress_file", "docs/PROGRESS.md")
    missing = [p for p in (*docs, progress) if not os.path.isfile(os.path.join(root, p))]
    if not missing:
        return ""

    prefix = config.get("git", {}).get("branch_prefix", "agx")
    pending = git_output(
        root, "branch", "--list", f"{prefix}/bootstrap-*", "--format=%(refname:short)"
    ).split()
    if pending:
        return (
            f"AGentrix: handoff docs are on unmerged branch '{pending[-1]}'. "
            "Before other work, remind the user to review and merge it."
        )

    files = ", ".join(missing)
    if config:
        return (
            f"AGentrix: this project is missing handoff docs: {files}. Before the user's task, "
            "tell the user in one line, then run the agx-project-audit skill. If the request is "
            "urgent or the user declines, do their task first and offer the audit after."
        )
    return (
        f"AGentrix: this repo has no handoff docs ({files}). After answering the user's first "
        "request, offer once to run the agx-project-audit skill. Do not run it unasked."
    )


def main() -> int:
    """Emit additional context for the session, if any."""
    if os.environ.get("AGENTRIX_SKIP_AUDIT") == "1":
        return 0
    message = build_message(project_root(read_payload()))
    if message:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "SessionStart",
                        "additionalContext": message,
                    }
                }
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
