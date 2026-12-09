"""Builds the Claude Code plugin and the Gemini CLI extension from the packaged assets.

The generated files are committed so that `/plugin marketplace add` and
`gemini extensions install` work straight from GitHub. Never edit them by hand:
change src/agentrix/assets and run `python scripts/build_plugins.py`.

Layout (relative to the repo root):
- .claude-plugin/marketplace.json, plugins/claude/   Claude Code marketplace and plugin
- .agents/plugins/marketplace.json, plugins/codex/   Codex marketplace and skills-only plugin
- gemini-extension.json, GEMINI.md, skills/, agents/, hooks/   Gemini CLI extension (root,
  because Gemini installs an extension from the repository root)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import ASSETS, AUTHOR, AUTHOR_HANDLE, NAME, REPO_URL, __version__

PLUGIN_NAME = "agentrix"
DESCRIPTION = (
    "Plan-first agentic coding: spec, plan, test-first implementation, parallel review, "
    "debugging and full project audits. Crafted by AG."
)
HOOK_SCRIPTS = ("_common.py", "guard_paths.py", "session_start.py", "format_on_edit.py")
_PROMPT_REF = re.compile(r"\{\{PROMPTS\}\}/([\w/<>.-]+\.md)")


@dataclass
class Bundle:
    """Generated files keyed by repo-relative path, before they are written."""

    files: dict[str, str | bytes] = field(default_factory=dict)

    def add(self, rel: str, text: str) -> None:
        """Queue one text file."""
        self.files[rel] = text if text.endswith("\n") else text + "\n"

    def add_binary(self, rel: str, data: bytes) -> None:
        """Queue one binary file, such as an icon."""
        self.files[rel] = data


def _read(rel: str) -> str:
    return (ASSETS / rel).read_text(encoding="utf-8")


def _assets(folder: str) -> list[Path]:
    root = ASSETS / folder
    return sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def _json(data: object) -> str:
    return json.dumps(data, indent=2) + "\n"


def _hooks(command: str) -> dict[str, object]:
    """Shared hook layout; `command` is a template with {script}."""
    return {
        "guard": command.format(script="guard_paths.py"),
        "format": command.format(script="format_on_edit.py"),
        "session": command.format(script="session_start.py"),
    }


def _add_hook_scripts(bundle: Bundle, prefix: str) -> None:
    for script in HOOK_SCRIPTS:
        bundle.add(f"{prefix}hooks/{script}", _read(f"hooks/{script}"))


def _add_skills(bundle: Bundle, prefix: str, prompts_ref: str, with_references: bool) -> None:
    prompts = _assets("prompts")
    for skill in sorted(p for p in (ASSETS / "skills").iterdir() if p.is_dir()):
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        bundle.add(
            f"{prefix}skills/{skill.name}/SKILL.md", text.replace("{{PROMPTS}}", prompts_ref)
        )
        if with_references:
            # Skills carry their own copy of the prompts, so they work without any install step
            for prompt in prompts:
                rel = prompt.relative_to(ASSETS / "prompts").as_posix()
                bundle.add(
                    f"{prefix}skills/{skill.name}/references/{rel}",
                    prompt.read_text(encoding="utf-8"),
                )


def _inline_references(body: str) -> str:
    """Replace prompt-file references with the prompts themselves, appended to the agent."""
    names: list[str] = []
    for ref in _PROMPT_REF.findall(body):
        if "<dimension>" in ref:
            names += [
                p.relative_to(ASSETS / "prompts").as_posix() for p in _assets("prompts/audit")
            ]
        else:
            names.append(ref)
    unique = list(dict.fromkeys(n for n in names if (ASSETS / "prompts" / n).is_file()))
    text = body.replace("{{PROMPTS}}/", "reference ")
    if not unique:
        return text
    sections = [f"## Reference {n}\n\n{_read('prompts/' + n).strip()}" for n in unique]
    return text.rstrip() + "\n\nThe referenced files follow.\n\n" + "\n\n---\n\n".join(sections)


def build_claude(bundle: Bundle) -> None:
    """Claude Code marketplace at the repo root and the plugin under plugins/claude/."""
    owner = {"name": f"{AUTHOR} ({AUTHOR_HANDLE})", "url": f"https://github.com/{AUTHOR_HANDLE}"}
    bundle.add(
        ".claude-plugin/marketplace.json",
        _json(
            {
                "name": PLUGIN_NAME,
                "owner": owner,
                "description": DESCRIPTION,
                "plugins": [
                    {
                        "name": PLUGIN_NAME,
                        "source": "./plugins/claude",
                        "description": DESCRIPTION,
                        "category": "development",
                        "tags": ["planning", "code-review", "tdd", "debugging", "audit"],
                    }
                ],
            }
        ),
    )
    root = "plugins/claude/"
    bundle.add_binary(
        f"{root}.claude-plugin/icon.png", (ASSETS / "brand" / "icon.png").read_bytes()
    )
    bundle.add(
        f"{root}.claude-plugin/plugin.json",
        _json(
            {
                "name": PLUGIN_NAME,
                "displayName": NAME,
                "version": __version__,
                "description": DESCRIPTION,
                "author": owner,
                "homepage": REPO_URL,
                "repository": REPO_URL,
                "license": "MIT",
                "keywords": ["agentic-coding", "planning", "tdd", "code-review", "audit"],
                "icon": "./.claude-plugin/icon.png",
            }
        ),
    )
    prompts_ref = "${CLAUDE_PLUGIN_ROOT}/prompts"
    for prompt in _assets("prompts"):
        rel = prompt.relative_to(ASSETS / "prompts").as_posix()
        bundle.add(f"{root}prompts/{rel}", prompt.read_text(encoding="utf-8"))
    _add_skills(bundle, root, prompts_ref, with_references=False)
    for agent in _assets("claude/agents"):
        text = agent.read_text(encoding="utf-8").replace("{{PROMPTS}}", prompts_ref)
        bundle.add(f"{root}agents/{agent.name}", text)
    _add_hook_scripts(bundle, root)
    hooks = _hooks('python3 "${{CLAUDE_PLUGIN_ROOT}}/hooks/{script}"')
    edit_tools = "Edit|Write|MultiEdit"
    bundle.add(
        f"{root}hooks/hooks.json",
        _json(
            {
                "hooks": {
                    "SessionStart": [
                        {
                            "matcher": "startup",
                            "hooks": [{"type": "command", "command": hooks["session"]}],
                        }
                    ],
                    "PreToolUse": [
                        {
                            "matcher": edit_tools,
                            "hooks": [{"type": "command", "command": hooks["guard"]}],
                        }
                    ],
                    "PostToolUse": [
                        {
                            "matcher": edit_tools,
                            "hooks": [{"type": "command", "command": hooks["format"]}],
                        }
                    ],
                }
            }
        ),
    )


CODEX_PROMPTS = (
    "Audit this project and write the handoff docs",
    "Write a spec for a new feature",
    "Plan and implement a change test-first",
    "Debug a failing test or crash",
)


def build_codex(bundle: Bundle) -> None:
    """Codex marketplace and a skills-only plugin.

    Skills only: Codex runs plugin hooks just for desktop-app manual installs and excludes them
    from the public directory, and its patch-based edits do not expose a path to guard.
    """
    bundle.add(
        ".agents/plugins/marketplace.json",
        _json(
            {
                "name": PLUGIN_NAME,
                "interface": {"displayName": f"{NAME} by {AUTHOR}"},
                "plugins": [
                    {
                        "name": PLUGIN_NAME,
                        "source": {"source": "local", "path": "./plugins/codex"},
                        "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                        "category": "Productivity",
                    }
                ],
            }
        ),
    )
    root = "plugins/codex/"
    bundle.add_binary(f"{root}assets/icon.png", (ASSETS / "brand" / "icon.png").read_bytes())
    bundle.add(
        f"{root}plugin.json",
        _json(
            {
                "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
                "name": PLUGIN_NAME,
                "version": __version__,
                "description": DESCRIPTION,
                "author": {
                    "name": f"{AUTHOR} ({AUTHOR_HANDLE})",
                    "url": f"https://github.com/{AUTHOR_HANDLE}",
                },
                "homepage": REPO_URL,
                "repository": REPO_URL,
                "license": "MIT",
                "keywords": ["agentic-coding", "planning", "tdd", "code-review", "audit"],
                "extensions": {
                    "com.openai": {
                        "interface": {
                            "displayName": NAME,
                            "shortDescription": "Spec, plan, build test-first, review and audit, by AG",
                            "longDescription": DESCRIPTION,
                            "developerName": f"{AUTHOR} ({AUTHOR_HANDLE})",
                            "category": "Productivity",
                            "websiteURL": REPO_URL,
                            "defaultPrompt": list(CODEX_PROMPTS),
                            "brandColor": "#0328F5",
                            "composerIcon": "./assets/icon.png",
                            "logo": "./assets/icon.png",
                        }
                    }
                },
            }
        ),
    )
    # Skills carry their prompts in references/, so they work with no other files installed
    _add_skills(bundle, root, "references", with_references=True)


def build_gemini(bundle: Bundle) -> None:
    """Gemini CLI extension at the repo root."""
    bundle.add(
        "gemini-extension.json",
        _json(
            {
                "name": PLUGIN_NAME,
                "version": __version__,
                "description": DESCRIPTION,
                "contextFileName": "GEMINI.md",
            }
        ),
    )
    context = _read("rules/block.global.md").rstrip() + "\n" + _read("rules/global.gemini.md")
    bundle.add(
        "GEMINI.md",
        f"<!-- Generated by scripts/build_plugins.py from {NAME} assets. -->\n\n{context}",
    )
    _add_skills(bundle, "", "references", with_references=True)
    for agent in _assets("gemini/agents"):
        bundle.add(f"agents/{agent.name}", _inline_references(agent.read_text(encoding="utf-8")))
    _add_hook_scripts(bundle, "")
    hooks = _hooks('python3 "${{extensionPath}}/hooks/{script}"')
    edit_tools = "write_file|replace"
    bundle.add(
        "hooks/hooks.json",
        _json(
            {
                "hooks": {
                    "SessionStart": [{"hooks": [{"type": "command", "command": hooks["session"]}]}],
                    "BeforeTool": [
                        {
                            "matcher": edit_tools,
                            "hooks": [{"type": "command", "command": hooks["guard"]}],
                        }
                    ],
                    "AfterTool": [
                        {
                            "matcher": edit_tools,
                            "hooks": [{"type": "command", "command": hooks["format"]}],
                        }
                    ],
                }
            }
        ),
    )


def build_bundle() -> Bundle:
    """Every generated plugin file, in memory."""
    bundle = Bundle()
    build_claude(bundle)
    build_codex(bundle)
    build_gemini(bundle)
    return bundle


def _as_bytes(content: str | bytes) -> bytes:
    return content.encode("utf-8") if isinstance(content, str) else content


def _is_current(path: Path, content: str | bytes) -> bool:
    return path.is_file() and path.read_bytes() == _as_bytes(content)


def write_bundle(repo_root: Path, bundle: Bundle) -> list[str]:
    """Write files that differ; returns the paths written."""
    written = []
    for rel, content in sorted(bundle.files.items()):
        path = repo_root / rel
        if _is_current(path, content):
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_as_bytes(content))
        if rel.endswith(".py") and not rel.endswith("_common.py"):
            path.chmod(0o755)
        written.append(rel)
    return written


def zip_plugin(repo_root: Path, plugin_dir: str, out_file: Path) -> Path:
    """Zip a generated plugin folder (one top-level directory) for directory submission."""
    import zipfile

    source = repo_root / plugin_dir
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_file, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(p for p in source.rglob("*") if p.is_file()):
            archive.write(path, f"{PLUGIN_NAME}/{path.relative_to(source).as_posix()}")
    return out_file


def stale_files(repo_root: Path, bundle: Bundle) -> list[str]:
    """Generated paths whose committed content is missing or out of date."""
    return [
        rel
        for rel, content in sorted(bundle.files.items())
        if not _is_current(repo_root / rel, content)
    ]
