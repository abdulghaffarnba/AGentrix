---
name: agx-debug
description: Systematic, reproduce-first debugging (AGentrix). Use for any bug, failing test, crash, wrong output or "it used to work" report, before proposing a fix.
---

# Debug: reproduce, find the cause, fix, guard

Prompt files live in `${CLAUDE_PLUGIN_ROOT}/prompts` (a project's `.agentrix/prompts/` overrides them).
The rules in `${CLAUDE_PLUGIN_ROOT}/prompts/debug.md` apply throughout.

## 1. Pin down the symptom
Collect the exact error, input, expected and actual result, and when it started (check `git log` for recent changes nearby).

## 2. Reproduce with a failing test
Write the smallest test that fails because of the bug. Run it and show it failing. Do not touch source code before this.
If you cannot reproduce it, say so, list what you tried, and ask for more information instead of guessing.

## 3. Find the root cause
List up to 3 hypotheses, most likely first. Test each with the cheapest check (read the code path, add a temporary log, a targeted assertion, or `git bisect` for regressions).
State the root cause in one sentence. Remove any temporary logging.

## 4. Fix
Make the smallest change that removes the cause. No unrelated refactoring in the same change.

## 5. Verify
- The reproducing test now passes and stays as a regression test.
- Every command under "Commands" in AGENTS.md passes, plus `agentrix docs-check` when installed.
- Look for the same bug pattern nearby; list matches as follow-ups.

## 6. Hand off
Tell the user: root cause, fix, the regression test, follow-ups. Append the same to `docs/PROGRESS.md` when it exists.
For the unattended loop, queue bugs as `- [ ] [bug] <description>` in `.agentrix/tasks.md`.
