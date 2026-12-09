# Changelog

## 1.3.0 (2026-12-09)

Team mode is opt-in. Without `--team`, AGentrix behaves exactly as in 1.2.0.

- **Team mode:** `agentrix install --team` switches it on for the loop (`--no-team` switches it off); `agentrix team "<task>"` and `agentrix run --team` use it for one run. Work is allocated work across Claude Code, Codex and Gemini. The planner splits a task into work packages and gives each to the best-suited provider; packages that touch separate files run in parallel worktrees and are merged.
- **Allocation validator:** unavailable providers get a fallback, dependency cycles are broken, packages sharing files are serialised, small tasks collapse to one package, and reviewers come from a provider that did not write the code.
- **Provider profiles:** `[providers.*]` with strong, cheap and write commands, strengths and per-provider concurrency caps; `[team]` and `[team.prefer]` generated at install time, with team mode off.
- `--dry-run` shows the allocation table without writing code.
- Audits spread their six dimensions across providers in team mode.
- New `agx-team` skill and rule line for using team mode from inside a chat session, installed only with `--team`.

## 1.2.0 (2026-12-09)

- **Codex plugin:** repo marketplace at `.agents/plugins/marketplace.json` (`codex plugin marketplace add abdulghaffarnba/AGentrix`) with a skills-only plugin in `plugins/codex/`. Skills carry their prompts, so they work with nothing else installed.
- `scripts/build_plugins.py --zip` builds the package for the OpenAI plugin directory submission portal.
- New AG mark as the icon for the Claude, Codex and Gemini plugins, and the AGentrix logo at the top of the README.
- `agx-plan-and-implement` now reviews in two passes itself when reviewer subagents are not available.

## 1.1.0 (2026-12-09)

- **Spec step:** `agx-spec` skill turns an idea into a short spec with testable acceptance criteria; tasks can link one with `(spec: path)` and every role receives it.
- **Test-first gate:** new tests must fail on the old code and pass on the new code; code changes without tests are sent back (`[quick]` exempt). Configured under `[test_first]`.
- **Debugging:** `agx-debug` skill and `[bug]` tasks follow reproduce-first rules and always need a regression test.
- **Plugins:** Claude Code marketplace (`/plugin marketplace add abdulghaffarnba/AGentrix`) and Gemini CLI extension (`gemini extensions install …`), generated from the same assets and checked in CI.
- **GitHub issues:** `agentrix import-issues` queues labelled issues; their text becomes task context and loop PRs close them on merge.
- Fix: two tasks with the same title started in the same second no longer collide on branch name.

## 1.0.0 (2026-12-09)

First public release, by AG.

- `agentrix install` for one project or globally, for Claude Code, Codex and Gemini CLI.
- Plan-first task pipeline: planner, implementer, guards, your checks, docs gate, parallel reviewers.
- Unattended loop over `.agentrix/tasks.md` in isolated git worktrees, with stuck detection.
- Six-dimension project audit with a prioritised report and suggested tasks.
- Bootstrap: audit plus README, ARCHITECTURE, AUDIT and PROGRESS on a review branch.
- Guard, format and session-start hooks shared by Claude Code and Gemini CLI.
- Stack detection for Python (uv or pip), Node, Go and Rust checks and scanners.
