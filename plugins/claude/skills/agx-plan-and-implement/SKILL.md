---
name: agx-plan-and-implement
description: The AGentrix way to implement any non-trivial task (more than one file, or new behaviour). Plan, get approval, implement test-first, verify, review in parallel, hand off. For a new feature with no spec, start with agx-spec; for a bug, use agx-debug.
---

# Plan and implement

Prompt files live in `${CLAUDE_PLUGIN_ROOT}/prompts` (a project's `.agentrix/prompts/` overrides them).

## 1. Plan
Use the `agx-planner` subagent with the task and the spec path if there is one (or plan yourself following `${CLAUDE_PLUGIN_ROOT}/prompts/plan.md`).
Show the user the plan's Goal, Changes, Tests and COMPLEXITY.
- small: continue without waiting.
- medium: wait for the user's OK or corrections.
- large: do not implement. Propose the Split tasks, and offer to add them to `.agentrix/tasks.md`.

## 2. Implement
Follow the rules in `${CLAUDE_PLUGIN_ROOT}/prompts/implement.md` with the approved plan:
- Test first: write the plan's tests, run them and show them failing before changing source code.
  A test that passes on the old code proves nothing.
- Module purpose docstring or header; one-line docstring on every public function and class; `#` comments explain why; no divider lines.
- Update the docs the plan lists.

## 3. Verify (deterministic; all must pass)
- Every command under "Commands" in AGENTS.md.
- `agentrix docs-check` when AGentrix is installed.
Fix failures before moving on.

## 4. Review (parallel)
Run `agx-correctness-reviewer` and `agx-quality-reviewer` together (Codex: `agx-reviewer`), giving each the task and the plan.
If those subagents are not available, review the diff yourself in two separate passes: first against `${CLAUDE_PLUGIN_ROOT}/prompts/review_correctness.md`, then against `${CLAUDE_PLUGIN_ROOT}/prompts/review_quality.md`.
Fix every Blocking item, then repeat step 3. At most two review rounds; if still blocked, stop and explain.
Small tasks may use the correctness reviewer only.

## 5. Hand off
- Tell the user: what changed, decisions, follow-ups.
- Append the same to `docs/PROGRESS.md` under "Log" when it exists.
- Do not commit unless the user asks.
