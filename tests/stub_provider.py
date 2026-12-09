"""Stand-in for the claude, codex and gemini CLIs in team tests.

Usage: stub_provider.py <provider:mode> <prompt> <scenario.json>
Behaviour depends on the mode (strong = planner, write = implementer, cheap = reviewer/auditor).
"""

import json
import re
import sys
import time
from pathlib import Path

DOC = '"""{name} module."""\n\n\ndef {func}() -> str:\n    """Return {func}."""\n    return "{func}"\n'


def log(scenario_dir: Path, line: str) -> None:
    """Append one line to the shared call log."""
    with (scenario_dir / "provider_calls.log").open("a") as handle:
        handle.write(line + "\n")


def plan(scenario: dict) -> int:
    """Print a plan with the scenario's allocation."""
    print("## Goal\nBuild it.\n## Changes\n1. as allocated\n")
    print("## Allocation\n```json\n" + json.dumps(scenario.get("allocation", {})) + "\n```")
    print(f"COMPLEXITY: {scenario.get('complexity', 'medium')}")
    return 0


def implement(prompt: str, scenario: dict) -> int:
    """Write the package's files, or a single default file."""
    match = re.search(r"Files you own: (.+)", prompt)
    files = (
        [f.strip() for f in match.group(1).split(",")]
        if match
        else scenario.get("single_files", ["app/single.py"])
    )
    time.sleep(float(scenario.get("work_seconds", 0.4)))
    for rel in files:
        if "(not declared" in rel:
            continue
        path = Path(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"\W", "_", path.stem)
        path.write_text(DOC.format(name=stem, func=stem) if rel.endswith(".py") else f"# {stem}\n")
    print(f"Built {', '.join(files)}\n## Handoff\n- Changed: {', '.join(files)}")
    return 0


def main() -> int:
    """Dispatch on mode."""
    who, prompt, scenario_path = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    scenario = json.loads(scenario_path.read_text())
    provider, mode = who.split(":")
    start = time.time()
    if mode == "strong":
        code = plan(scenario)
    elif mode == "write":
        code = implement(prompt, scenario)
    elif "AUDITOR" in prompt:
        print("- [P2] app/x.py:1 - finding. Fix: fix it. Effort: S")
        code = 0
    else:
        print("## Blocking\nNone\nVERDICT: APPROVE")
        code = 0
    log(scenario_path.parent, f"{provider}:{mode}:{start:.3f}:{time.time():.3f}")
    return code


if __name__ == "__main__":
    sys.exit(main())
