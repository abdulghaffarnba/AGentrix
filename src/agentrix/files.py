"""Safe file edits for the installer: managed blocks, JSON settings merges, change tracking."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BLOCK_START = "<!-- AGentrix:start (managed by `agentrix install`; edits inside are replaced) -->"
BLOCK_END = "<!-- AGentrix:end -->"
_BLOCK = re.compile(r"<!-- AGentrix:start.*?-->.*?<!-- AGentrix:end -->\n?", re.DOTALL)
HOOK_MARKER = "agentrix/hooks/"


@dataclass
class ChangeLog:
    """Records what an install or uninstall did, for the summary and for tests."""

    entries: list[tuple[str, str]] = field(default_factory=list)

    def add(self, action: str, path: Path) -> None:
        """Record one action (created, updated, merged, skipped, removed) on a path."""
        self.entries.append((action, str(path)))

    def count(self, action: str) -> int:
        """How many entries have this action."""
        return sum(1 for a, _ in self.entries if a == action)


def wrap_block(body: str) -> str:
    """Surround text with the managed-block markers."""
    return f"{BLOCK_START}\n{body.strip()}\n{BLOCK_END}\n"


def upsert_block(path: Path, body: str, log: ChangeLog, header: str = "") -> None:
    """Insert or replace the managed block in a markdown file, keeping everything else."""
    block = wrap_block(body)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((header + "\n" if header else "") + block, encoding="utf-8")
        log.add("created", path)
        return
    text = path.read_text(encoding="utf-8")
    new = (
        _BLOCK.sub(lambda _: block, text, count=1)
        if _BLOCK.search(text)
        else (text.rstrip() + "\n\n" + block)
    )
    if new != text:
        path.write_text(new, encoding="utf-8")
        log.add("updated", path)
    else:
        log.add("skipped", path)


def remove_block(path: Path, log: ChangeLog) -> None:
    """Delete the managed block from a file; delete the file if nothing else is left."""
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if not _BLOCK.search(text):
        return
    rest = _BLOCK.sub("", text).strip()
    if rest in ("", "@AGENTS.md"):
        path.unlink()
    else:
        path.write_text(rest + "\n", encoding="utf-8")
    log.add("removed", path)


def write_file(
    path: Path, text: str, log: ChangeLog, overwrite: bool, executable: bool = False
) -> None:
    """Write a file; existing files are kept unless overwrite is true."""
    if path.exists() and not overwrite:
        log.add("skipped", path)
        return
    existed = path.exists()
    if existed and path.read_text(encoding="utf-8") == text:
        log.add("skipped", path)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if executable:
        path.chmod(0o755)
    log.add("updated" if existed else "created", path)


def remove_path(path: Path, log: ChangeLog) -> None:
    """Delete a file or folder if it exists."""
    if path.is_dir():
        shutil.rmtree(path)
        log.add("removed", path)
    elif path.exists():
        path.unlink()
        log.add("removed", path)


def ensure_lines(path: Path, lines: list[str], log: ChangeLog) -> None:
    """Append any missing lines (used for .gitignore)."""
    existing = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    missing = [line for line in lines if line not in existing]
    if not missing:
        return
    with path.open("a", encoding="utf-8") as handle:
        if existing and existing[-1].strip():
            handle.write("\n")
        handle.write("# AGentrix\n" + "\n".join(missing) + "\n")
    log.add("updated", path)


def load_json(path: Path) -> dict[str, Any] | None:
    """Parse a JSON settings file; {} if absent, None if it is not valid JSON."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def save_json(path: Path, data: dict[str, Any], log: ChangeLog) -> None:
    """Write settings JSON, keeping a one-time backup of the user's original."""
    backup = path.with_name(path.name + ".agentrix.bak")
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    log.add("merged", path)


def add_hook(settings: dict[str, Any], event: str, command: str, matcher: str | None) -> bool:
    """Add a command hook unless an AGentrix hook with the same script is already there."""
    script = command.split(HOOK_MARKER, 1)[-1].split()[0].strip('"')
    groups = settings.setdefault("hooks", {}).setdefault(event, [])
    for group in groups:
        for hook in group.get("hooks", []):
            if HOOK_MARKER + script in str(hook.get("command", "")):
                hook["command"] = command
                return False
    entry: dict[str, Any] = {"hooks": [{"type": "command", "command": command}]}
    if matcher:
        entry = {"matcher": matcher, **entry}
    groups.append(entry)
    return True


def remove_hooks(settings: dict[str, Any]) -> bool:
    """Strip every AGentrix hook from settings; return True if anything changed."""
    changed = False
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        kept_groups = []
        for group in hooks[event]:
            kept = [
                h for h in group.get("hooks", []) if HOOK_MARKER not in str(h.get("command", ""))
            ]
            changed |= len(kept) != len(group.get("hooks", []))
            if kept:
                kept_groups.append({**group, "hooks": kept})
        if kept_groups:
            hooks[event] = kept_groups
        else:
            del hooks[event]
    if not hooks and "hooks" in settings:
        del settings["hooks"]
    return changed


def add_unique(items: list[Any], new: list[Any]) -> list[Any]:
    """Append items not already present, preserving order."""
    return items + [n for n in new if n not in items]
