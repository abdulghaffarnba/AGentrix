@AGENTS.md

## Claude Code (AGentrix)
- Subagents: `agx-planner` (read-only), `agx-correctness-reviewer`, `agx-quality-reviewer`, `agx-security-reviewer`, `agx-auditor`, `agx-test-writer`.
- Run independent subagents in parallel: both reviewers together, all auditors together.
- Hooks block protected paths and format code on every edit; do not work around them.
