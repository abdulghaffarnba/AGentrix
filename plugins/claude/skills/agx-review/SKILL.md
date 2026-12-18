---
name: agx-review
description: On-demand code review and security check (AGentrix). Use when asked to review, check or security-check a branch, a pull request or uncommitted changes, including code written by another agent such as Codex or Gemini, without running the full task loop.
---

# Review a change on demand

Prompt files live in `${CLAUDE_PLUGIN_ROOT}/prompts` (a project's `.agentrix/prompts/` overrides them).
You review and report. Do not edit files unless the user asks for fixes afterwards.

## 1. Pin down the change
- A branch or PR: compare it with the base branch from where it split (`git diff <base>...<branch>`, `git log <base>..<branch>`).
- Otherwise: the working tree against the base branch, including uncommitted edits and untracked files (`git status --short`).
- Ask what the change is for only if neither the user, the commits nor the diff make it clear.
If there is no change, say so and stop.

## 2. Pick the reviewers
- Default: correctness and quality.
- "Security check", "is this safe", auth, payments, file uploads, user input, secrets or new dependencies: add security.
- The user names reviewers: run exactly those.

## 3. Run them in parallel
Claude Code and Gemini CLI: `agx-correctness-reviewer`, `agx-quality-reviewer`, `agx-security-reviewer`.
Codex: `agx-reviewer` (correctness and quality) and `agx-security-reviewer`.
Give each the task, the commit subjects as the plan, and the branch or base to diff against. For security, first run the scanners listed under `[audit].scanners` in `.agentrix/loop.toml` when it exists (skip tools that are not installed) and pass their output along.
Without subagents, apply `${CLAUDE_PLUGIN_ROOT}/prompts/review_correctness.md`, `${CLAUDE_PLUGIN_ROOT}/prompts/review_quality.md` and `${CLAUDE_PLUGIN_ROOT}/prompts/review_security.md` yourself, one at a time.

## 4. Report
One line per reviewer with its verdict, then the blocking issues merged and deduplicated, each with `path:line` and the fix, then optional notes. Finish with the overall result: APPROVED or CHANGES REQUESTED.
Offer to fix the blocking issues, or to hand them back to the agent that wrote the code.

## From a terminal or CI
`agentrix review [branch] [--only correctness,quality,security] [--with claude|codex|gemini]` and `agentrix security [branch] [--full]` do the same headlessly on a throwaway copy of the change and save the report under `.agentrix/runs/`. `agentrix verify` runs the free gates (checks, docs gate, test-first) with no model.
