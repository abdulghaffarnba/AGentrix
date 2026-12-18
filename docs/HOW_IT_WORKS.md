# How it works

For whoever maintains or extends AGentrix. Read the README first.

## Task pipeline

```
task ─► planner ─► COMPLEXITY? ── large ──► BLOCKED, split tasks queued (no code written)
                      │ small / medium
                      ▼
         ┌──► implementer (plan + feedback)
         │        ▼
         │    guards: protected path ─────────► BLOCKED (branch deleted)
         │            diff too big ───────────► BLOCKED
         │        ▼
         │    checks (ruff, mypy, pytest)  ── fail ──┐
         │        ▼                                  │
         │    docs gate (AST, free)        ── fail ──┤
         │        ▼                                  │
         │    test-first gate (free)       ── fail ──┤
         │        ▼                                  │
         │    reviewers in parallel        ── CHANGES┤
         │        ▼ all APPROVE                      │
         │      DONE: commit + handoff               ▼
         └──────── retry with exact feedback ◄── same failure as last time? ── yes ──► STUCK
```

The order is deliberate: each stage is cheaper than the next, so most mistakes are caught before a paid review runs.

## Audit and bootstrap

```
facts (git ls-files) + scanners ─► 6 auditors in parallel ─► synthesizer ─► docs/AUDIT.md
                                                                               │
bootstrap only:  doc writer ─► README, ARCHITECTURE, AGENTS.md ─► non-markdown edits reverted
                 ─► commit on agx/bootstrap-* ─► PROGRESS.md created ─► suggested tasks queued
```

If synthesis fails, the raw findings are still written, so a paid audit is never lost.

## Modules (`src/agentrix/`)

| Module | Responsibility |
|---|---|
| `cli.py` | The `agentrix` command and its subcommands |
| `installer.py` | Project and global installs for Claude Code, Codex and Gemini CLI; uninstall |
| `files.py` | Managed markdown blocks, JSON settings merges with backup, change log |
| `detect.py` | Stack detection (checks, scanners) and role assignment across available agents |
| `banner.py` | Banner and signature |
| `loop_commands.py` | Loop commands: auto, run, audit, bootstrap, docs-check, status |
| `standalone.py` | On-demand steps outside the queue: do, plan, verify, review, security; `--with` agent overrides |
| `office/events.py` | Office event log (written only while the office is open), token estimate, server discovery |
| `office/control.py` | Mailbox for pause, resume, stop and retry commands, and notes for a role's next prompt |
| `office/supervise.py` | Runs an agent process under office control (process groups, SIGSTOP/SIGCONT, timeout excluding paused time) |
| `office/server.py` | Local office server: page, event stream (SSE), control endpoint; token and Host checks |
| `office/demo.py` | Scripted demo run for `agentrix office --demo` |
| `snapshot.py` | Throwaway detached worktree holding a branch, or the working tree with uncommitted changes, for standalone checks |
| `config.py` | Load and validate `.agentrix/loop.toml` into typed settings |
| `context.py` | Config, agent runner and prompts bundled together; run folders |
| `agents.py` | Run role commands (alone or in parallel); parse VERDICT, COMPLEXITY, sections |
| `prompts.py` | Load prompts (project `.agentrix/prompts/` first, then packaged) and fill placeholders |
| `pipeline.py` | One task: plan, implement, guards, checks, docs gate, reviews, finalise |
| `runner.py` | The queue: run tasks, update tasks.md and PROGRESS.md, alert |
| `audit.py` | Scanners, parallel auditors, synthesis, report |
| `bootstrap.py` | Detect missing docs, audit, write docs on a review branch |
| `docs_gate.py` | AST check: module and public docstrings, comment style |
| `tdd.py` | Test-first gate: swap changed code to base, run changed tests, expect failure |
| `issues.py` | Import labelled GitHub issues through `gh` as tasks with context files |
| `plugins.py` | Generate the Claude Code plugin and Gemini CLI extension from the assets |
| `checks.py` | Run check commands and scanners |
| `guards.py` | Protected and allowed path matching |
| `git_ops.py` | Worktrees, diffs, commits, PRs |
| `facts.py` | Cheap repo summary handed to agents to save exploration tokens |
| `state.py` | `.agentrix/tasks.md` and `docs/PROGRESS.md` |

## Standalone steps

`agentrix do` builds a `Task` from the command line and hands it to the same `TaskPipeline` the loop uses, without reading or writing `tasks.md`.

`review`, `security` and `verify` open a `change_snapshot`: a detached worktree at the branch under review, or at `HEAD` with your uncommitted and untracked files copied in. The diff is taken from the merge base with the base branch, so commits made on the base since the branch split are not reviewed. Reviewers run read-only in that worktree, and it is removed afterwards, so your checkout and index are never touched.

`--with <agent>` swaps the command of only the roles that step uses (`ROLE_PROFILE` maps each role to the agent's strong, cheap or write command), so `do --with codex --review-with claude` builds with Codex and reviews with Claude.

## The office

The office is opt-in. `AgentRunner.run` checks `EventLog.live` (a `server.json` whose process is alive) before each agent call. When the office is closed, the original `run_command` path runs and nothing is written. When it is open:

```
agentrix run / do / review ...                     agentrix office (127.0.0.1)
  AgentRunner ── agent_start/agent_end ──┐          GET /events (SSE, token) ──► browser: three.js office
  TaskPipeline ── task/plan/gate/verdict ─┼─► .agentrix/office/events.jsonl ──┘
  audit ── audit_start/audit_end ─────────┘
  run_supervised ◄── control/<agent>.json ◄── POST /control (token) ◄── panel buttons
  next prompt    ◄── notes/<role>.md      ◄──┘
```

- Agents under supervision run in their own process group, so pause (SIGSTOP), resume (SIGCONT) and stop reach the CLI and its children. Time spent paused does not count towards the timeout.
- Retry ends the process and starts the same prompt again with the note appended; notes queued for a role are added to its next prompt and then removed.
- The page replays the session's events on connect. Events older than two seconds are applied without animation, so a page opened mid-run shows the current state at once.
- The server binds to 127.0.0.1, refuses foreign `Host` headers, and requires the random token from the page link for `/events`, `/api/info` and `/control`.

## Task context

Each role's prompt gets `{task}`, `{context}` and `{task_rules}`:

- `{context}`: the spec linked with `(spec: path)` (from the task's branch, else the main checkout), and the issue text saved by `import-issues` for `(issue #N)`.
- `{task_rules}`: the contents of `prompts/debug.md` for `[bug]` tasks, otherwise empty.

## Plugins

`scripts/build_plugins.py` renders the same assets three ways:

| Target | Where | How prompts are found |
|---|---|---|
| `agentrix install` | `.claude/`, `.codex/`, `.gemini/`, `.agents/` | `.agentrix/prompts` or `~/.agentrix/prompts` |
| Claude Code plugin | `plugins/claude/` + `.claude-plugin/marketplace.json` | `${CLAUDE_PLUGIN_ROOT}/prompts`, substituted by Claude Code |
| Codex plugin (skills only) | `plugins/codex/` + `.agents/plugins/marketplace.json` | Skills carry a `references/` copy; no hooks, which Codex excludes from its public directory |
| Gemini CLI extension | repo root (Gemini installs from the root) | Skills carry a `references/` copy; agents have the prompts inlined |

## Design decisions

- **Worktree per task.** The agent never touches your checkout; a failed task costs one branch.
- **Rules enforced in code.** Protected paths are checked by a Claude hook and again by the loop after every attempt, whatever the agent was told.
- **Builder and reviewer from different model families.** They are less likely to share blind spots.
- **Prompts as markdown, not code.** Behaviour can be tuned without a release; the subagents and skills read the same files, so interactive and loop modes stay in step.
- **Standard library only.** No runtime dependencies, so nothing can conflict with your project's.
- **One rules file for every agent.** `AGENTS.md` is read natively by Codex, imported by `CLAUDE.md`, and added to Gemini's `context.fileName`.
- **Hooks shared between Claude Code and Gemini CLI.** Both send the tool call as JSON on stdin, block on exit code 2, and accept `hookSpecificOutput.additionalContext` at session start.
- **Managed blocks and merges.** Installs only touch content between AGentrix markers or `agx-*` files, so re-installing and uninstalling are safe.
- **Sequential tasks, parallel agents within a task.** Reviewers and auditors are read-only, so running them in parallel is safe. Running tasks in parallel would need merge-conflict handling, so it was left out on purpose.

## Extending

| To | Do |
|---|---|
| Add a reviewer | Add `reviewer_<name>` to `[roles]`, create `.agentrix/prompts/review_<name>.md`, list it in `[pipeline].reviewers` |
| Add an audit area | Create `.agentrix/prompts/audit/<name>.md`, add it to `[audit].dimensions` |
| Swap a model or tool | Edit its argv in `[roles]`; `{prompt}` is the only contract |
| Gate TypeScript docs | Add a TS docs check command to `[verify].checks` (the AST gate covers Python) |
| Pull tasks from GitHub issues | Write issue titles into `.agentrix/tasks.md` with `state.add_tasks` from a small script |
| Support another agent CLI | Add its command shapes in `detect._commands`, its file locations in `installer.py`, and an asset folder |

---
_AGentrix by AG._
