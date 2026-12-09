## AGentrix defaults (all projects)

- Quality bar: `docs/ENGINEERING_STANDARDS.md` if the project has one, otherwise `~/.agentrix/ENGINEERING_STANDARDS.md`.
- Project instructions (AGENTS.md, CLAUDE.md, GEMINI.md) override these defaults.
- New feature without a spec: `agx-spec`. Bug or failing test: `agx-debug` (reproduce with a failing test first).
- Other non-trivial tasks (more than one file, or new behaviour): use the `agx-plan-and-implement` skill.
- Several agents on one task (Claude, Codex, Gemini in parallel): `agx-team`.
- Audits, "find loopholes", or a project without README/ARCHITECTURE docs: use the `agx-project-audit` skill.
- Plan before coding: the simplest complete design, tests first, no speculative features or layers.
- Every module has a purpose docstring or header comment; every public function a one-line purpose docstring; `#` comments explain why; no divider lines.
- Never edit `.env*`, `secrets/` or `infra/`; never push or run destructive commands without asking.
- Finish with a handoff: what changed, decisions, follow-ups. Append it to `docs/PROGRESS.md` when the project has one.
