---
name: agx-project-audit
description: Full project audit plus handoff docs (AGentrix). Use when a session-start note reports missing docs, or when asked to audit the project, find loopholes or weak spots, or create README, ARCHITECTURE, AUDIT or PROGRESS docs.
---

# Project audit and handoff docs

Goal: anyone, human or agent, can understand this project and start work from the docs alone.
Prompt files live in `${CLAUDE_PLUGIN_ROOT}/prompts` (a project's `.agentrix/prompts/` overrides them).

## 1. Facts and scanners (cheap, do first)
- List tracked files (`git ls-files`) and read the key config files (pyproject.toml, package.json, Dockerfile, compose files, CI config).
- Run the scanners from `[audit].scanners` in `.agentrix/loop.toml` if it exists; otherwise the project's own linter, type checker, tests and dependency audit. Skip anything not installed.

## 2. Parallel audit
Run one auditor per dimension, all in parallel: security, reliability, performance, simplicity, docs_tests, production.
Use the `agx-auditor` subagent for each (give it the dimension and the scanner output). If your agent has no subagents, work through the dimensions one by one using `${CLAUDE_PLUGIN_ROOT}/prompts/audit/<dimension>.md`.

## 3. Synthesis
Write `docs/AUDIT.md` in the exact format of `${CLAUDE_PLUGIN_ROOT}/prompts/audit/synthesize.md`: deduplicated, honest priorities, simplest fixes, with "Keep simple" and "Suggested tasks" sections.

## 4. Handoff docs
Follow `${CLAUDE_PLUGIN_ROOT}/prompts/bootstrap_docs.md`: create or improve README.md and docs/ARCHITECTURE.md, and fill the placeholders in AGENTS.md. Only verified facts; only markdown files.

## 5. Progress and queue
- Create `docs/PROGRESS.md` with sections "Where we are" (the audit Summary), "Next" and "Log", plus one log entry for this audit.
- If `.agentrix/tasks.md` exists, append the audit's suggested tasks as `- [ ] ` lines, skipping duplicates.

## 6. Finish
Tell the user in a few lines: overall health, the top 3 fixes, and that the files are ready to review. Do not commit.

Headless alternative: `agentrix bootstrap` does all of this on a review branch.
