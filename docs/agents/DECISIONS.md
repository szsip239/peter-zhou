# Decisions

## 2026-06-21 — Use GitHub Issues for Matt engineering work

The project now has a GitHub repository at `szsip239/peter-zhou`, so Matt skills should create and read issues through GitHub Issues using `gh`.

## 2026-06-21 — Use `docs/agents/` shared memory

This repo uses the local shared-memory layout for agent context: `PROJECT_MEMORY.md`, `DECISIONS.md`, `GOTCHAS.md`, `WORKFLOWS.md`, and `TASK_HANDOFF.md`.

## 2026-06-21 — Keep reference projects out of mainline source

The two reference projects are stored in `.reference-projects/` and ignored by git. Mainline development should copy only intentional ideas, schemas, scripts, or guidance into tracked files.

## 2026-06-21 — Recognition must be vision-model first

Paper and wrong-question recognition must use model-native visual reasoning as the primary path because student papers include handwriting and teacher markings. OCR can be a secondary helper only if a later design explicitly scopes it that way.

## 2026-06-21 — Use navigator plus subskills

Peter Zhou should be structured as a small navigator skill delegating to focused subskills. The top-level skill should not contain every capability in one long instruction file.

## 2026-06-21 — Normalize PDFs to page images for vision recognition

The first wrong-question recognition POC used a representative handwritten PDF, rendered it to PNG pages, and visually identified teacher-marked wrong questions without OCR. The default product path should render PDF pages to ordered PNG/JPEG images, then send those images to vision models. Direct PDF input can be explored through provider-specific file/document APIs, but it should not be the baseline until it proves it preserves handwriting, teacher red marks, and page layout with equal or better accuracy.

## 2026-06-21 — Use the running agent's native vision first

Wrong-question recognition should default to the image understanding capability of the agent currently running the Peter Zhou skill. `doubao-seed-2.0-pro` is the preferred external review/fallback model when the native agent vision result is uncertain, unavailable, or needs a second opinion. Do not make Doubao the default first-pass recognizer unless the running agent lacks usable vision input.

## 2026-06-21 — Recognition persists RawMistakeRecord entries

Recognition should persist a `RawMistakeRecord`, not just a visual candidate. For diagram-heavy geometry, physics, and similar questions, the record must include the wrong-question crop image and enough lightweight interpretation for later comparison: original question text where readable, student answer, correct answer, simple mistake analysis, solution outline, knowledge-point tags, confidence, and review flags. Detailed explanations are generated later as `ExplanationArtifact` records and compared against the raw record rather than overwriting it.

For questions that require preceding source material, store that material in `context_text`. Any reading comprehension question, including Chinese and English, should not persist only the subquestion; it should store the passage or enough passage excerpt in `context_text` and keep the subquestion/options in `original_question`. If the item asks the student to answer with "本文", "文章", "全文", "选文", or a passage, a short summary is not enough. The same field also covers cloze/short-passage fill-in context and shared stems in other subjects.

Each raw record should also include paper metadata: paper id, paper name, paper date, and subject. Do not store derived paper-level counts or per-paper wrong indexes on the record.

`paper_name` should be recognized by the vision model during wrong-question recognition and written into the paper metadata. `paper_date` should be extracted only from the source file name; do not infer it from the visual paper content or filesystem metadata. Store `paper_date` as an ISO `YYYY-MM-DD` string, using the first parseable date in the file name, such as `2026620` -> `2026-06-20`. If the file name does not contain a parseable date, leave `paper_date` empty.

`subject` should be judged by the vision model during wrong-question recognition and normalized to a subject slug. The default subject slugs are `math`, `physics`, `chemistry`, `english`, and `chinese`. Use `unknown` only as a low-confidence fallback, not as part of the default subject set.

Use lightweight structured `knowledge_tags`, not raw strings and not a full knowledge graph. Each tag should include the display tag, subject, and recognition confidence:

```json
{
  "tag": "一元一次方程",
  "subject": "math",
  "confidence": 0.86
}
```

Aggregate mastery and weak-point reports by `knowledge_tags[].tag` first. Later knowledge-learning workflows may merge or curate high-frequency tags, but the initial storage model should stay simple.

This recognition-storage decision does not forbid a curated graph for deep learning. `knowledge_tags[]` remain the default recognition and overview contract; reviewed `knowledge_refs[]` may additionally link a mistake to packaged `KnowledgeGraph` nodes for explanation/deep-learning selection. Those refs are applied by scripts from a versioned topic overlay, never improvised as durable ids by the recognition model.

Keep recognition confidence simple: store one overall `confidence` on `RawMistakeRecord`. Do not add field-level confidence fields unless a later implementation proves they are needed.

Persist only the wrong-question crop image as visual evidence. Do not persist full-page image refs or bounding boxes in the mistake-bank record. If one wrong question spans pages or discontinuous regions, generate one stitched crop image and store that stitched crop as the record's screenshot.

Store crop images in one flat local directory, such as `data/mistake-crops/`; do not create `paper_id` subdirectories. The file name should include the sanitized `paper_id` and `wrong_question_id`, for example `2026620-152551__math-0001.png`. The record stores this as a relative `crop_image_ref`.

The intermediate `RecognitionResult` must include crop coordinates before ingestion. Each `crop_regions[]` item uses normalized 0-1000 `bbox` coordinates plus `image_ref` (`document` for the stitched whole-paper image or `page` for a page image). The intake script converts these intermediate coordinates into the durable crop screenshot, then keeps only `crop_image_ref` on `RawMistakeRecord`.

## 2026-06-21 — Detailed explanations are generated on demand

Recognition and ingestion should write only lightweight analysis into `RawMistakeRecord`: correct answer, simple mistake analysis, solution outline, and knowledge tags. Do not generate full detailed explanations for every mistake during batch recognition.

Generate detailed teaching content only when the user requests explanation, then cache it as an `ExplanationArtifact`. Each artifact should record the `wrong_question_id`, `crop_image_ref`, generation time, and generated explanation content. This lets later explanations be compared against the raw record without overwriting recognition output.

Store explanation artifacts separately from the mistake bank, as one JSON file per subject under `data/explanations/`, such as `data/explanations/math.json`. Each artifact has a subject-scoped `explanation_id` formatted as `explanation-<subject>-NNNN`, such as `explanation-math-0001`, and references the source `wrong_question_id`.

Detailed explanation artifacts are archives, not disposable runs. When a wrong question already has an `ExplanationArtifact`, the default flow should reuse it and its generated materials. Create a new explanation archive entry only when the user explicitly asks to regenerate.

Store recommended videos inside `ExplanationArtifact.video_recommendations`, not on `RawMistakeRecord`. Each recommendation should include `title`, `url`, `source`, `reason`, and `retrieved_at`. Video links are part of a generated explanation artifact because they can expire or change; they are not core mistake-bank facts. Video search is no longer a default teaching workflow: only search or verify videos when the user explicitly asks for videos or a later workflow deliberately enables that option.

Do not add a `raw_record_version` field to `RawMistakeRecord`. If recognition fields are corrected later, the record is updated in place; stale explanation cache handling can be explicit user regeneration rather than automatic version invalidation.

Detailed explanations should follow the reference projects' teaching sequence but stay aligned with Peter Zhou's storage model: understand before practice, use visual explanation where useful, compare wrong thinking with right thinking, generate local understanding illustrations by default, and then suggest follow-up practice. When generating a detailed explanation, pass both the `RawMistakeRecord` and the `crop_image_ref` back to the agent so the agent can re-interpret the original visual question and compare that interpretation with the lightweight recognition-time analysis.

An `ExplanationArtifact` should use a stable teaching structure rather than a free-form essay. Baseline sections are `question_restatement`, `student_mistake`, `root_cause`, `visual_explanation`, `step_by_step_solution`, `wrong_vs_right_comparison`, `method_card`, `common_traps`, `video_recommendations`, and `follow_up_practice_plan`. It should also include `core_concept_analysis` before the root-cause stage, so every explanation first names the core knowledge point and the examiner's intent, then extends that point to the exact item. It should include `student_reasoning_reconstruction` for the root-cause stage: likely wrong steps, misapplied rule, why the wrong path looked reasonable to the student, and the missing check.

Video recommendations are optional, not a default focus. Do not invent plausible-looking video links. If the user explicitly asks for videos and no reliable public video can be found, store an empty `video_recommendations` array and explain that no reliable recommendation was added.

Use TeachAny as inspiration for rich HTML explanations. TeachAny already has a paged courseware skeleton and content section templates (`course-skeleton-v2.html`, `content-section-templates-v2.html`) with useful patterns such as problem anchors, pretest/posttest, scaffolded examples, ConcepTest, interactive sections, and summary/transfer pages. Peter Zhou should not inherit the full TeachAny publishing workflow, mandatory knowledge-tree registration, TTS requirement, or full courseware baseline for every mistake explanation. Instead, generate a local template-driven `ExplanationPage` by default for detailed explanations. For geometry, physics, and other visual/process-heavy concepts, prefer staged or dynamic teaching such as SVG/Canvas animation, step reveal, toggles, sliders, or before/after comparisons when they materially improve understanding. The HTML template design should go through the design workflow before implementation.

For `ExplanationPage`, scripts should own file generation and durable metadata just as they own JSON persistence. The agent supplies structured explanation content, teaching-illustration plans, and an interaction plan; scripts render HTML from local templates, write files under a data directory, and link the generated page from the corresponding `ExplanationArtifact`.

`ExplanationPage` should be compact, wide-screen friendly, and navigable, not a long dump of every artifact field. Scripts project `explanation_student_view.v1` before rendering. Four anchors lead through `看原题`, `找错因`, `搭正解`, and `练一下`: clean source text precedes a click-to-open crop; concept and reconstructed wrong path share one desktop row; one Xiaohei comic follows; the canonical answer and either a real dynamic asset or 2-4 concise steps form the solution; trap logic and concrete transfer practice finish the page. Subject visuals render only when generated. Internal field labels, duplicate first-principle prose, missing-asset placeholders, and asset indexes are not student content. On mobile, every block collapses into one ordered stack.

Explanation text should be concise enough for a student page. Prefer compact diagnostic statements, checklists, and step cards. Render `formula_latex[]` as LaTeX in the explanation page with MathJax enhancement and a local formatted fallback; common inline math notation should also be formatted readably where supported.

Peter Zhou should support original Xiaohei teaching illustrations as a default explanation presentation layer through the `xiaohei-illustration/` child skill: black solid small absurd creature, white dot eyes, thin legs, blank serious expression, never a glasses-wearing human or Xiaojing variant. For one detailed mistake explanation, default to one generated `root_cause_portrait` comic in the analysis/root-cause block; it represents the student's wrong path and combines source-question analysis with inferred root cause. This default comic should be a 16:9 multi-panel storyboard with several Xiaohei actions, arrows/paths, and short Chinese labels generated inside the image itself, not a single mascot scene plus a separate side caption and not blank labels plus local overlay. Do not scatter Xiaohei images across every stage. For one KnowledgePage, Xiaohei can still appear as concept anchor, solution path, or trap guardrail when useful. These illustrations must never replace exact geometry, physics, chemistry, or source-document diagrams needed to solve the task; exact figures remain under safe true crop, reviewed SVG redraw, and formula-rendering workflows.

Default learning flow is explanation before practice. Correction-practice generation should normally follow detailed or lightweight explanation, but if the user explicitly asks to directly generate a practice paper or direct exercises, the skill may skip detailed explanation and proceed to generation.

## 2026-06-21 — Store a lightweight learning profile

Peter Zhou should maintain a single local `LearningProfile` for personalization, stored as script-owned JSON rather than model-edited prose. This profile is initialized through a short first-use interview. It should not introduce student ids or multi-user semantics.

The first-use interview should collect only useful personalization fields, such as learner display name or alias, grade/stage, current term if known, preferred explanation style, preferred difficulty, and optionally weak subjects or goals. These fields help tune explanations, video recommendations, and generated practice difficulty.

The profile is not required for recognition ingestion. If a profile is missing, recognition and mistake-bank workflows should still run. Explanation, video recommendation, practice generation, and knowledge-point learning should use the profile when available and ask only for missing fields that materially affect the current task.

## 2026-06-30 — Keep first install as pure skill, not npm

Peter Zhou's current runtime is an agent-driven skill plus deterministic Python scripts and static HTML artifacts. First install should therefore remain a pure skill installation. `install.py` may explicitly install declared Python dependencies, link the Skill into a selected Agent host, initialize a private `peter_zhou_runtime_config.v1`, and run read-only Doctor plus deterministic Smoke. It does not start a service. `LearningProfile` remains a separate just-in-time interview when personalization first needs it.

Do not introduce npm packaging by default. Npm would add versioning, executable distribution, dependency installation, and possible service-management complexity without helping the current skill path. Reconsider npm only if a future requirement needs a long-running local service, a cross-shell executable for non-agent users, or a browser app that must call back into local services.

## 2026-07-19 — One public codebase, private runtime configuration

Public and personal installations use the same code and Skill instructions. Machine differences belong only in the private runtime config: the authoritative data directory plus either a normal local source directory or an explicitly selected Windows SSH source/cache. The Skill always calls `runtime_config.py show|refresh`; it does not branch on host names, drive letters, usernames, or a host-management skill.

The repository-level MIT License applies only to Peter Zhou original software. Vendored source contracts and normalized knowledge-graph data retain their upstream MIT, ODbL 1.0, CC BY-SA 4.0, or CC BY-NC-SA 4.0 terms as recorded in `THIRD_PARTY_NOTICES.md` and the packaged manifests/licenses.

## 2026-07-01 — Adapt TeachAny courseware assets locally, not wholesale

Deep knowledge modules should use TeachAny's proven teaching contracts and page mechanics, but not TeachAny's remote runtime. Peter Zhou adapts the Phase 1 contract, KCP/content-richness mindset, paged courseware shape, section hints, tutor-card pattern, ConcepTest, adaptive branches, Level 1/2/3 practice, and validator categories into local scripts and templates.

Do not copy TeachAny's browser-side AI tutor model adapter, built-in API keys, mandatory TTS/audio player, feedback password, Gallery publishing, remote knowledge graph, or publish/finalize workflow into Peter Zhou. The default page remains a local static HTML artifact driven by agent-generated context and deterministic Python rendering.

## 2026-06-21 — Wrong-question ids are subject-scoped, not student-scoped

Peter Zhou is currently a single-student/single-user local skill. A wrong-question id should be globally incremented within a subject, such as `math-0001`, `math-0002`, or `physics-0001`. Do not include a student id in the record id.

Assign `wrong_question_id` when the `RawMistakeRecord` is created during recognition, not after user confirmation. Recognition-created records default to `is_wrong=true`. If a user later changes `is_wrong=false`, keep the record and do not reuse or renumber the `wrong_question_id`.

If recognition can only assign `subject=unknown`, create a temporary `unknown-0001` style `wrong_question_id`. When the subject is later confirmed as a default subject, mint a formal subject-scoped id such as `math-0001`, update the record, and update `crop_image_ref` to match the formal id. This is the only planned `wrong_question_id` replacement path; confirmed/default-subject ids remain stable and are not reused.

## 2026-06-21 — Source documents are deduplicated by file name

The system must not import the same original paper document twice. For this local workflow, the source file name is the duplicate-detection key; do not compute or require a content hash. Each `SourceDocument` should have a file name and processing status before recognition writes `RawMistakeRecord` entries. If the same file name is encountered again after successful processing, skip ingestion or surface it as an already-processed document instead of creating duplicate wrong-question records.

If a source file name already has `status=processed` or `status=confirmed`, treat it as already handled and skip automatic reprocessing. Only `status=failed` is eligible for retry.

Store `SourceDocument` entries in a separate local index at `data/source-documents.json`, not inside subject mistake-bank files. This index should include `file_name`, `paper_id`, `status`, `paper_name`, `paper_date`, `subject`, `processed_at`, `confirmed_at`, and failure/error fields when relevant. Use this index for file-name deduplication and status transitions instead of scanning all subject mistake-bank JSON files.

Recognition failures should also write or update the `SourceDocument` index entry. Set `status=failed`, record `error_message`, `failed_at`, and optionally `retry_count`, so repeat runs can report the previous failure and retry intentionally instead of silently reprocessing.

Retrying a failed source document should update the existing `SourceDocument` entry for the same `file_name`, not create a new one. Set `status=processing` during retry, increment `retry_count`, and then transition to `processed` on success or back to `failed` with updated error details on failure.

Processing status semantics: `new` is discovered but not started, `processing` is currently being recognized, `processed` means machine recognition finished and raw records were produced, `confirmed` means the recognized mistakes were shown to the user and accepted or corrected, and `failed` means processing did not complete. Do not use `archived` to mean file movement.

Generate `paper_id` from the source file name stem. Normalize it to lowercase kebab-case, then strip a generic leading `img-` prefix if present. For example, `IMG_2026620_152551.pdf` becomes `2026620-152551`, not `img-2026620-152551`.

After recognition completes, the normal skill flow should generate a `MistakeReviewReport` and ask the user to review it. The source document remains `processed` after machine recognition; it becomes `confirmed` only after the user reviews and accepts or corrects the report. If the user does not review, the `processed` records remain usable for statistics, explanation, and practice workflows.

Do not persist `MistakeReviewReport` as a separate long-lived table or JSON file. Generate it on demand from `SourceDocument` plus related `RawMistakeRecord` entries. User review changes should be written back to the subject mistake-bank JSON and the source document status.

## 2026-06-21 — File ingestion uses a scripted queue plus agent vision

The local ingestion workflow scans only the top level of the first-use configured source directory. Do not recursively scan subdirectories. The first supported input extensions are `.pdf`, `.png`, `.jpg`, and `.jpeg`; do not include `.webp`, Office files, archives, or other formats in the baseline workflow.

The deterministic file pipeline should be Python/script driven. Scripts are responsible for scanning supported files, creating or updating `SourceDocument` entries, sorting pending work by `paper_date` then `file_name`, transitioning status through `new`, `processing`, `processed`, or `failed`, rendering PDFs to page PNGs, preserving rendered intermediate pages, writing model results back to JSON, saving wrong-question crops, assigning ids, and producing batch summaries.

PDF files must be converted to ordered PNG page images before they are handed to vision recognition. Standalone image files are each treated as their own `SourceDocument`; do not implicitly combine multiple image files into one paper. When a source document is handed to the agent, pass an explicit source manifest that makes the relationship clear: one PDF source maps to its rendered page images, while one standalone image source maps to that single image. The agent can then decide how to interpret page order, teacher marks, question boundaries, and grading flow.

The agent/skill layer is responsible for model-native visual understanding and teaching judgment: detecting whether a paper has teacher marking, focusing on teacher-marked wrong questions when present, grading unmarked papers before extracting mistakes, identifying subject and paper name, reading original question and student answer, producing correct answer and lightweight analysis, assigning knowledge tags, deciding whether the native result is usable, and generating the post-recognition `MistakeReviewReport`.

The batch processor may process all pending supported files in one run. It should process one `SourceDocument` at a time rather than parallelizing vision calls, so status transitions and JSON writes remain simple and auditable. A failure on one file should not stop the remaining files; the final summary should report processed, skipped, failed, and review-ready documents.

If the running agent's native vision handling fails for a source document, call the Volcengine Ark fallback using `doubao-seed-2.0-pro`. Do not store API keys or provider secrets in repository documents or committed scripts. Provider credentials should come from runtime configuration outside tracked docs.

## 2026-06-21 — Scripts own durable JSON writes

Long-lived JSON data files must be maintained by deterministic scripts, not edited directly by an LLM. This applies to `data/source-documents.json`, subject mistake-bank files, explanation caches, generated practice records, correction attempts, counters, ids, and status transitions.

The agent or fallback model should produce a structured `RecognitionResult` for a source manifest. The script validates that result, assigns or confirms ids, writes subject JSON files, updates source document status, persists crop images, and records failures. This prevents malformed output, duplicate ids, accidental field drift, and partial writes caused by model-generated JSON edits.

Keep the raw recognition result as an intermediate artifact under `data/recognition-runs/<paper_id>/recognition-result.json` for debugging and model-quality review. Business queries should read the canonical scripted JSON files, not the intermediate run artifact.

Fallback routing is technical and explicit. Use the Volcengine Ark `doubao-seed-2.0-pro` fallback when native agent vision cannot read the images, returns invalid structured output, misses the document-level task, or otherwise fails to complete recognition. If the native result is structurally valid but low confidence, prefer `needs_review` and user review rather than automatic fallback, unless the agent explicitly requests review.

When native and fallback results both exist, do not write two competing mistake sets. The script should normalize the selected result into one canonical `RecognitionResult` and then write the canonical JSON files. Native agent output remains the primary source unless it failed; fallback output substitutes for failed native output or is attached as review/comparison material when explicitly requested.

## 2026-06-21 — Do not aggregate mistakes across papers

Peter Zhou does not need a `canonical_mistake_id`. Same-paper duplicates are prevented by `SourceDocument` file-name/status, and different papers should produce independent `RawMistakeRecord` entries even if they contain the same or similar questions. There is no separate "same paper at a different time" occurrence model. Overview and mastery reports should aggregate by subject, paper metadata, correction state, and knowledge-point tags rather than by merged canonical mistake records.

## 2026-06-21 — User confirmation controls final wrongness

After recognition, the user may correct recognition-related fields before the source document reaches `confirmed`: `is_wrong`, subject, question number, student answer, correct answer, knowledge-point tags, simple mistake analysis, and screenshot crop accuracy. System consistency fields are not user-editable in the confirmation step: `wrong_question_id`, `paper_id`, source file name, and processing status. If subject confirmation replaces an `unknown-*` id, that replacement is performed by the system rather than by direct user editing.

`is_wrong` is the final flag that controls whether an item is treated as a real wrong question. Recognition mistakes can be retained as raw records with `is_wrong=false`, but they should not drive final wrong-question statistics, correction papers, or similar-practice generation.

Do not store per-paper wrong-question counts or per-paper wrong indexes on records. A paper's final wrong-question count is derived by querying records with the same `paper_id` and `is_wrong=true`.

Records changed to `is_wrong=false` remain in the subject JSON as excluded raw records. They should carry exclusion metadata such as `excluded_reason` and `excluded_at` when available. All final mistake-bank, explanation, correction, practice, and overview queries should default to `is_wrong=true`.

## 2026-06-21 — Correction state uses counters, not a boolean

Do not model correction state as a single `corrected` boolean. Each `RawMistakeRecord` should carry a lightweight `correction` object that can answer both whether the original question has been corrected and how much similar practice has happened:

```json
{
  "original_attempt_count": 0,
  "original_correct_count": 0,
  "similar_practice_count": 0,
  "similar_correct_count": 0,
  "last_attempt_at": null
}
```

Derived views can treat a mistake as corrected when `original_correct_count > 0`, but the stored source of truth is the attempt/correct counters.

Each wrong question also has a derived mastery score. Count each original-question correction success as `1.0` point and each correct linked similar-practice answer as `1.0` point. The mastery score is:

```text
mastery_score = original_correct_count * 1.0 + similar_correct_count * 1.0
```

A wrong question is currently mastered when `mastery_score >= 1.0` and its latest stored original redo is not wrong. `needs_repeat_correction` is derived from the latest `original_attempts[]` entry and is never manually stored. A latest failed original redo preserves cumulative score but reopens the question until a later original redo is correct.

Correction-practice generation should default to excluding currently mastered wrong questions from candidate selection. A historical score of `>= 1.0` does not exclude a question when `needs_repeat_correction=true`; that question is prioritized and the next generated paper must include its original redo plus at least one linked transfer question.

For correction-practice candidates, place `needs_repeat_correction=true` first, then sort ordinary candidates by `mastery_score` ascending. Score `0` and other low-score mistakes should otherwise be practiced first.

Knowledge-point mastery in overview is derived from wrong-question mastery. Group `is_wrong=true` records by `knowledge_tags[].tag`, average the grouped wrong questions' `mastery_score`, then cap the result at `1.0`:

```text
tag_mastery = min(1.0, average(mastery_score))
```

For each knowledge tag, show at least the wrong-question count and mastered wrong-question count alongside `tag_mastery`.

Learning progress in overview is the overall wrong-question mastery ratio:

```text
learning_progress = mastered_wrong_count / total_wrong_count
```

`total_wrong_count` counts only records with `is_wrong=true`; `mastered_wrong_count` counts those with `mastery_score >= 1.0`.

Original-question redo attempts should be stored inside the source `RawMistakeRecord` as an `original_attempts` array, not in a separate table. When an original redo attempt is appended, update `correction.original_attempt_count`, `correction.original_correct_count` when correct, and `correction.last_attempt_at`. `PracticeQuestionRecord` is only for durable generated non-original practice questions that need stable matching, such as correction-paper practice items.

Use the same lightweight `AnswerAttempt` shape for `RawMistakeRecord.original_attempts` and `PracticeQuestionRecord.answer_attempts`:

```json
{
  "attempt_id": "attempt-0001",
  "answered_at": "2026-06-21T10:00:00+08:00",
  "student_answer": "",
  "is_correct": false,
  "grading_notes": ""
}
```

`attempt_id` only needs to be unique within its parent record. Store `answered_at` as an ISO timestamp with timezone.

## 2026-06-21 — Generated practice questions are separate records

Do not store generated non-original correction-paper practice questions only as fields inside `RawMistakeRecord`. Use a separate `PracticeQuestionRecord` for each durable generated practice question that must be matched across correction-paper PDF/HTML/returned-scan flows.

Each `PracticeQuestionRecord` has a subject-scoped `practice_question_id` formatted as `practice-<subject>-NNNN`, such as `practice-math-0001`. This keeps generated practice ids distinct from original wrong-question ids such as `math-0001`, and gives overview queries a stable deduplication key.

A `PracticeQuestionRecord` must be able to link to multiple original wrong questions because one practice question can cover the same mistake type seen in several `RawMistakeRecord` entries, and one generated question can intentionally cover multiple knowledge points that map back to multiple original mistakes. Store this as `linked_wrong_question_ids`, an array of source `RawMistakeRecord.wrong_question_id` values.

The practice record should carry the generated question, expected answer, solution or grading notes, subject, knowledge tags, linked original wrong-question ids, and answer attempts. This does not introduce `canonical_mistake_id` or merge original mistakes across papers; it is a many-to-many practice relationship layered on top of independent raw mistakes.

Inline 举一反三 questions inside an `ExplanationPage` are different: they are not a long-lived practice-question asset and do not need a `practice_question_id`. They may be regenerated when the user asks. When the student submits answers from an explanation page, the `AnswerSubmissionBundle` stores only answered question snapshots, `grading_ref`, and linked wrong-question ids. Explicit archive keys are preserved; historical items without one receive deterministic positional keys such as `transfer-0001` or `check-0001` in both renderer and grader. Script-confirmable answers bypass Agent review, unresolved answers still use it, scripts update linked similar-practice counters directly, and the processed submission remains the attempt archive. The renderer must never invent a filler practice without an archived grading answer.

A `PracticeQuestionRecord` is always single-subject. It must not link to original wrong questions from multiple subjects; every id in `linked_wrong_question_ids` must point to a `RawMistakeRecord` with the same `subject` as the practice question.

When a `PracticeQuestionRecord` answer attempt is recorded, update every linked `RawMistakeRecord.correction`: increment `similar_practice_count` for each linked original wrong question, increment `similar_correct_count` for each linked original wrong question when the practice answer is correct, and update `last_attempt_at`. Overview queries that count total generated practice questions must deduplicate by `practice_question_id`; per-mistake practice exposure uses each wrong question's correction counters.

## 2026-06-21 — Correction papers are printable PDFs

Correction-practice generation should produce a printable `CorrectionPaper`, not only inline chat content. The baseline output is a clean PDF that the user can print, give to the student, and later scan or photograph back into Peter Zhou for grading.

The PDF layout should adapt useful ideas from `.reference-projects/k12-smart-teacher`: clear header, subject/date metadata, grouped sections, adequate writing space, readable typography, page numbers, and visual distinction between original-question redo, basic consolidation, ability improvement, and challenge/transfer questions. It should look like a normal printable practice paper, not like a form table: use numbered questions and answer lines under each item rather than boxed answer tables. Because the primary use is home printing, avoid designs that depend on heavy color ink; color accents are acceptable but the PDF must remain readable in grayscale.

Unlike `PracticeQuestionRecord`, a `CorrectionPaper` may contain multiple subjects. Keep the paper id subjectless, such as `correction-paper-0001`, and store each item with its own subject and linked wrong-question or practice-question ids. Generated practice questions remain single-subject records; a mixed-subject correction paper is a container that references multiple subject-specific records rather than a cross-subject practice record.

Print the `correction_paper_id` as plain text in the PDF header, but do not require or generate a QR code. Returned scans/photos should be matched by the printed id when readable, and by page layout plus question metadata when the id is unclear.

The student-facing PDF must not include answers, explanations, grading keys, or raw wrong-question screenshots. Wrong-question crop images may contain the student's original answer, teacher marks, or corrected clues, so they are reserved for review and explanation workflows. Expected answers, solution notes, grading rules, and crop refs are stored in metadata and linked records. If an answer version is needed later, generate it as a separate explicit artifact rather than mixing answers into the student paper.

Original-question redo items in a correction paper should be rendered from a clean student-facing `original_question` reconstruction plus optional `student_facing_assets[]`. For diagram, geometry, physics setup, chemistry graph, table, chart, coordinate plane, circuit, map, or labeled-illustration questions, recognition should transcribe enough visual data into printable assets, such as labels, dimensions, coordinates, table rows, relationships, or a short figure description. Do not reuse the raw wrong-question crop in the student paper.

Answer areas in the student-facing PDF should be sized by question type. Choice and short-answer items get compact answer lines; calculation, proof, explanation, and visual-data items get additional working lines. This keeps printable papers dense enough without under-allocating space for diagram or process-heavy problems.

A correction paper may mix original-question redo and generated similar-practice questions. Use printed sections such as original redo, basic consolidation, ability improvement, and challenge/transfer; each item should retain enough metadata for the returned answer sheet to be matched back to the correct source record.

Store correction paper artifacts separately from the mistake bank. Put printable PDFs under `data/correction-papers/files/`, store durable correction-paper metadata in `data/correction-papers/index.json`, and store returned-paper recognition/debug artifacts under `data/correction-paper-runs/<correction_paper_id>/`.

PDF generation is script-owned. The agent selects wrong questions, generates structured original-redo and similar-practice content, and provides solution/grading metadata. Scripts render the printable PDF, write correction-paper metadata, and update generated-practice JSON. Do not let the model hand-edit durable JSON or manually assemble final PDF state.

The normal correction loop is offline-first: generate PDF, user prints it, student answers on paper, then user returns a scan/photo/PDF. The returned answer sheet should be processed by model-native vision, not OCR as the primary path, and matched back to the generated `CorrectionPaper` and its question ids before attempts are recorded.

When a returned correction paper is graded, original-question redo answers update `RawMistakeRecord.original_attempts` and correction counters. Generated similar-practice answers update the relevant `PracticeQuestionRecord.answer_attempts` and all linked source wrong-question similar-practice counters.

Returned correction papers can be placed in the same source folder as original school papers. During source-folder processing, if the agent determines a file is a Peter Zhou correction paper rather than a new school paper, route it to the correction-practice grading intake and `AnswerSubmissionBundle` normalization path instead of normal wrong-question recognition.

## 2026-06-24 — Geometry printable assets prefer safe true crops, then controlled SVG redraw

For geometry-style visual questions, the canonical student-facing asset path is:

1. Use a safe true-image crop when the original printed figure is clean enough and does not contain student answers, teacher marks, or solution clues.
2. If no safe crop is available, use a reviewed `diagram_spec`/SVG redraw that preserves explicit point, line, angle, label, and dimension relationships.

Do not use generated-image replication as a canonical correction-paper asset. A test on a multi-triangle angle figure showed that generated-image replication can preserve the rough look while changing line connectivity, proportions, and angle-label relationships. In geometry, those changes can alter the problem, so generated images are not acceptable as an automatic printable source.

## 2026-06-21 — Knowledge learning creates reusable HTML pages

Knowledge-point system learning should focus on reusable HTML learning pages, not on a separate learning-session tracking model. Do not create `KnowledgeLearningSession` records or extra study-progress tables for this workflow.

The main design source is TeachAny's knowledge-point courseware approach: use its existing knowledge-point templates and page structure patterns, especially problem anchors, concept decomposition, scaffolded examples, ConcepTest-style checks, and summary/transfer sections. For Peter Zhou, the most important adaptation is first-principles decomposition: explain what the knowledge point is built from, what prerequisite ideas it depends on, why the common method works, and how to recognize the pattern in future questions.

Generate a knowledge HTML page when the user requests systematic learning for a knowledge point or when overview identifies a high-frequency weak tag and the user asks to learn it. If a page already exists for the same normalized subject and knowledge tag, reuse the archived page by default instead of regenerating it.

Store knowledge learning pages as archive artifacts, separate from explanations and mistake-bank JSON. A simple baseline is `data/knowledge-pages/<subject>/<normalized_tag>/index.html` plus small metadata such as source tag, subject, generated time, and linked wrong-question ids. The page may use related wrong questions as examples, but the learning workflow does not need to record completion, pretest/posttest scores, or a learning plan.

Maintain `data/knowledge-pages/index.json` as the durable index for KnowledgePages. Overview reports may recommend a page when weak tags recur or remain unmastered, but recommended pages are not generated automatically. If an index entry already exists for `subject + normalized_tag`, reuse its `html_ref` unless the user explicitly refreshes/regenerates it.

## 2026-06-21 — Overview is computed on demand

Overview should be a script-computed report, not a stored aggregate table. The first output format is a command-style text or Markdown report; an HTML dashboard can be added later if needed.

Overview data should be derived on demand from the canonical JSON stores: subject mistake-bank files, generated practice records, source documents, and correction-paper metadata. Do not persist separate aggregate counters for totals, learning progress, subject breakdowns, weak tags, or recent activity.

The baseline overview should include total wrong-question count, wrong-question count by subject, mastered and unmastered wrong-question counts, overall learning progress, weak knowledge-point Top N, prioritized correction candidates, recent processed source papers, and recent correction-paper status.

## 2026-06-21 — Core records are validated by local scripts

Peter Zhou now has schema-like Python validators rather than JSON Schema files. The public validator entry point is `skills/peter-zhou/scripts/validate_record.py`, with record kinds for `SourceDocument`, `RecognitionResult`, `RawMistakeRecord`, `PracticeQuestionRecord`, `CorrectionPaper`, `ExplanationArtifact`, `AnswerAttempt`, and `LearningProfile`.

Id allocation is script-owned through `scripts/allocate_id.py`. Durable list-style JSON updates are script-owned through `scripts/json_store.py`, which validates records before writes and uses atomic replacement for safe updates.

Source document status transitions are explicitly constrained. `confirmed` is terminal; the normal machine/user flow is `new -> processing -> processed -> confirmed`, with `failed -> processing` for retries.

Executable fixture examples live under `skills/peter-zhou/references/fixtures/` and are covered by `tests/test_schema_fixtures.py`.

## 2026-06-21 — Source queue emits explicit manifests before vision recognition

`skills/peter-zhou/scripts/source_queue.py` owns deterministic source preparation. It scans only the configured directory's top level, accepts `.pdf`, `.png`, `.jpg`, and `.jpeg`, writes `SourceDocument` entries by file name, skips `processed` and `confirmed` files, and includes `failed` files only when `--retry-failed` is explicitly passed.

PDFs are rendered through `pdftoppm` into `data/rendered-pages/<paper_id>/page-001.png` style files. Standalone images are represented as one-page manifests pointing back to the original image path. Manifests are written under `data/source-manifests/` and also returned in the JSON summary so an agent can hand them to native vision.

The source queue can be tested against a temporary local directory. Runtime paths come from the private Peter Zhou configuration and must never be assumed by the Skill.

## 2026-06-21 — Recognition intake is script-owned and review reports are derived

`skills/peter-zhou/scripts/intake_recognition.py` owns the path from a selected `RecognitionResult` to canonical mistake-bank storage. It validates the recognition result, allocates wrong-question ids, writes `RawMistakeRecord` entries under `data/mistake-bank/<subject>.json`, saves crop artifacts in the flat `data/mistake-crops/` directory, and updates the matching `SourceDocument`.

Successful intake marks the source document `processed` and returns the derived `MistakeReviewReport` as the next skill step for user review. Failed intake marks it `failed` with `error_message` and `failed_at` when the source file can be identified. The user-facing report is derived from `SourceDocument` plus related `RawMistakeRecord` entries; it is not a durable table. The report naturally sorts question labels and flags low-confidence, missing-answer, or ambiguity cases with `needs_review`/`review_reasons`.

Review updates are applied through `intake_recognition.py apply-review`. They may change allowed recognition fields such as `is_wrong`, answers, question labels, analysis text, page number, confidence, and knowledge tags. Confirmation marks the source document `confirmed`. Subject changes remain a later explicit migration path because they require id replacement and subject-file movement.

Screenshot bbox repairs are applied through `intake_recognition.py repair-crops`. The command recrops existing `crop_image_ref` artifacts from normalized `crop_regions` and may synchronize the canonical `RecognitionResult`, but it does not require hand-editing durable mistake-bank JSON.

## 2026-06-21 — Native vision remains primary; Doubao is an env-only fallback

`skills/peter-zhou/scripts/recognize_manifest.py` separates recognition into prompt generation and result selection. The running agent's native vision path consumes the explicit source manifest through a generated prompt that preserves source file, page image, page number, and rendered image relationships.

The selected canonical `RecognitionResult` is written once under `data/recognition-runs/<paper_id>/recognition-result.json`. If native output validates, it is selected even when fallback material is available. Fallback is selected only when native output is missing or structurally invalid.

Ark Doubao fallback is available through `recognize_manifest.py doubao-fallback`, but credentials are runtime-only. The script reads `ARK_API_KEY`, optional `ARK_BASE_URL`, and optional `ARK_MODEL`; no provider keys or concrete secret values belong in tracked files.

## 2026-06-21 — Explanation artifacts require stable teaching sections

`skills/peter-zhou/scripts/explain_mistake.py` owns the deterministic part of the explanation workflow. It builds an explanation prompt from the stored `RawMistakeRecord` plus the local crop image path so the running agent can re-read diagram-heavy or handwritten questions visually.

`ExplanationArtifact.sections` is now required to contain `question_restatement`, `student_mistake`, `root_cause`, `visual_explanation`, `step_by_step_solution`, `wrong_vs_right_comparison`, `method_card`, `common_traps`, and `follow_up_practice_plan`. This keeps explanations structured and comparable rather than free-form essays.

`ExplanationArtifact.teaching_sequence`, `interactive_checks`, `transfer_practice_questions`, and `dynamic_visual_plan` carry the TeachAny-style teaching layer. `teaching_sequence` is source material for dynamic demos or fallback only; when a generated dynamic visual exists, the page should not repeat it as a long standalone explanation. `interactive_checks` diagnose understanding. `transfer_practice_questions` are 2-3 real new 举一反三 tasks, not meta-questions about the original mistake. `dynamic_visual_plan` is a plan only: it may describe staged SVG/Canvas/process teaching, but actual animation or diagram asset generation remains a high-cost optional task requiring confirmation.

Video recommendations remain inside `ExplanationArtifact.video_recommendations`. Empty arrays are valid and expected by default. Any non-empty recommendation must be verified by the agent at generation time; the script and prompt explicitly reject invented plausible-looking links.

`ExplanationArtifact.teaching_illustrations` is required for detailed explanations. The default artifact must include `root_cause_portrait` linked to `root_cause`, using `style="xiaohei"`. The record stores a multi-panel comic shot list and optional `image_ref`; the normal detailed-page flow reads `xiaohei-illustration/SKILL.md`, builds the dedicated prompt with `explain_mistake.py build-xiaohei-prompt`, generates the Xiaohei bitmap by default with text and drawing in one image, and attaches it through `explain_mistake.py attach-xiaohei-image` before final rendering. Re-attaching a new Xiaohei image should replace the previous teaching-illustration generated asset so stale simple-comic versions do not stay in the artifact index.

`ExplanationArtifact.generated_assets` indexes generated materials attached to the explanation, including local HTML pages, generated teaching-illustration images, dynamic visuals, and subject diagrams. Scripts append these asset records as materials are generated so later runs can reuse them rather than silently producing duplicates.

`ExplanationArtifact.optional_generation_tasks` is the natural reminder layer for high-cost follow-ups. The default detailed explanation is already complete; optional tasks must name concrete material generation only, such as extra dynamic visual demos, subject diagram generation/redraw, KnowledgePage generation, or verified video search. Default Xiaohei generation is not optional. Every optional generation task requires user confirmation before execution.

## 2026-07-30 — Explanation generation uses a compact Agent draft

The normal mistake-explanation workflow attaches the actual crop to one native-vision
Agent task and projects only teaching-relevant `RawMistakeRecord` evidence into the
prompt. New Agent output is `explanation_draft.v2`, which owns interpretation and
teaching judgment but not durable archive bookkeeping.

`cache-artifact` deterministically maps that draft into the existing
`ExplanationArtifact`: it derives the historical nine-section shape, creates the
default Xiaohei `root_cause_portrait`, and initializes generated assets, optional
high-cost tasks, videos, and HTML state. This keeps existing renderers and archives
compatible while removing duplicated model output and preventing the Agent from
authoring script-owned persistence fields. Historical full-shape candidates remain
accepted only for compatibility.

Rich explanation pages are local HTML only and are the default presentation for detailed explanations. `explain_mistake.py render-page` uses `skills/peter-zhou/templates/explanation-page.html`, validates that placeholders are removed and the declared interaction is present, writes under `data/explanation-pages/<subject>/<explanation_id>/index.html`, and updates `html_ref`. It does not use TeachAny publishing, TTS, knowledge-tree registration, AI tutor, or gallery workflows.

The detailed explanation page layout uses four navigation stages: `看原题`, `找错因`, `搭正解`, and `练一下`. Clean canonical source text and the student's answer precede a click-to-open crop. Analysis uses an examiner-perspective concept card and reconstructed wrong-path card, followed by one full-width Xiaohei comic. Solution shows the canonical answer once, then either a real dynamic asset or 2-4 concise steps; an absent subject visual is omitted. Guard/practice shows reusable trap checks and 2-3 archived transfer tasks without repeating the first principle. On mobile these blocks collapse into a single ordered stack.

## 2026-06-21 — Correction-practice data loop is script-owned; returned-paper matching remains HITL

`skills/peter-zhou/scripts/correction_practice.py` owns correction-practice generation and attempt persistence. It selects currently non-mastered wrong questions, prioritizes latest failed original redos, enforces at least one linked transfer question for each such redo before persistence, stores durable generated practice as single-subject `PracticeQuestionRecord` entries, writes `CorrectionPaper` metadata separately from the mistake bank, and creates a printable student-facing PDF artifact without answers or grading keys. The normal workflow obtains the bounded practice candidate from the running Agent and lets scripts validate and archive it.

## 2026-07-17 — Correction papers require fingerprinted printability review

A clean asset path is not sufficient evidence that a question is safe to print. Before rendering a correction paper, the normal workflow asks the Agent to compare every selected question's raw evidence with the complete student-visible stem, options, context, answer basis, and printable assets. The decision is returned as `correction_printability_review.v1` and persisted only through scripts.

`RawMistakeRecord.print_review` records `approved` or `rejected`, concrete issue types, notes, review time, reviewer class, and a SHA-256 fingerprint computed by the script over the complete student-visible payload and referenced asset bytes. Current rejected questions are excluded from correction-paper selection. Missing reviews, changed stems/context/formulas/assets, changed asset bytes, and missing referenced files all prevent rendering until the Agent reviews the current payload. The compatibility generation CLI enforces the same gate so the normal workflow cannot be bypassed accidentally.

Original redo attempts update `RawMistakeRecord.original_attempts` plus original attempt/correct counters. Generated-practice attempts update the target `PracticeQuestionRecord.answer_attempts` and every linked source wrong question's similar-practice counters.

Returned answer sheets are still a human-in-the-loop area. The script can build a returned-paper prompt from saved `CorrectionPaper` metadata, but robust matching/grading against real scans/photos/PDFs should not be considered complete until the user provides examples for validation.

## 2026-06-30 — Static HTML answer submission defaults to downloaded JSON

Electronic explanation/practice HTML should use a no-service submission path by default. The page saves drafts in browser `localStorage`, and final submit downloads an `AnswerSubmissionBundle` JSON file. The agent then imports that JSON into `data/answer-submissions/inbox/` and runs grading/persistence scripts.

Do not make direct browser writes into `data/answer-submissions/inbox/` the default. Static pages cannot silently write local project files; the File System Access API requires Chromium support and a user directory-picker gesture. Keep direct inbox write as an optional convenience path only after target-browser validation.

## 2026-06-21 — Knowledge pages are reusable archives; overview is computed on demand

`skills/peter-zhou/scripts/knowledge_overview.py knowledge-page` generates local KnowledgePages under `data/knowledge-pages/<subject>/<normalized_tag>/index.html` and reuses existing pages by default. It writes lightweight metadata beside the page but does not create learning-session, completion, or study-plan state.

KnowledgePages use a local Peter Zhou template and KCP-style structure: first-principles decomposition, prerequisites, common errors, scaffolded examples, ConcepTest-style checks, transfer questions, and related wrong-question ids when available.

## 2026-07-01 — Deep knowledge learning uses KnowledgeModuleContext, not tag pages

Deep learning for a system knowledge topic is separate from the existing lightweight `KnowledgePage` flow. A `KnowledgePage` may still teach one normalized weak tag, but a larger topic such as `指数方程中的幂等于 1 与分类讨论` must first build a `KnowledgeModuleContext` under `data/knowledge-modules/<subject>/<normalized_topic>/context.json`.

`KnowledgeModuleContext` adapts TeachAny's KCP and Phase 1 ideas into Peter Zhou's local skill model. It must be knowledge-system-first, not wrong-question-analysis-first: build `knowledge_context_pack` and `phase1_contract` before rendering, use wrong questions as supporting evidence, require non-wrong-question canonical examples and variant taxonomy, and read `LearningProfile` into the Phase 1 learner context when available. The validator rejects shallow wrappers that only rename a tag, repeated first-principle atoms, and contexts without a non-wrong-question canonical example.

Deep module HTML should reuse the current Peter Zhou pixel/Minecraft style and layout logic, rather than creating a separate visual system. The adapted Xiaohei child skill remains the default illustration layer for module `concept_anchor`, `solution_path`, and `trap_guardrail`. The normal flow builds prompts with `knowledge_learning.py build-xiaohei-prompt`, generates the real bitmaps when available, attaches them with `knowledge_learning.py attach-xiaohei-image`, and re-renders the module. If actual image generation is unavailable, persist shot lists and prompts without blocking the learning artifact.

`knowledge_learning.py render-page` is the baseline renderer for these modules. It writes `index.html` and `metadata.json` beside the context and keeps answer/check details collapsible so the page can be used as a learning artifact without creating session state.

## 2026-07-01 — Deep modules use a Peter Zhou courseware renderer, not TeachAny wholesale

Deep KnowledgeModule pages may now render as Minecraft-styled paged courseware through `knowledge_learning.py render-courseware`. This deliberately borrows TeachAny's useful courseware shape: one teaching beat per page, problem anchor, objectives, pretest, core model, knowledge map, variant taxonomy, dynamic-demo slot, scaffolded example, ConcepTest, transfer practice, posttest, comic/visual slot, evidence, and summary.

The renderer keeps Peter Zhou's local boundaries. It reads `KnowledgeModuleContext`, writes local `courseware.html` plus `courseware-metadata.json`, uses Peter Zhou Minecraft styling, and does not inherit TeachAny branding, Gallery publishing, feedback-password gates, mandatory TTS/video, remote courseware registry, or mandatory knowledge-tree registration. The existing long-page `render-page` output remains available for archive/reference views.

The concrete TeachAny source contracts used by this adaptation are vendored under `skills/peter-zhou/references/teachany-source/` with `manifest.json`. `knowledge_learning.py audit-teachany-source --json` verifies the MIT license, original file paths, `copy_mode=verbatim`, roles, and sha256 hashes, and the smoke test runs the audit before the local workflow.

`audit-teachany-source` also extracts source contracts from the vendored Phase 1 checklist, course skeleton, and content-section template. `validate-courseware` checks those contracts directly, including required review-course sections and the main interaction. The default main interaction is a clickable SVG branch map with synchronized controls and diagnosis text; prose-only interaction cards should be treated as a regression unless replaced by an equivalent topic-specific SVG/Canvas surface.

## 2026-07-11 — Knowledge graph owns the visible lesson; TeachAny is a hidden quality gate

Marble and K12-KGraph own durable knowledge structure, prerequisite relations, exercise links, and the selected teaching subgraph. The visible deep-learning page follows that selected graph instead of expanding every TeachAny planning field into a section.

The default student courseware has exactly six cards: one integrated entry/diagnosis card, three mechanism cards, one prerequisite/core/transfer practice card, and one exam-check summary card. A mechanism card may contain more than one closely related graph mechanism when the selected subgraph has more than three groups.

TeachAny remains useful for offline planning and validation. Problem anchor, pretest, scaffold, main interaction, ConcepTest, adaptive branch, synthesis, posttest, and summary are satisfied as integrated quality markers inside the six-card flow. They are not visible page names. Section-hint and tutor-card browser assets are no longer loaded into the student page.

K12 Smart Teacher contributes student language, analogy, wrong-vs-right thinking, and concise checks inside mechanism cards. Xiaohei and XFPS are optional enhancement assets; neither gets a default standalone card.

## 2026-07-12 — Graph LessonBlueprint supersedes reference-project courseware contracts

Deep knowledge courseware no longer derives its visible structure, fields, validation rules, or animation behavior from TeachAny or K12 Smart Teacher. Those repositories remain historical references only and do not own the production lesson interface.

The selected knowledge graph now declares coherent `learning_units[]`. The running agent creates a `graph_teaching_draft.v1` for exactly one selected unit, translating reviewed nodes into concise student language, analogies, examples, misconceptions, checks, and semantic animation steps. `knowledge_learning.py build-context` validates the draft and assembles `graph_lesson_blueprint.v1`; graph-backed builds require `--knowledge-selection`, `--knowledge-practice`, and `--teaching-draft` together.

The default renderer reads only the blueprint for student-facing content. It emits six roles: entry, three mechanism cards, linked practice, and summary. Mechanism cards retain node refs. Animations default to paused, expose previous/next/auto/replay controls, preserve prior mathematical states, and must end in a student check. Entry, practice, and summary cards have no decorative animation.

The content policy targets 55% graph/verified exercises, 25% current-model teaching translation, 15% student mistake evidence, and 5% fixed template copy. Previously frozen Agent prose is capped at 5% and cannot ground factual claims. Legacy planning fields may remain in historical `KnowledgeModuleContext` files for compatibility, but graph-backed rendering and validation ignore them.

Practice answers use a two-step static-page gate. A student must first enter and submit an answer, which locks that task's input. Only then is the separate `显示答案` control enabled; submitting alone does not reveal the answer. This is an instructional UI gate, not a security boundary, because a standalone HTML artifact necessarily contains its grading content.

## 2026-07-13 — Scripts own the deep-courseware state machine

The default KnowledgeModule courseware path uses one `knowledge_learning.py build-courseware` command. The command requires graph selection, verified practice, and an agent-authored `graph_teaching_draft.v1`; it then filters wrong-question evidence, assembles the context and `graph_lesson_blueprint.v1`, renders HTML, and runs semantic validation. The agent supplies teaching translation only and cannot replace the graph scope, evidence set, or practice set.

`render-courseware` no longer silently accepts historical contexts without a lesson blueprint. Missing reviewed topic packages, learning units, or verified practice are blocking source-contract gaps, not reasons to fall back to topic-name branches or TeachAny-derived page contracts.

Runtime scripts never read ignored `.reference-projects/` content, including the formerly optional `k12-knowledge-points` lookup. Reference data becomes authoritative only after selected material is reviewed and copied into tracked graph topic packages. Historical continuous-page contexts use deterministic built-in scaffolds so installed hosts produce the same output.

Eligible mistake evidence must have visible question text, student answer, mistake analysis, and total confidence of at least `0.70`. Rejected records remain unchanged in the mistake bank but are listed in `excluded_wrong_question_evidence`; they do not appear in the lesson and do not receive mastery credit from its linked practice. The first courseware card visibly renders each selected evidence anchor, and validation compares the rendered evidence with the archived context rather than trusting a marker attribute.

## 2026-07-13 — Topic assets have packaged and Agent-generated trust classes

Deep-learning topic availability is no longer limited to overlays shipped with the Skill. `knowledge_graph.py resolve-topic-package` is the only resolution interface: it prefers a versioned `packaged_reviewed` overlay and otherwise accepts a runtime `agent_generated` package archived under `data/knowledge-assets/topics/<topic>/package.json`.

The running Agent is responsible for authoring a missing-topic candidate, but not for declaring it valid or placing it directly into production. `archive-agent-topic` checks the base graph version, node and edge references, mistake mappings, coherent learning units, provenance, and exactly three prerequisite/core/transfer exercises with five passing verification checks. It then writes the validation report and content hash. Same content is reused; changed content requires explicit refresh. A later packaged overlay supersedes runtime selection without deleting or disguising the Agent archive.

`asset_origin=packaged_reviewed` means reviewed and version-controlled with the Skill. `asset_origin=agent_generated` plus `verification_status=agent_verified` means created during a production Agent run and accepted by script validation. These are distinct trust classes even when they produce the same downstream topic-slice interface. One eligible student mistake is sufficient grounding evidence; the three-item minimum applies to verified practice roles, not source mistakes.

## 2026-07-13 — Dashboard discovers validated courseware without an index

Deep KnowledgeModule publication is represented by its own `courseware-metadata.json`, not by the lightweight `knowledge-pages/index.json` and not by a new aggregate table. `render_courseware_page` first writes `status=rendered`. Only the complete `build-courseware` state machine may promote metadata to `status=rendered_and_validated`, after semantic validation succeeds, and it records the passed checks.

`chat_dashboard.py` scans `data/knowledge-modules/*/topic-*/courseware-metadata.json` on demand. It displays only promoted modules whose `html_ref` exists and resolves inside the authoritative `data/` directory. This makes failed, partial, stale, missing, or path-escaping assets undiscoverable while preserving direct local archive ownership.

## 2026-07-19 — Minecraft knowledge world is a Dashboard projection, not an app runtime

Peter Zhou remains an Agent-driven skill. `chat_dashboard.py` may render the same
canonical, script-computed Dashboard object as either compact Agent-chat Markdown or
an optional student-facing Minecraft knowledge-world HTML. The HTML maps mastered
wrong questions to repaired subject regions and exposes existing local assets. It is
read-only and refreshable, stores no parallel progress counters, and cannot claim to
run recognition, grading, generation, or persistence directly. Browser actions copy
natural-language commands for the student to return to Agent chat.

`knowledge_overview.py overview` computes reports on demand from canonical JSON stores. It counts only `is_wrong=true`, derives `mastery_score` from correction counters, computes `learning_progress = mastered_wrong_count / total_wrong_count`, sorts weak tags by unmastered count descending then tag mastery ascending then total wrong count descending, and does not maintain aggregate tables.

Weak knowledge points should sort by unmastered wrong-question count descending, then `tag_mastery` ascending, then total wrong-question count descending. This prioritizes high-volume weak tags over rare one-off mistakes while still surfacing low-mastery areas.

## 2026-06-21 — Mistake bank uses subject JSON files

Store the mistake-bank records as JSON, not YAML. Use one local JSON file per subject under `data/mistake-bank/`, such as `data/mistake-bank/math.json` or `data/mistake-bank/physics.json`. JSON is the baseline because the core workflows need stable scripted reads and writes for filtering `is_wrong=true`, generating correction practice, and recording outcomes.

The mistake-bank file name follows the normalized `subject` slug. If a record starts as `unknown` and is later confirmed as a default subject, move/update the record into that subject's JSON file.

Store generated practice records separately from the mistake bank, also as one JSON file per subject under `data/practice-questions/`, such as `data/practice-questions/math.json`. Cross-subject practice records are invalid.

## 2026-06-21 — Wrong-question lists sort by source position

Do not store a per-paper wrong-question index just to display an ordered list. Sort a paper's wrong questions by source position: `page_number` first, then parsed `question_number` when available. If source position cannot be parsed reliably, fall back to record creation order.

`question_number` should be stored as a string, not a numeric-only field. Real papers can use labels such as `1`, `7`, `二、3`, `填空-2`, or `附加题1`; sorting should not depend on parsing every question label into an integer.

## 2026-07-13 — One runtime host owns student data; development uses disposable snapshots

Only one installed runtime host writes a student's real Peter Zhou data. Its configured local data directory is authoritative, while GitHub and development clones own code rather than production learning state.

When real data is useful for development, a developer may manually pull a one-way snapshot into ignored `tmp/runtime-data-snapshot/`. The pull stages a complete copy before replacing the previous snapshot, never targets the development clone's `data/`, never pushes back, and is not scheduled automatically. Development commands must pass the snapshot path explicitly.

This operating model intentionally does not add a central database, bidirectional merge, production-data backup, or cross-host/local write lock. A pull should be initiated only when no runtime workflow is actively mutating data. Revisit this decision if a second runtime host or offline multi-writer requirement is introduced.

## 2026-07-23 — Structured Dashboard actions and one-resume chat grading

Dashboard routing and daily review should minimize Agent/script turns without moving
judgment into Python. One Dashboard JSON call returns both student-facing Markdown
and structured action execution data; natural-language prompts remain fallback only.
For a displayed chat question, the Agent privately reads the script-owned grading
context and submits `agent_chat_item_grading.v1` together with the student's answer
in one resume. Scripts still create `AnswerSubmissionBundle`, normalize the grade,
and apply exactly-once mastery updates. The historical two-resume path remains a
compatibility contract for already-running installations.

## 2026-07-30 — Printed text emphasis is canonical structured data

Question meaning may depend on printed dots, straight underlines, or wavy underlines.
Recognition therefore stores each student-visible target in `text_marks[]` with an
exact field, text, one-based occurrence, and style. The renderer, not the Agent,
turns that structure into PDF/HTML emphasis. Plain prose such as “解释加点字” is not
enough because the target cannot be reconstructed reliably after intake.

The recognition review reports `missing_text_marks`, and the correction-paper
printability gate refuses approval while a mark-dependent question has no structured
target. `text_marks` is included in the print fingerprint, so repairing or changing a
target invalidates an earlier approval. Existing records are repaired only by
native-vision comparison with their source crop and script-owned `apply-review`.

Returned-scan review also receives the expected marks from the canonical record.
For an unanswered mark-dependent item, the Agent must report the printed visibility
of every exact target. Script normalization rejects an omitted check or a result that
claims the question is answerable while a required mark is missing. This prevents a
semantic record from being mistaken for proof that the issued paper rendered the mark.

## 2026-07-24 — Optional learning access derives from canonical grading evidence

Home-network access control is an optional adapter, not a new Peter Zhou runtime or a
second learning database. Dashboard and access policy share one live aggregate:
`total_mastery_score`, the sum of every current `is_wrong=true` record's script-owned
`mastery_score`. The daily access delta is the current aggregate minus the stored
local-day starting aggregate. Correction-paper grading and Agent-chat grading already
update the underlying correction counters through the same exactly-once path.

The confirmed policy unlocks both configured whole-LAN service rules when the daily
delta reaches `10.0`. In the MVP, restoring the blocked state is not an automatic
midnight, startup, wake, or Dashboard side effect. A user message containing `网络` or
`阻断` explicitly routes to one fixed-policy re-evaluation; it does not select the
resulting state. The Agent may
report and route a script-generated `LearningAccessDecision`, but it must not calculate
points, invent traffic targets, or author firewall rules.

iKuai rules are pre-created named objects listed in private runtime configuration.
Before a target enters either rule, it must be observed in router URL/application/
connection logs and classified as observed, inferred, or unknown. An adapter may toggle
only the configured allowlist, must verify the resulting state, and must fail without a
write when current state cannot be read. Personal addresses, credentials, sessions, and
traffic evidence never enter Git.

The observation compiler accepts only directly transcribed router-log fields from
paired baseline and controlled-reproduction windows. A target seen in both windows is
kept as observed background evidence but excluded from candidates. The compiler labels
missing baseline/identity/endpoint evidence `unknown` and always emits
`rule_write_allowed=false`.
Potential `inferred` targets belong to a later human review artifact and cannot be
promoted by the observation compiler or supplied to the router adapter.

The production automation boundary is a CLI adapter over iKuai's local Web JSON API,
not browser automation and not the restricted SSH maintenance console. Runtime
configuration may store the local endpoint, Web username, and a credential-source
name, but never a password, token, or session cookie. The first live capability is a
read-only firmware probe; rule status and reconciliation remain blocked until the
installed firmware's rule/log functions are observed and reviewed.

The student-facing Agent is not a network-control principal. It may display current
progress and a script-derived verified state, but it may not accept or translate
natural-language lock, unlock, postpone, or override requests. Production router
credentials must be unavailable to that Agent process; the environment-variable
credential path is POC-only.

Production reconciliation is privilege-separated. It has a fixed administrator-owned
policy and credential store, accepts no desired-state or router-rule arguments, and
recomputes the local-day decision from canonical grading evidence before each write.
Successful grading persistence may run an unlock-only check; a below-threshold result
must not restore blocking. The explicit `网络`/`阻断` route is the only full MVP
reconciliation and may restore blocking from the fixed policy. Dashboard remains
read-only. Automatic protected reset and credential isolation are deferred to issue
#27.
This protects the conversational product boundary; a macOS administrator can still
bypass local controls and is outside the threat model.

## 2026-08-01 — HTML learning assets use an on-demand TV browser, not DLNA

DLNA and HTML display are different modules at different seams. The home-control DLNA
adapter remains a transition-only full-screen PNG notice because AVTransport does not
provide an HTML/JavaScript runtime. A validated Minecraft Dashboard or ExplanationPage
uses the independent `TVDisplay` interface: `probe`, `show`, `status`, and `stop`.

The Android-TV adapter is script-owned. It accepts no arbitrary URL, path, package,
activity, ADB argument, or shell text. `show` validates one contained Peter Zhou asset,
projects a WebView-compatible read-only bundle, copies only referenced local files into
a hashed manifest, and exposes that manifest behind a random token for a bounded
on-demand HTTP session. It launches only the fixed Android VIEW intent and reports
`display_verified` only after the television fetches the entry page.

Television presentation is not an answer-entry surface. The projection removes answer
fields, submission JSON, grading scripts, and external MathJax while preserving local
formula fallbacks, images, teaching content, and navigation. Canonical HTML remains
unchanged, and grading/mastery continue through the existing MacBook/phone submission
workflow. Runtime configuration stores only the private target, ADB port, and session
duration; Android tooling and authorization remain administrator-owned prerequisites.
No always-on Peter Zhou service is introduced.

## 2026-08-03 — Native APK is the target TV learning client

The validated TCL Android-TV APK POC changes the target display adapter, not the
Peter Zhou ownership model. Issue #28 passed real-device P0 acceptance on 2026-08-04;
the bounded browser projection remains a compatibility fallback. The target is a
native TV shell with an embedded Android System WebView: Peter Zhou no longer launches
or depends on the television's browser application, but it also does not bundle a full
Chromium or Gecko engine.

The APK packages the reusable rendering runtime: TV navigation and focus, local formula
support, controlled HTML/JavaScript execution, content validation, and a disposable
cache. Personal Dashboard, ExplanationPage, and KnowledgeModule output must not be
baked into the distributable APK. The runtime host builds a manifest- and hash-verified
`tv_content_bundle.v1`, publishes it through the fixed `TVDisplay` interface, and
remains authoritative for generated assets and all student data.

P0 is read-only and must support real local images, SVG, local iframe animation,
formulas, D-pad navigation, scrolling, animation controls, and predictable Back
behavior without external network access. The confirmed scope excludes drafts and
answer submission from the APK. The television must never own answer keys, grading,
mastery calculation, recognition, model access, or router control. `build-bundle`,
`probe`, `show`, `status`, and `stop` remain the Agent-facing contract while the device
adapter migrates from system-browser launch to the native client.

The target TCL firmware reclaims the foreground for its TV-input Activity several
seconds after a side-loaded Activity starts. Native host projection therefore uses a
fixed, administrator-authorized `DisplayOverlayService` instead of a relaunch loop or
kiosk mode. The service is read-only, loads only verified bundles, receives only the
fixed bundle id plus configured expiry, and is removed by Back, expiry, or `stop`.
Installation owns the one-time Android display-overlay app-op; normal Agent calls
cannot grant it. `display_verified` requires fresh WebView readiness and stable
foreground ownership. The Leanback Activity remains the manually launchable native
home shell, while the bounded service owns host-initiated presentation on affected
firmware.

Android 9 prevents the ADB shell from starting that background service directly. The
fixed exported `MainActivity` is therefore the only device entry point for host
projection: it accepts only the fixed bundle id and configured expiry, starts the
in-package service while foreground, then finishes. It is `singleTop` and handles both
initial and subsequent intents so an installer-opened home Activity cannot swallow a
later projection request. A service overlay already holding focus means host launch
must not use `am start -W`; readiness and foreground checks remain the authoritative
completion signal.

The target System WebView is Chromium 66 and does not understand OKLCH colors used by
current learning templates. The projection compiler converts the supported simple
`oklch(L C h)` form to deterministic clipped sRGB hex values inside disposable TV
bundles. Canonical HTML remains unchanged. This compatibility transform sits beside
the existing `color-mix()` fallback and applies to inline and referenced CSS.

## 2026-07-16 — One resumable workflow interface, unified answer evidence

Normal Agent-driven operations use `workflow.py start/status/resume/list`. The
running Agent still owns vision, grading, teaching translation, and conversation;
Python owns state transitions, fingerprints, durable JSON, exactly-once evidence,
asset publication, and validation. Existing focused CLIs remain available for
diagnosis and repair.

All correction answers use `answer_submission_bundle.v1`, including explanation
HTML, knowledge HTML, electronic papers, returned scans, and Agent-chat review.
Original redo correctness contributes `1.0`; similar practice contributes `1.0`.
Evidence refs prevent retry/resume from awarding the same result twice. Failed
submissions preserve the original bundle plus embedded structured retry metadata.

The short daily review remains a chat workflow, not a service, PDF, HTML page, or
learning-session table. It selects one currently non-mastered original and 2-3
transient transfer tasks, asks one at a time, and derives progress from canonical
attempts. Every successful original or linked transfer answer contributes `1.0`.
The workflow relays script-owned mastery changes rather than having the Agent infer
or narrate a score independently.

Generated multi-file assets are staged through a reusable publisher, while durable
text/bytes/JSON writes use same-directory atomic replacement. Runtime audits
distinguish canonical assets from reproducible `rendered-pages/` and
`recognition-runs/` caches; pruning is dry-run by default.

## 2026-06-21 — Adapt references selectively, not wholesale

The two reference projects have been reviewed and distilled in `docs/agents/REFERENCE_ADAPTATION.md`. That file should guide implementation borrowing.

From K12 Smart Teacher, borrow the teaching loop, subject/stage clue reference, wrong-question explanation checklist, three-level practice idea, and video recommendation criteria. Do not borrow OCR-first behavior, `.workbuddy` memory, a monolithic skill file, mandatory video recommendations, automatic dependency installation, or Word-first output.

From TeachAny, borrow progressive disclosure, KCP-style knowledge context, first-principles learning-page structure, assessment/diagnostic-feedback rules, HTML section templates, subject-specific interaction choices, and validation mindset. Do not borrow mandatory TTS/video/KG/AI-tutor modules, community publishing, feedback-password flow, remote courseware registry assumptions, automatic self-update, or the full 12-page courseware baseline as a requirement for Peter Zhou.

Peter Zhou should create smaller local templates, validators, scripts, and subskills that preserve its own boundaries: agent-owned vision and teaching judgment; script-owned persistence, rendering, validation, ids, and status transitions.

Because reference-project licensing is mixed, Peter Zhou should prefer reimplementation over full-file copying. If a later implementation copies a concrete MIT-licensed snippet from the nested TeachAny skill, preserve required notices. Do not copy root-level TeachAny branded/courseware assets or K12 reference source wholesale.
