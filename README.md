<div align="center">

<img src="src/agentrix/assets/brand/logo.png" alt="AGentrix" width="560">

**Plan-first agentic coding and loop engineering for Claude Code, Codex and Gemini CLI.**

Crafted by **AG** · [@abdulghaffarnba](https://github.com/abdulghaffarnba)

</div>

---

AGentrix makes coding agents plan before they code, check their work before they claim it is done, and leave every project documented well enough for anyone to take over.

- **Spec, then plan.** New features start as a short spec with testable acceptance criteria. A planner then writes the simplest complete design, with the tests chosen first. Tasks that are too large are stopped before any code is written and split into smaller ones.
- **Test-first, enforced.** New tests must fail on the old code and pass on the new code, or the change is sent back. Bugs follow a reproduce-first debugging workflow.
- **Mistakes caught in order of cost.** Each change goes through your own checks, then a free documentation gate, then two reviewers in parallel from different model families.
- **Full project audit.** Six auditors (security, reliability, performance, simplicity, docs and tests, production readiness) feed one prioritised report with tasks ready to run.
- **Handoff docs written for you.** Open a project that has no docs and AGentrix audits it, then writes README, ARCHITECTURE, AUDIT and PROGRESS so any human or agent can pick it up.
- **Every step on demand.** `agentrix do` runs one task now, skipping the queue. `review`, `security`, `verify` and `plan` run a single step on any branch or on uncommitted changes, so Codex can build and Claude can review.
- **Team mode (optional).** Switch it on with `agentrix install --team` and the planner gives each piece of work to the provider best suited to it, for example Codex plans, Claude codes and Gemini reviews. Pieces that touch separate files run in parallel.
- **An unattended loop.** It works through a task queue in isolated git worktrees, retries with exact feedback, stops when it is going in circles, and never merges on its own. GitHub issues can feed the queue, and the loop's PRs close them on merge.

## Supported agents

| | Claude Code | Codex | Gemini CLI |
|---|:---:|:---:|:---:|
| Shared rules (`AGENTS.md`) | ✓ via `CLAUDE.md` | ✓ | ✓ via `context.fileName` |
| Subagents (planner, correctness, quality and security reviewers, auditor) | ✓ | ✓ | ✓ |
| Skills (spec, plan-and-implement, debug, review, project-audit, team) | ✓ | ✓ | ✓ |
| Team mode (opt-in): plan, code or review role per task | ✓ | ✓ | ✓ |
| Guard hook (blocks edits to secrets and infra) | ✓ | sandbox | ✓ |
| Auto-format hook | ✓ | | ✓ |
| Session-start audit prompt | ✓ | via `AGENTS.md` | ✓ |
| Loop roles (builder, reviewer, auditor) | ✓ | ✓ | ✓ |
| One-step plugin install | ✓ marketplace | ✓ marketplace (skills) | ✓ extension |

## Install

There are two ways in. The plugin is the quickest way to try it; the command line tool adds the unattended loop and the full audit.

| | Plugin or extension | `agentrix` command line tool |
|---|:---:|:---:|
| Skills: spec, plan-and-implement, debug, project-audit, team | ✓ | ✓ |
| Subagents and guard, format and session hooks | ✓ | ✓ |
| Unattended loop, team mode, `audit`, `bootstrap`, `import-issues`, `docs-check` | | ✓ |
| Needs Python | | ✓ (3.11+) |

### Plugin or extension

```bash
# Claude Code
/plugin marketplace add abdulghaffarnba/AGentrix
/plugin install agentrix@agentrix

# Codex: add the marketplace, then install AGentrix from the Plugins Directory
codex plugin marketplace add abdulghaffarnba/AGentrix

# Gemini CLI
gemini extensions install https://github.com/abdulghaffarnba/AGentrix
```

The Codex plugin contains the four skills. Codex runs plugin hooks only for manual desktop-app installs, so the guards come with the command line tool instead.

### Command line tool

Requires Python 3.11+, git, and at least one of `claude`, `codex` or `gemini` on your PATH.

```bash
# Install the agentrix command (pick one)
uv tool install git+https://github.com/abdulghaffarnba/AGentrix
pipx install git+https://github.com/abdulghaffarnba/AGentrix

# Or the one-liner, which installs the command and then runs `agentrix install`
curl -fsSL https://raw.githubusercontent.com/abdulghaffarnba/AGentrix/main/install.sh | bash -s -- --global
```

Then choose a scope:

```bash
agentrix install --global              # every project, in your user config (~/.claude, ~/.codex, ~/.gemini)
cd my-repo && agentrix install         # this project only, shared with your team through git
agentrix install --agents claude,gemini   # limit to some agents (default: the CLIs on your PATH)
agentrix doctor                        # check what is installed and where
```

You can use both scopes together. With a global install, every session gets the agents, skills and guards. With a project install, the repo also gets the loop, its config and the handoff docs.

## Quick start in a project

```bash
cd my-repo
agentrix install
git add -A && git commit -m "Add AGentrix"
agentrix                    # first run: full audit + handoff docs on a review branch
```

Review and merge the `agx/bootstrap-*` branch. Then work the way you prefer.

**With an agent at the keyboard:**

```text
> Let's add CSV export to the reports page          (new feature → agx-spec, then agx-plan-and-implement)
> The fetcher crashes on an empty feed              (bug → agx-debug)
> Add retry with backoff to the RSS fetcher         (clear task → agx-plan-and-implement)
```

New features start with a short spec and your approval. Every change is planned, written test-first, checked, and reviewed by two reviewers in parallel, then a handoff entry goes into `docs/PROGRESS.md`. Bugs are reproduced with a failing test before anything is fixed.

**With the loop running unattended:**

```bash
echo "- [ ] Add a 10s timeout to the fetcher in src/fetch.py, with a test" >> .agentrix/tasks.md
agentrix import-issues --label agentrix     # or queue GitHub issues labelled "agentrix"
agentrix run --max-tasks 1
agentrix status
```

Task lines can carry tags and links:

| In `.agentrix/tasks.md` | Effect |
|---|---|
| `- [ ] [quick] Fix the typo in /health` | Skips planning; tests not required |
| `- [ ] [bug] Fetcher crashes on empty feed` | Reproduce-first debugging rules; a failing test is required |
| `- [ ] Add CSV export (spec: docs/specs/csv-export.md)` | Planner, implementer and reviewers all get the spec |
| `- [ ] Crash on empty feed (issue #12)` | The issue text is task context; the PR closes the issue |

## Commands

| Command | What it does |
|---|---|
| `agentrix install [--global] [--agents …] [--update] [--team \| --no-team]` | Set up a project or your user config; `--team` turns team mode on |
| `agentrix uninstall [--global]` | Remove agents, skills, hooks and managed blocks |
| `agentrix doctor` | Agent CLIs, versions, install locations, config health |
| `agentrix` | Bootstrap if handoff docs are missing, otherwise work the queue |
| `agentrix run [--max-tasks N] [--team]` | Work the task queue; `--team` uses team mode for this run only |
| `agentrix team "<task>" [--dry-run]` | Run one task across Claude, Codex and Gemini in parallel |
| `agentrix do "<task>" [--with …] [--review-with …]` | Run one task through the full pipeline now, skipping the queue |
| `agentrix plan "<task>" [--with …] [--out FILE]` | Plan a task without building it |
| `agentrix review [branch] [--only …] [--with …] [--strong]` | Review a branch, or your uncommitted work, against the base branch |
| `agentrix security [branch] [--with …] [--full]` | Scanners plus the security reviewer on a change; `--full` audits the whole project |
| `agentrix verify [branch] [--require-tests]` | Checks, docs gate and test-first gate, no AI |
| `agentrix audit [--dimensions …] [--to-tasks]` | Full audit into `docs/AUDIT.md` |
| `agentrix bootstrap [--force]` | Audit and write handoff docs on a review branch |
| `agentrix docs-check [files…]` | Documentation gate on changed Python files |
| `agentrix import-issues [--label …]` | Queue labelled GitHub issues as tasks (needs `gh`) |
| `agentrix status` | Docs state, queue and recent results |

## How a task runs

```
task ─► planner ─► large? ── yes ─► stopped, split tasks queued (no code written)
                     │ no
                     ▼
        ┌──► implementer ─► guards ─► your checks ─► docs gate ─► test-first gate ─► reviewers in parallel ─► DONE
        │                     │            │              │                │                   │
        └────── retry with the exact failure ◄────────────┴────────────────┴───────────────────┘
                (the same failure twice ─► STUCK, work kept on its branch for you)
```

| Outcome | Meaning | Your move |
|---|---|---|
| DONE | Every gate passed; committed on `agx/<task>` | Review the branch and merge |
| STUCK | Same failure twice, or out of retries | Read `.agentrix/runs/<run>/`, add a rule to `AGENTS.md` or reword the task |
| BLOCKED | Too large (split queued), touched a protected path, or the diff was too big | Usually nothing; the split tasks run next |

The **test-first gate** puts the changed source files back to their old versions, runs only the new or changed tests, and expects them to fail. Tests that pass without the change prove nothing, so the attempt goes back with that feedback. Configure it under `[test_first]` in `.agentrix/loop.toml`.

Every result goes into `docs/PROGRESS.md`. Commits made by the loop carry a `Built-with: AGentrix by AG` trailer.

## One step at a time

You don't need the queue to use AGentrix. Each step also runs on its own:

```bash
agentrix do "[quick] Fix the typo in the footer"          # full pipeline for one task, right now
agentrix do "Add CSV export" --with codex --review-with claude
agentrix plan "Add CSV export"                            # plan only
agentrix verify                                           # free gates on your uncommitted work
agentrix review                                           # code review of your uncommitted work
agentrix review feature/csv --only correctness,security --with claude
agentrix security feature/csv                             # scanners + security reviewer
agentrix security --full                                  # security audit of the whole project
```

With no branch, `review`, `security` and `verify` look at your working tree against the base branch, uncommitted and untracked files included. They work on a throwaway copy, so your checkout is never changed. Each writes a report to `.agentrix/runs/<run>/report.md`. The exit code is 0 when approved and 1 when changes are requested, so they also work in CI or as a git hook.

A typical split when one provider is out of tokens: build with Codex (by hand or with `agentrix do … --with codex`), then run `agentrix review --with claude` once Claude is available. Inside a chat session, ask "review this branch" or "security check my changes" to use the `agx-review` skill.

## Team mode

Team mode is optional. A plain `agentrix install` gives you the single-agent pipeline, and nothing about team mode is added to your rules or skills. Turn it on when you want it:

```bash
agentrix install --team                                        # on for the loop and audits (--no-team turns it off)
agentrix team "Add CSV export to the reports page" --dry-run   # see who does what, no code written
agentrix team "Add CSV export to the reports page"             # run it
agentrix run --team                                            # one team run without switching it on
```

How a team task runs:
1. **Plan and allocate.** The best available planner (Codex by default) writes the plan and splits it into work packages, each with a provider, its files and its dependencies. One package is the default; it splits only when that saves time without risk.
2. **Validate.** Before any code runs, AGentrix checks the allocation in code: unknown providers are replaced, dependency cycles are broken, and packages that share a file are made to run one after another, so parallel agents never edit the same file.
3. **Build in parallel.** Each wave of packages runs in separate worktrees, then the packages are merged. A package that conflicts is rebuilt on top of the merged work.
4. **Same gates.** Your checks, the docs gate and the test-first gate run on the combined change, then reviewers from providers that did not write the code.

| Setting (`.agentrix/loop.toml`) | Default | Purpose |
|---|---|---|
| `[team.prefer]` | plan: Codex, code: Claude, review/docs/audit: Gemini | First choices; the planner can change them per task |
| `[providers.<name>].strengths` | per provider | What the planner considers when allocating |
| `[providers.<name>].max_parallel` | 2 | Agents per provider at once, to stay inside plan rate limits |
| `[limits].max_parallel` | 3 | Agents at once overall |
| `[team].max_packages` | 4 | Most packages per task; small tasks always use one |

`agentrix team "<task>"` works on request even while team mode is off. It works best with two or more of `claude`, `codex` and `gemini` installed. With team mode on, audits spread the six audit areas across providers too.

## Cost control

| Lever | Where |
|---|---|
| Strong models only for planning and audit synthesis | `[roles]` in `.agentrix/loop.toml` |
| `[quick]` tag skips planning for trivial tasks | `.agentrix/tasks.md` |
| One reviewer for small tasks | `[pipeline].reviewers_small` |
| Large tasks stopped before implementation | `[pipeline].block_large` |
| Stop early on a repeated failure | built in |
| Free checks before paid reviews | built in |
| Audit a single area | `agentrix audit --dimensions security` |
| Gates without any model | `agentrix verify` |
| Only the reviewer you need | `agentrix review --only security` |

## What goes where

| | Project install | Global install |
|---|---|---|
| Rules | `AGENTS.md`, `CLAUDE.md` (managed block) | `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md` (managed block) |
| Agents | `.claude/agents`, `.codex/agents`, `.gemini/agents` (`agx-*`) | same folders under `~` |
| Skills | `.claude/skills`, `.agents/skills` | `~/.claude/skills`, `~/.agents/skills` |
| Hooks | `.claude/settings.json`, `.gemini/settings.json` | same files under `~` |
| Prompts, hooks | `.agentrix/` | `~/.agentrix/` |
| Loop config, queue | `.agentrix/loop.toml`, `.agentrix/tasks.md` | |
| Standards, progress | `docs/ENGINEERING_STANDARDS.md`, `docs/PROGRESS.md` | `~/.agentrix/ENGINEERING_STANDARDS.md` |

Installing is safe to repeat. AGentrix-owned files (`agx-*`) are refreshed each time. Prompts and standards are created once and only refreshed with `--update`. Your own files, and anything outside the managed blocks, are never overwritten. Settings files are merged, with a one-time `.agentrix.bak` backup.

## Make it yours

- **`AGENTS.md` → Known pitfalls:** add a line whenever an agent repeats a mistake. Every agent reads it.
- **`docs/ENGINEERING_STANDARDS.md`:** the quality bar for every plan, change and review.
- **`.agentrix/prompts/`:** each role's instructions as plain markdown. Change behaviour without touching code.
- **`.agentrix/loop.toml`:** checks, guards, limits and which agent plays which role. It is generated for your stack and the CLIs you have.

## Good to know

- Agent CLI flags change. After upgrading one, run `agentrix doctor`, and if needed adjust `[roles]`.
- Your tests are the safety net. If coverage is thin, make test backfill the first queued tasks.
- The loop never merges, and never pushes unless `open_pr = true`.
- Hooks need `python3` on PATH. On Windows, use WSL.

How it works inside: [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)

## Development

```bash
python3 -m pytest -q                     # unit, installer, plugin and end-to-end tests with stub agents
python3 scripts/build_plugins.py         # regenerate the Claude, Codex and Gemini plugins after editing src/agentrix/assets
python3 scripts/build_plugins.py --zip   # also build dist/agentrix-codex-<version>.zip for the OpenAI plugin directory
```

The plugin files (`plugins/claude/`, `.claude-plugin/`, `plugins/codex/`, `.agents/plugins/`, and the Gemini extension's `gemini-extension.json`, `GEMINI.md`, `skills/`, `agents/` and `hooks/` at the root) are generated. Edit `src/agentrix/assets` instead; CI fails if they drift.

## License

MIT © AG ([@abdulghaffarnba](https://github.com/abdulghaffarnba))
