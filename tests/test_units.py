"""Unit tests for config, state, parsing, guards, docs gate, prompts and facts."""

from __future__ import annotations

import pytest
from conftest import PROMPTS

from agentrix.agents import (
    extract_section,
    extract_tasks,
    parse_complexity,
    parse_verdict,
    render_cmd,
)
from agentrix.config import OPTIONAL_ROLES, REQUIRED_ROLES, ConfigError, load_config
from agentrix.docs_gate import check_source
from agentrix.facts import describe_repo
from agentrix.guards import outside_allowed, protected_hits
from agentrix.pipeline import review_template
from agentrix.prompts import PromptLibrary
from agentrix.state import TaskStatus, add_tasks, next_pending, read_tasks, set_status
from agentrix.utils import clip, fingerprint, slugify

FORBID = (r"^#\s*[=\-]{3,}",)


def test_generated_config_loads(repo):
    """The loop.toml written by install is valid and defines every role."""
    cfg = load_config(repo / ".agentrix" / "loop.toml")
    assert set(cfg.roles) == set(REQUIRED_ROLES) | set(OPTIONAL_ROLES)
    assert ".agentrix/*" in cfg.worktree_protected
    assert "docs/PROGRESS.md" in cfg.worktree_protected
    assert cfg.commit_trailer


def test_config_rejects_unknown_reviewer(repo, tmp_path):
    """A reviewer listed in [pipeline] must exist in [roles]."""
    text = (repo / ".agentrix" / "loop.toml").read_text()
    text = text.replace('reviewers_small = ["reviewer_correctness"]', 'reviewers_small = ["ghost"]')
    path = tmp_path / ".agentrix" / "loop.toml"
    path.parent.mkdir()
    path.write_text(text)
    with pytest.raises(ConfigError, match="ghost"):
        load_config(path)


def test_every_role_and_reviewer_has_a_prompt(repo):
    """Each pipeline prompt referenced by code exists."""
    prompts = PROMPTS
    for name in (
        "plan",
        "implement",
        "bootstrap_docs",
        "audit/_base",
        "audit/synthesize",
        review_template("reviewer_correctness"),
        review_template("reviewer_quality"),
    ):
        assert (prompts / f"{name}.md").is_file(), name
    for dim in load_config(repo / ".agentrix" / "loop.toml").audit.dimensions:
        assert (prompts / "audit" / f"{dim}.md").is_file(), dim


def test_prompt_render_fills_placeholders_and_clips():
    """Known placeholders are replaced; braces in values survive; output is clipped."""
    lib = PromptLibrary(PROMPTS, max_chars=100_000)
    text = lib.render("plan", task="Add {x} handling", repo_facts="facts")
    assert "Add {x} handling" in text and "{task}" not in text
    small = PromptLibrary(PROMPTS, 500)
    assert len(small.render("plan", task="t", repo_facts="f" * 5000)) <= 500


def test_task_queue_status_quick_and_dedupe(tmp_path):
    """Tasks parse, quick tags are recognised, statuses update and duplicates are skipped."""
    f = tmp_path / "tasks.md"
    f.write_text("# q\n- [x] old\n- [ ] [quick] fix typo\n- [ ] second\n")
    task = next_pending(f)
    assert task and task.quick and task.description == "fix typo"
    set_status(f, task, TaskStatus.STUCK)
    assert [t.status for t in read_tasks(f)] == [
        TaskStatus.DONE,
        TaskStatus.STUCK,
        TaskStatus.PENDING,
    ]
    assert add_tasks(f, ["second", "third"], "test") == 1


def test_guards():
    """Protected globs and allow-lists match as expected."""
    assert protected_hits(["src/a.py", ".env", "infra/x.tf"], [".env", "infra/*"]) == [
        ".env",
        "infra/x.tf",
    ]
    assert outside_allowed(["README.md", "docs/a.md", "src/a.py"], ["*.md"]) == ["src/a.py"]


def test_parsers():
    """Verdict, complexity, sections and task lines are read from the last occurrence."""
    assert parse_verdict("ok\nVERDICT: APPROVE").approved
    assert not parse_verdict("VERDICT: APPROVE\nhmm\nVERDICT: CHANGES").approved
    assert not parse_verdict("no verdict").approved
    assert parse_complexity("plan\nCOMPLEXITY: Large") == "large"
    assert parse_complexity("no rating") == ""
    md = "## Summary\nGood.\n## Suggested tasks\n- [ ] one\n- [ ] two\n## Other\n- [ ] not me\n"
    assert extract_section(md, "Summary") == "Good."
    assert extract_tasks(md, "Suggested tasks") == ["one", "two"]
    assert render_cmd(["a", "{prompt}"], "x {y}") == ["a", "x {y}"]


def test_text_helpers():
    """Clip keeps both ends; fingerprints ignore volatile numbers; slugs are git-safe."""
    clipped = clip("A" * 100 + "B" * 100, 120)
    assert clipped.startswith("A") and clipped.endswith("B") and len(clipped) <= 140
    assert fingerprint("failed in 1.2s line 40") == fingerprint("failed in 9.9s line 41")
    assert fingerprint("AssertionError") != fingerprint("ImportError")
    assert slugify("Add retry to RSS fetcher!") == "add-retry-to-rss-fetcher"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('"""Mod."""\n\ndef f():\n    """Do f."""\n', []),
        ("# Module header comment\n\ndef _private():\n    pass\n", []),
        ("", []),
        ("def f():\n    pass\n", ["module has no purpose", "'f' has no purpose"]),
        (
            '"""Mod."""\nclass A:\n    """A."""\n    def run(self):\n        pass\n',
            ["'A.run'"],
        ),
        ('"""Mod."""\n# ==========\nx = 1\n', ["divider-style"]),
        ('"""Mod."""\ns = "# ===== not a comment"\n', []),
        ("def broken(:\n", ["cannot parse"]),
    ],
)
def test_docs_gate(source, expected):
    """The gate flags missing purpose docs and divider comments, and nothing else."""
    messages = [i.message for i in check_source(source, "m.py", FORBID)]
    assert len(messages) == len(expected)
    for fragment, message in zip(expected, messages, strict=True):
        assert fragment in message


def test_describe_repo_skips_tooling_and_flags_missing_docs():
    """Facts list project files only and call out missing handoff docs."""
    text = describe_repo(["src/a.py", "src/b.py", "pyproject.toml", ".agentrix/loop.toml"])
    assert "Tracked project files: 3" in text and ".agentrix/loop.toml" not in text
    assert "Key files missing: README.md" in text
