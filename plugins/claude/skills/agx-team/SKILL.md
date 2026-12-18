---
name: agx-team
description: Split a task across Claude Code, Codex and Gemini and run the pieces in parallel (AGentrix team mode). Use when the user wants several agents or providers to work together, wants a task done faster in parallel, or asks who should plan, code or review.
---

# Team mode: the right agent for each piece, in parallel

AGentrix plans the task, allocates each work package to the provider best suited to it, runs packages that touch separate files at the same time, merges them, and then sends the result through the usual gates and reviewers from a different provider.

## With the agentrix command (preferred)

1. Check it is available: `agentrix doctor`. Team mode is optional and works best with at least two of `claude`, `codex`, `gemini` installed. `agentrix team` runs one task as a team even when team mode is off; `agentrix install --team` turns it on for the whole loop (`--no-team` turns it off).
2. Show the allocation first and wait for the user's OK:
   `agentrix team "<task>" --dry-run`
   Present the table: which provider plans, which builds each package, which reviews, and any adjustments the validator made.
3. Run it. It can take several minutes, so start it in the background if your shell supports that:
   `agentrix team "<task>"`
4. Report the outcome line, the branch, and the allocation table. On STUCK or BLOCKED, read the run logs folder named in `docs/PROGRESS.md` and explain what happened.
5. Do not merge the branch yourself; the user reviews it.

## Without the agentrix command

Coordinate by hand, using the same rules:
1. Plan with `${CLAUDE_PLUGIN_ROOT}/prompts/plan.md` plus `${CLAUDE_PLUGIN_ROOT}/prompts/team_allocation.md`, using only the CLIs that are installed.
2. Only run packages in parallel when their files do not overlap. Otherwise run them one after another.
3. Give each package to its provider's headless CLI with `${CLAUDE_PLUGIN_ROOT}/prompts/implement.md` and `${CLAUDE_PLUGIN_ROOT}/prompts/team_package.md`:
   `claude -p "<prompt>"`, `codex exec "<prompt>"`, `gemini -p "<prompt>"`.
4. Review the combined diff with a provider that did not write most of it, using `${CLAUDE_PLUGIN_ROOT}/prompts/review_correctness.md`.
