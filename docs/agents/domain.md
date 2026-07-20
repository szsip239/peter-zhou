# Domain Docs

This repo uses a single-context shared memory layout under `docs/agents/`. This is the source of truth for Matt Pocock engineering skills and for the project handoff workflow.

## Before exploring, read these

Read the relevant shared memory files before planning, diagnosing, triaging, or changing code:

- `docs/agents/PROJECT_MEMORY.md` — durable project context, architecture map, domain vocabulary, key systems.
- `docs/agents/DECISIONS.md` — durable decisions and rationale. Treat this as the lightweight ADR log.
- `docs/agents/GOTCHAS.md` — known risks, traps, environment quirks, and migration hazards.
- `docs/agents/WORKFLOWS.md` — repeatable development, validation, deployment, and maintenance workflows.
- `docs/agents/TASK_HANDOFF.md` — current task state, completed work, next steps, and constraints.

If a file is missing or empty, proceed with the available files. Update missing context only when the work creates durable knowledge.

## Layout

This repo is treated as a single-context repo:

```text
docs/agents/
├── PROJECT_MEMORY.md
├── DECISIONS.md
├── GOTCHAS.md
├── WORKFLOWS.md
├── TASK_HANDOFF.md
├── issue-tracker.md
├── triage-labels.md
└── domain.md
```

Do not use root `CONTEXT.md` as the main entry point for this repo. If a Matt skill expects `CONTEXT.md`, interpret that as `docs/agents/PROJECT_MEMORY.md`.

Do not use `docs/adr/` as the default decision store. Use `docs/agents/DECISIONS.md` first. If a decision becomes large enough to need a formal ADR, create or link that ADR from `DECISIONS.md`.

## Project Archive Docs

Root `README.md` is the human project entry point. It should state the project name, purpose/problem, basic usage, and current status.

`docs/agents/PROJECT_MEMORY.md` is the agent project entry point. It should capture durable project context: architecture map, domain vocabulary, key systems, active constraints, and current operating assumptions.

If `kg standardize` reports missing, too-short, or misnamed archive docs, rerun `setup-matt-pocock-skills` to draft or refresh README and PROJECT_MEMORY. Do not create a separate project archive skill, and do not overwrite substantive human-authored content without confirmation.

When archive docs are being reviewed, use `setup-matt-pocock-skills/scripts/archive_docs_check.py` as a read-only baseline before drafting patches.

## Vocabulary

Use the vocabulary in `PROJECT_MEMORY.md` when naming issues, tests, refactor proposals, and architecture notes. If a concept is not represented there, either avoid inventing a synonym or update `PROJECT_MEMORY.md` with a concise definition.

## Decision conflicts

If a recommendation contradicts `DECISIONS.md`, surface the conflict explicitly before changing code.

