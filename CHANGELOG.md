# Changelog

## 1.3.0 (2026-12-18)

The AGentrix office: an optional, live 3D view of your agents at work, with controls. It is off unless you open it.

- **`agentrix office`** serves a local page (127.0.0.1 only, token-protected) with a 3D office. The manager hands out work, the planner writes at the whiteboard, builders and auditors type at desks, reviewers meet in the meeting room and report their verdicts, and idle agents wait in the lounge. A whiteboard and a quality wall show the task, the gates and the reviews.
- **Click anyone** to see their CLI, model, task, time, estimated tokens and latest output. From there you can pause and resume (POSIX), stop, restart with a note, or leave a note for that role's next prompt.
- **`--office`** on `run`, `auto`, `do`, `plan`, `review`, `security`, `audit` and `bootstrap` opens the office in the background for that command; `agentrix office --stop` closes it.
- **`agentrix office --demo`** plays a scripted run (a task with a review round-trip, a security check and an audit) without calling any model.
- **No token cost:** the office is driven by `.agentrix/office/events.jsonl`, which is written only while the office is open. With it closed, agents run exactly as before.
- Faceless low-poly characters, bundled three.js (no CDN), and a capped pixel ratio, so it stays light.

## 1.2.1 (2026-12-17)

Each pipeline step can now be run on its own, on demand, without the task queue.

- **`agentrix do "<task>"`** runs one task through the full pipeline now. `tasks.md` is untouched, and the result is logged in `docs/PROGRESS.md` as `[instant]`. `--with codex --review-with claude` picks who builds and who reviews.
- **`agentrix review [branch]`** reviews a branch, or your working tree including uncommitted and untracked files, against where it split from the base branch. Reviewers: `--only correctness,quality,security`. `--with` picks the agent CLI; `--strong` uses its strongest model. Exit code 0 means approved, 1 means changes requested.
- **`agentrix security [branch]`** runs the scanners plus a new security reviewer on a change; `--full` runs a security-only project audit.
- **`agentrix verify [branch]`** runs your checks, the docs gate and the test-first gate with no model calls.
- **`agentrix plan "<task>"`** runs the planner only and saves the plan (`--out` to choose where).
- Review, security and verify work on a throwaway worktree, so your checkout is never changed. Reports go to `.agentrix/runs/<run>/report.md`.
- New `review_security.md` prompt and optional `reviewer_security` role, which also works in `[pipeline].reviewers`.
- New `agx-security-reviewer` subagent for Claude Code, Codex and Gemini CLI, and an `agx-review` skill for reviewing changes from inside a chat session.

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
