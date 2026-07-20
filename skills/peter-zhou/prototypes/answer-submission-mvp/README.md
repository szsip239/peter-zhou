# Answer Submission MVP Prototype

Throwaway prototype for issue #13. It compares two no-service submission paths for electronic HTML practice:

1. Download a submitted `AnswerSubmissionBundle` JSON file.
2. Ask the browser user to choose `data/answer-submissions/inbox/`, then write the JSON file there through the File System Access API.

For the chosen MVP A path, direct file opening is enough:

```text
Open `index.html` directly from the local checkout with a `file://` URL.
```

Only use a local server when validating the optional direct-inbox-write path:

```bash
python3 -m http.server 8781 --directory skills/peter-zhou/prototypes/answer-submission-mvp
```

Then open:

```text
http://127.0.0.1:8781/
```

Notes:

- Drafts are saved in `localStorage`.
- The page intentionally does not embed answer keys or solution notes.
- Inline explanation practice submits a `grading_ref` and `question_snapshot`; the real agent flow must resolve the grading basis from the archived explanation artifact.
- Direct inbox write requires Chromium's File System Access API and a user directory-picker gesture. It cannot silently write to `data/` from a static page.
