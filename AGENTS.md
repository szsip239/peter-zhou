# Project Instructions

## Communication

- 用户使用中文时，以中文回复。
- 过程更新保持简洁，重要决策和风险要说清楚。

## Project Scope

This repository is the mainline development space for **Peter Zhou**, a student-facing super-teacher skill for wrong-question recognition, explanation, mistake-bank storage, correction practice, knowledge-point learning, and progress overview.

- Keep external reference projects out of the mainline skill source. They live locally under `.reference-projects/` and are ignored by git.
- Build the product as a navigator skill plus focused subskills. Do not put every capability into one oversized `SKILL.md`.
- For paper and wrong-question recognition, use model-native vision reasoning. Do not rely on OCR as the primary recognition path.
- Treat the paper source as a first-use local runtime setting. Do not hard-code host names, credentials, home directories, drive letters, or machine-specific paths.

## Agent skills

### Issue tracker

Issues and PRDs for this repo live in GitHub Issues for `szsip239/peter-zhou`. See `docs/agents/issue-tracker.md`.

### Triage labels

This repo uses the default Matt triage label vocabulary. See `docs/agents/triage-labels.md`.

### Domain docs

This repo uses the `docs/agents/` shared memory layout. See `docs/agents/domain.md`.

### Project archive docs

`README.md` is the human project entry point; `docs/agents/PROJECT_MEMORY.md` is the agent project entry point. If `kg standardize` reports missing or weak archive docs, rerun this setup workflow and draft those files before marking the Source ready.

### Matt engineering loop

When this repo has Matt skills initialized:

- Use `to-issues` to split new plans, PRDs, or independent follow-up work into vertical slices.
- Use `tdd` to implement approved work through one behavior test and one minimal change at a time.
- Use `diagnose` for bugs, regressions, failed tests, duplicate work, stuck tasks, or unexplained behavior.
- After `diagnose`, create or update issues only when the finding is independent follow-up work; otherwise fix it in the current TDD loop with a regression test.
