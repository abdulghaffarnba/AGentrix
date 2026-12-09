"""Tests for the generated Claude Code plugin and Gemini CLI extension."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from conftest import ROOT

from agentrix import __version__
from agentrix.plugins import build_bundle, stale_files

BUNDLE = build_bundle()


def test_committed_plugin_files_are_in_sync():
    """Generated files in the repo match the assets; run scripts/build_plugins.py if this fails."""
    assert stale_files(ROOT, BUNDLE) == []


def test_no_unresolved_placeholders():
    """Every {{PROMPTS}} reference is resolved for its target."""
    leftovers = [p for p, c in BUNDLE.files.items() if isinstance(c, str) and "{{PROMPTS}}" in c]
    assert leftovers == []


def test_every_skill_ships_in_both_targets():
    """All skills, including agx-spec and agx-debug, are in the Claude plugin and the Gemini extension."""
    skills = {"agx-spec", "agx-debug", "agx-plan-and-implement", "agx-project-audit"}
    for skill in skills:
        assert f"plugins/claude/skills/{skill}/SKILL.md" in BUNDLE.files
        assert f"skills/{skill}/SKILL.md" in BUNDLE.files
        assert f"skills/{skill}/references/plan.md" in BUNDLE.files


def test_manifests_and_hooks():
    """Manifests carry the version and signature; hooks use each tool's path variable and events."""
    plugin = json.loads(BUNDLE.files["plugins/claude/.claude-plugin/plugin.json"])
    gemini = json.loads(BUNDLE.files["gemini-extension.json"])
    market = json.loads(BUNDLE.files[".claude-plugin/marketplace.json"])
    assert plugin["version"] == gemini["version"] == __version__
    assert "AG" in plugin["author"]["name"] and market["plugins"][0]["source"] == "./plugins/claude"

    claude_hooks = json.loads(BUNDLE.files["plugins/claude/hooks/hooks.json"])["hooks"]
    gemini_hooks = json.loads(BUNDLE.files["hooks/hooks.json"])["hooks"]
    assert set(claude_hooks) == {"SessionStart", "PreToolUse", "PostToolUse"}
    assert set(gemini_hooks) == {"SessionStart", "BeforeTool", "AfterTool"}
    assert "${CLAUDE_PLUGIN_ROOT}" in json.dumps(claude_hooks)
    assert "${extensionPath}" in json.dumps(gemini_hooks)


def test_gemini_agents_are_self_contained():
    """Gemini cannot resolve paths in agent files, so prompts are inlined."""
    planner = BUNDLE.files["agents/agx-planner.md"]
    assert isinstance(planner, str) and "## Reference plan.md" in planner
    assert "You are the PLANNER" in planner


@pytest.mark.skipif(shutil.which("claude") is None, reason="Claude Code CLI not installed")
def test_claude_validator_accepts_plugin():
    """Claude Code's own validator passes the plugin in strict mode."""
    run = subprocess.run(
        ["claude", "plugin", "validate", str(ROOT / "plugins" / "claude"), "--strict"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
