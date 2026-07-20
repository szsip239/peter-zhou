# User-Host Issue Reporting

Use this workflow when an installed Peter Zhou user host finds a reproducible product defect or requests a product change.

## When To Report

Report after a minimal local diagnosis confirms one of these conditions:

- a command crashes, installation check fails, or a documented workflow cannot complete;
- deterministic state, counters, files, crops, PDFs, or HTML are generated incorrectly;
- the same input repeatedly violates a documented product contract;
- the user explicitly requests a feature or documentation change.

Do not report routine mistake-bank review, a single uncertain vision judgment, student-answer correction, or content that the existing review workflow can fix. Explain the distinction and continue that workflow instead.

Before any external write, obtain 用户确认. An explicit instruction such as “提交 Issue” already counts as confirmation; do not ask twice.

## Privacy Contract

不得上传 original papers, crops, student answers, mistake-bank JSON, learning profiles, `.env` files, credentials, tokens, absolute home-directory paths, or unredacted logs. Use source IDs, mistake IDs, repo-relative paths, sanitized excerpts, and synthetic examples. Ask separately before attaching any student-derived artifact, even to a private repository.

## Submission Workflow

1. Run the smallest relevant local check and capture the installed commit with `git rev-parse --short HEAD`.
2. Verify the user host's local GitHub session with `gh auth status` and repository access with `gh repo view szsip239/peter-zhou --json viewerPermission`. Do not print tokens. A GitHub login in another app is not proof that `gh` works in the current Agent session.
3. Search open and closed reports before creating one:

   ```bash
   gh issue list --repo szsip239/peter-zhou --state all --search '<short symptom keywords>'
   ```

4. If a matching Issue exists, add only new sanitized evidence with `gh issue comment`; do not create a duplicate.
5. Otherwise create the report with labels `bug,needs-triage`. Use `enhancement,needs-triage` for an explicit product request:

   ```bash
   gh issue create --repo szsip239/peter-zhou \
     --title '[<os>][<area>] <short observable symptom>' \
     --label 'bug,needs-triage' \
     --body-file - <<'EOF'
   ## Environment
   - Peter Zhou commit: `<short-sha>`
   - Host/OS: `<device class> / <OS and version>`
   - Workflow: `<recognition|mistake-bank|explanation|correction|knowledge|overview|install>`

   ## Reproduction
   1. `<minimal step>`
   2. `<minimal step>`

   ## Expected
   `<observable expected behavior>`

   ## Actual
   `<observable actual behavior>`

   ## Sanitized Evidence
   `<redacted error, source ID, mistake ID, or repo-relative artifact path>`

   ## Local Checks
   `<commands run and concise results>`
   EOF
   ```

6. 提交后, return the Issue number and URL in chat, state whether it was newly created or appended to, and keep the user's current learning data unchanged. Do not promise that creating an Issue automatically wakes the development Agent.

If authentication or submission fails, report the exact sanitized failure and retain the proposed title/body in the chat for retry. Do not silently switch accounts or write credentials into the repository.
