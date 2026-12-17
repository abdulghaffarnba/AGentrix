"""Shared fixtures: a throwaway git repo with AGentrix installed, and stub-agent configs."""

from __future__ import annotations

import dataclasses
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STUB = Path(__file__).resolve().parent / "stub_agent.py"
sys.path.insert(0, str(ROOT / "src"))

from agentrix import ASSETS
from agentrix.config import OPTIONAL_ROLES, REQUIRED_ROLES, LoopConfig, load_config
from agentrix.context import LoopContext
from agentrix.installer import InstallOptions, install

PROMPTS = ASSETS / "prompts"


def git(repo: Path, *args: str) -> str:
    """Run git in repo and return stdout."""
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout


def init_repo(root: Path) -> Path:
    """Create a git repo on main with one seed commit."""
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "agx@test")
    git(root, "config", "user.name", "agx")
    (root / "README_SEED.txt").write_text("seed\n")
    (root / "pyproject.toml").write_text('[project]\nname = "demo"\nversion = "0.1.0"\n')
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root


@pytest.fixture(autouse=True)
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep every test away from the real home folder."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("AGENTRIX_NO_BANNER", "1")
    return home


@pytest.fixture
def bare_repo(tmp_path: Path) -> Path:
    """A git repo without AGentrix."""
    return init_repo(tmp_path / "bare")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A git repo with AGentrix installed for every agent and committed."""
    root = init_repo(tmp_path / "repo")
    install(InstallOptions("project", root, ("claude", "codex", "gemini")))
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "add agentrix")
    return root


@pytest.fixture
def make_ctx(repo: Path, tmp_path: Path):
    """Factory: a LoopContext whose roles run the stub agent with a given scenario."""

    def build(scenario: dict[str, str] | None = None, **overrides) -> LoopContext:
        scen = tmp_path / "scenario.json"
        scen.write_text(json.dumps(scenario or {}))
        roles = {
            r: (sys.executable, str(STUB), r, "{prompt}", str(scen))
            for r in (*REQUIRED_ROLES, *OPTIONAL_ROLES)
        }
        base: LoopConfig = load_config(repo / ".agentrix" / "loop.toml", repo_root=repo)
        test_first = overrides.pop(
            "test_first", dataclasses.replace(base.test_first, enabled=False)
        )
        cfg = dataclasses.replace(
            base,
            roles=roles,
            test_first=test_first,
            checks=overrides.pop("checks", ("true",)),
            audit=dataclasses.replace(
                base.audit, scanners=("echo scanner-ok", "definitely-not-a-tool-xyz")
            ),
            **overrides,
        )
        return LoopContext.build(cfg)

    return build


def calls(tmp_path: Path) -> list[str]:
    """Roles the stub was invoked as, in order."""
    log = tmp_path / "calls.log"
    return log.read_text().split() if log.exists() else []
