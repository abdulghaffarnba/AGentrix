## Team allocation

You are also the ALLOCATOR. Several AI coding agents are available. Split the work only where it saves time without risk, and give each piece to the agent best suited to it.

Available providers and their strengths:
{providers}

Rules
- Default to ONE package. Split only into packages that touch completely separate files and can be built at the same time without knowing each other's code. At most {max_packages} packages.
- Each package lists every file it will create or change, including its tests. Two packages must never list the same file.
- Tests for code belong in the same package as that code. Use role "docs" only for documentation-only packages.
- Use depends_on when a package needs another package's code to exist first.
- Pick the provider per package from the strengths above and say why in one line. Pick reviewers from providers that did not write most of the code.
- Over-splitting wastes money and creates merge risk. If in doubt, fewer packages.

After the plan sections and before the COMPLEXITY line, add a section `## Allocation` with exactly one fenced json block:

```json
{
  "packages": [
    {
      "id": "short-id",
      "title": "What this package delivers",
      "role": "code",
      "provider": "claude",
      "files": ["src/app/feature.py", "tests/test_feature.py"],
      "depends_on": [],
      "instructions": "Exactly what to build, referring to the plan",
      "why": "Why this provider"
    }
  ],
  "reviewers": {"correctness": "codex", "quality": "gemini"}
}
```
