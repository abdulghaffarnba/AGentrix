## AGentrix workflow

Quality bar: `docs/ENGINEERING_STANDARDS.md`. Read it before writing code.

### Start of session
- If `docs/ARCHITECTURE.md`, `docs/AUDIT.md` or `docs/PROGRESS.md` is missing, run the `agx-project-audit` skill before other work.
- Otherwise read `docs/PROGRESS.md` ("Where we are" and the last few log entries) to pick up where work stopped.

### Workflow
- Trivial change (one file, obvious): do it, run the checks, done.
- New feature without a spec: start with the `agx-spec` skill.
- Bug, failing test or crash: use the `agx-debug` skill (reproduce with a failing test first).
- Anything else: use the `agx-plan-and-implement` skill (plan, approve, implement test-first, verify, review, hand off).
- Review or security check of a branch or of changes already made (for example by another agent): use the `agx-review` skill.
- Never add scope the task did not ask for. List other problems you notice as follow-ups.

### Documentation
- Every module starts with a short purpose docstring or header comment.
- Every public function, class and method has a one-line docstring stating its purpose.
- `#` comments explain why, not what. No divider lines made of `=` or `-`.

### Boundaries
- Never read or edit `.env*`, `secrets/` or `infra/`.
- Never call real external services (LLM APIs, payment, email) in tests; mock them.
- Never add a dependency without stating why in your handoff.
- Never `git push`, delete data, or run migrations against shared environments without asking.

### Definition of done
1. Every command under "Commands" passes, plus `agentrix docs-check`.
2. Docs touched by the change are updated.
3. A short handoff (changed, decisions, follow-ups) is given and appended to `docs/PROGRESS.md`.
