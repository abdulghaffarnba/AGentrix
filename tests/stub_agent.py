"""Stand-in for claude/codex in tests: behaves per role according to a JSON scenario file.

Usage: stub_agent.py <role> <prompt> <scenario.json>
"""

import json
import sys
from pathlib import Path

DOCUMENTED = (
    '"""Hello module."""\n\n\ndef hello() -> str:\n    """Return a greeting."""\n    return "hi"\n'
)
UNDOCUMENTED = "def hello() -> str:\n    return 'hi'\n"
TEST_HELLO = (
    '"""Tests for hello."""\n\nfrom app.hello import hello\n\n\n'
    'def test_hello():\n    """Greets."""\n    assert hello() == "hi"\n'
)
WEAK_TEST = '"""Weak test."""\n\n\ndef test_true():\n    """Always passes."""\n    assert True\n'


def bump(counter: Path) -> int:
    """Increment and return a per-role call counter."""
    n = int(counter.read_text()) + 1 if counter.exists() else 1
    counter.write_text(str(n))
    return n


def write(rel: str, text: str) -> None:
    """Write a file relative to the current worktree."""
    path = Path(rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def planner(mode: str) -> int:
    """Print a plan with the requested complexity."""
    if mode == "fail":
        print("planner crashed")
        return 1
    print("## Goal\nDo it.\n## Changes\n1. `app/hello.py` -> add hello")
    if mode == "large":
        print("## Split\n- [ ] Part one of the work\n- [ ] Part two of the work")
    print(f"COMPLEXITY: {mode}")
    return 0


def implementer(mode: str, prompt: str) -> int:
    """Change files according to the scenario mode."""
    first = "Attempt 1 of" in prompt
    if mode == "pass":
        write("app/hello.py", DOCUMENTED)
    elif mode == "undocumented_then_fixed":
        write("app/hello.py", UNDOCUMENTED if first else DOCUMENTED)
    elif mode == "protected":
        write(".env", "SECRET=1\n")
    elif mode == "loop_edit":
        write(".agentrix/tasks.md", "- [x] cheat\n")
    elif mode == "always_fail":
        write("out.txt", "broken\n")
    elif mode == "tdd_good":
        write("app/__init__.py", "")
        write("app/hello.py", DOCUMENTED)
        write("tests/test_hello.py", TEST_HELLO)
    elif mode == "tdd_weak_then_good":
        write("app/__init__.py", "")
        write("app/hello.py", DOCUMENTED)
        write("tests/test_hello.py", WEAK_TEST if first else TEST_HELLO)
    elif mode == "code_only":
        write("app/hello.py", DOCUMENTED)
    elif mode == "retry":
        write("out.txt", "broken\n" if first else "fixed\n")
    print("Done.\n## Handoff\n- Changed: app/hello.py\n- Decisions: none\n- Follow-ups: None")
    return 0


def reviewer(mode: str, counter: Path) -> int:
    """Approve, or request changes on the first call only."""
    n = bump(counter)
    if mode == "changes_once" and n == 1:
        print("## Blocking\n1. app/hello.py:1 add input validation\nVERDICT: CHANGES")
    else:
        print("## Blocking\nNone\nVERDICT: APPROVE")
    return 0


def synthesizer(mode: str) -> int:
    """Print a merged audit report, or fail."""
    if mode == "fail":
        return 1
    print(
        "Here is the report:\n# Project audit\nDate: today\n\n## Summary\nHealthy, one reliability risk.\n\n"
        "## Fix first\n1. [P1] app/fetch.py:10 add timeout\n\n"
        "## Suggested tasks\n- [ ] Add a 10s timeout to the fetcher in app/fetch.py, with a test\n"
        "- [ ] Document env vars in README.md\n"
    )
    return 0


def doc_writer(mode: str) -> int:
    """Write handoff docs; 'sneaky' also edits files it must not touch."""
    write("README.md", "# Demo\n\nWhat it is.\n")
    write("docs/ARCHITECTURE.md", "# Architecture\n\nComponents.\n")
    if mode == "sneaky":
        write("app/evil.py", "x = 1\n")
        write("README_SEED.txt", "changed\n")
    print("## Handoff\n- Files written: README.md, docs/ARCHITECTURE.md")
    return 0


def main() -> int:
    """Dispatch on role."""
    role, prompt, scenario_path = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    scenario = json.loads(scenario_path.read_text())
    mode = scenario.get(role, "")
    (scenario_path.parent / "calls.log").open("a").write(role + "\n")
    (scenario_path.parent / f"{role}_prompt.txt").write_text(prompt)
    if role == "planner":
        return planner(mode or "medium")
    if role == "implementer":
        (scenario_path.parent / "implementer_prompt.txt").write_text(prompt)
        return implementer(mode or "pass", prompt)
    if role.startswith("reviewer_"):
        return reviewer(mode or "approve", scenario_path.parent / f"{role}.count")
    if role == "auditor":
        print("- [P1] app/fetch.py:10 - no timeout on HTTP call. Fix: add timeout=10. Effort: S")
        return 0
    if role == "synthesizer":
        return synthesizer(mode or "ok")
    if role == "doc_writer":
        return doc_writer(mode or "ok")
    return 1


if __name__ == "__main__":
    sys.exit(main())
