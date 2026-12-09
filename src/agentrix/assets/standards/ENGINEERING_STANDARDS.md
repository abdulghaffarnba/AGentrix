# Engineering standards

The bar every change is planned, written and reviewed against. Short on purpose.
Part of AGentrix by AG. Edit freely: this copy belongs to your project.

## Evaluate every change on these aspects

| Aspect | Question to answer |
|---|---|
| Correctness | Does it do what the task asks, including edge cases and bad input? |
| Simplicity | Is this the least code and the fewest concepts that solve it? |
| Readability | Can a junior developer follow it without asking anyone? |
| Security | Input validated at boundaries, no secrets in code, least privilege, safe queries? |
| Reliability | Errors handled explicitly, timeouts on I/O, retries only where idempotent? |
| Performance | No obvious waste (N+1, unbounded loops, loading all rows). Optimise only what is measured. |
| Tests | New behaviour has tests that would fail without the change? |
| Operability | Useful logs at the right level, config from env/settings, no silent failures? |
| Documentation | Purpose of every module and public function is stated; docs match behaviour? |

Only the aspects that apply need a note in the plan. "Not applicable" is a valid answer.

## Simplicity rules (avoid over-engineering)

- Solve today's requirement. No speculative options, flags, plugins or layers.
- Add an abstraction only when a third real use appears (rule of three).
- Prefer the standard library and existing project utilities over new dependencies.
- Prefer one clear function over a class; a class over a hierarchy.
- Keep functions short and flat: early returns instead of deep nesting.
- Delete dead code instead of commenting it out.
- If a reviewer must ask "why is this here?", it either goes or gets a one-line comment.

## Documentation rules

- Every module starts with a 1 to 3 line docstring saying what it is for.
- Every public function, class and method has a one-line docstring stating its purpose.
  Add Args/Returns/Raises only when they are not obvious from names and types.
- Inline comments use `#`, explain why (not what), and never use `=` or `-` divider lines.
- README explains what the project is and how to run and test it. ARCHITECTURE explains
  how it is built. Update them in the same change that makes them wrong.
- Docs are short. Lists and tables over paragraphs. No marketing language.

## Python

- Type hints on all public functions. Pydantic models at API and external boundaries.
- No bare `except`; catch the narrowest error and log or re-raise with context.
- `logging`, never `print`, in application code. No secrets or personal data in logs.
- Settings via environment or a settings object, never hard-coded URLs, keys or regions.
- External calls (LLM APIs, HTTP, DB) behind a small service function so tests can mock them.

## TypeScript and frontend

- Strict TypeScript; no `any` without a one-line reason.
- Fetch data in one place per page or component tree; handle loading and error states explicitly.
- No secrets in client code; only explicitly public env values reach the browser.
- Exported functions and components get a one-line JSDoc stating their purpose.

## Tests

- Test behaviour, not implementation details. One concept per test.
- Cover the happy path, one invalid input, and one failure of each external dependency.
- Never call real external services in tests.

## Handoff

- Finish every task with a short handoff: what changed, decisions, known follow-ups.
- Record it in `docs/PROGRESS.md` so the next person or agent starts from facts.
