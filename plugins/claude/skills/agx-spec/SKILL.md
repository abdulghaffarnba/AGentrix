---
name: agx-spec
description: Turn a new feature idea into a short, testable spec before planning (AGentrix). Use when the user describes a new feature, a vague requirement, or says "spec", "design", "brainstorm" or "what should we build".
---

# Spec first

Use this before `agx-plan-and-implement` for new features. Skip it for bug fixes (use `agx-debug`) and for small, obvious changes.
Prompt files live in `${CLAUDE_PLUGIN_ROOT}/prompts` (a project's `.agentrix/prompts/` overrides them).

## 1. Understand
Read AGENTS.md, docs/ARCHITECTURE.md and the code the idea touches.
Ask the user at most 5 short questions, only about things that change the design. Wait for answers.

## 2. Options
Show 2 or 3 approaches in a small table (pros, cons), always including the simplest one that could work.
Recommend one and say why. Wait for the user to choose or adjust.

## 3. Write the spec
Write `docs/specs/<short-slug>.md` in the exact format of `${CLAUDE_PLUGIN_ROOT}/prompts/spec.md`, with `Status: draft`.
Every acceptance criterion must be checkable by a test or a command.

## 4. Approve
Show the acceptance criteria and ask for approval. On approval set `Status: approved`.

## 5. Hand over
- Small enough for one change: continue with `agx-plan-and-implement`, giving the planner the spec path.
- Bigger: split into 2 to 5 tasks and, if `.agentrix/tasks.md` exists, append each as
  `- [ ] <task> (spec: docs/specs/<slug>.md)` so the loop picks them up with the spec attached.
