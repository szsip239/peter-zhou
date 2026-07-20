# Answer Submission MVP Notes

Question: for electronic HTML answer submission, should Peter Zhou default to downloaded JSON or direct writing into `data/answer-submissions/inbox/`?

## MVP A: Download JSON

Status: verified in the in-app browser on `http://127.0.0.1:8781/`.

Observed result:

- Clicking `下载提交 JSON` created a `submission-*.json` file under `~/Downloads`.
- The downloaded bundle had `schema_version=answer_submission_bundle.v1`.
- The bundle included three item types in the same submission: inline explanation practice and original wrong-question redo.
- Inline explanation practice items carried `grading_ref` and `question_snapshot`; they did not include `expected_answer`, `solution_notes`, or `grading_basis`.

Implication: this path is browser-compatible and does not require local filesystem permissions. It does require the user or agent to import the downloaded JSON into the project inbox.

## MVP B: Direct Inbox Write

Status: implemented in the prototype page, but requires manual user validation.

Observed result:

- The page includes a `选择 inbox 目录` step and then a `写入 inbox` step.
- This path relies on Chromium's File System Access API, specifically `showDirectoryPicker`.
- A static page cannot silently write to `data/answer-submissions/inbox/`; the user must choose the target directory through a browser/system picker.
- Browser support is not universal. Safari and Firefox should be treated as unsupported for this direct-write path.

Implication: this can be offered as an optional fast path for Chromium users, but it should not be the only path.

## Current Recommendation

Decision: use MVP A as the default production path. Static HTML pages should export/download a submitted `AnswerSubmissionBundle` JSON, and the agent imports it into `data/answer-submissions/inbox/` for grading.

Direct inbox write remains an optional convenience path only. It requires Chromium support plus a user directory-picker gesture, so it should not be the default.
