"""Cheap, deterministic repository facts so agents spend fewer tokens exploring."""

from __future__ import annotations

from collections import Counter
from pathlib import PurePosixPath

KEY_FILES = (
    "README.md",
    "AGENTS.md",
    "pyproject.toml",
    "uv.lock",
    "requirements.txt",
    "package.json",
    "Dockerfile",
    "docker-compose.yml",
    "compose.yaml",
    ".env.example",
    "alembic.ini",
    "docs/ARCHITECTURE.md",
    "docs/AUDIT.md",
    "docs/PROGRESS.md",
)
_SKIP_PREFIXES = (".agentrix/", ".claude/", ".codex/", ".agents/")


def describe_repo(files: list[str], max_listed: int = 250) -> str:
    """Summarise tracked files: languages, top-level layout, key files and a file list."""
    present = set(files)
    project = [f for f in files if not f.startswith(_SKIP_PREFIXES)]

    by_ext = Counter(PurePosixPath(f).suffix or "(none)" for f in project)
    top = Counter(f.split("/", 1)[0] + ("/" if "/" in f else "") for f in project)

    lines = [f"Tracked project files: {len(project)}"]
    lines.append("By extension: " + ", ".join(f"{ext} {n}" for ext, n in by_ext.most_common(10)))
    lines.append("Top level: " + ", ".join(f"{name} ({n})" for name, n in sorted(top.items())))
    lines.append(
        "Key files present: " + (", ".join(k for k in KEY_FILES if k in present) or "none")
    )
    missing = [
        k for k in ("README.md", "docs/ARCHITECTURE.md", "docs/PROGRESS.md") if k not in present
    ]
    if missing:
        lines.append("Key files missing: " + ", ".join(missing))

    listed = project[:max_listed]
    lines.append("\nFiles:")
    lines += [f"  {f}" for f in listed]
    if len(project) > max_listed:
        lines.append(f"  ... {len(project) - max_listed} more")
    return "\n".join(lines)
