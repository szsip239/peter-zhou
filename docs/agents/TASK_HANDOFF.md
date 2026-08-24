# Task Handoff

## Current Task

Finish grilling the product design, then implement the Peter Zhou navigator skill and focused subskills.

## Completed

- Created GitHub repository `szsip239/peter-zhou`.
- Isolated local reference projects under `.reference-projects/`.
- Added `.gitignore`, `README.md`, and `REFERENCE_PROJECTS.md`.
- Added project-level `AGENTS.md`.
- Added Matt skill setup files under `docs/agents/`.
- Rendered a representative handwritten PDF to PNG pages for visual inspection.
- Created `scripts/poc_vision_pdf_vs_image.py` to compare rendered image input with direct PDF data URL attempts through OpenAI-compatible providers.
- Created `docs/poc/vision-pdf-vs-image.md` with the local visual baseline and provider-input conclusion.
- Ran external providers: Ark Doubao, Ark MiniMax M3, and DashScope Qwen successfully recognized wrong questions from rendered PNG pages; direct PDF data URL failed for all tested providers.
- Confirmed model routing decision: default to the running agent's native vision capability; use Ark `doubao-seed-2.0-pro` for review or fallback.
- Confirmed schema direction: recognition persists `RawMistakeRecord` entries with wrong-question crop image refs, lightweight analysis, correct answer, knowledge tags, and paper-level metadata; detailed explanations are later `ExplanationArtifact` records.
- Confirmed explanation semantics: detailed explanations are generated on demand and cached as `ExplanationArtifact` records keyed to `wrong_question_id` and `crop_image_ref`; do not add `raw_record_version`.
- Confirmed explanation storage semantics: store explanation artifacts in subject JSON files under `data/explanations/`, with `explanation_id` formatted as `explanation-<subject>-NNNN`.
- Confirmed explanation archive semantics: reuse an existing wrong-question explanation and its generated assets by default; create a new archived explanation only when the user explicitly asks to regenerate.
- Confirmed high-cost generation semantics: default detailed explanations are complete; only concrete high-cost follow-ups such as real illustration images, dynamic visuals, subject diagrams, KnowledgePages, and video search become `optional_generation_tasks` and require user confirmation.
- Confirmed TeachAny explanation semantics: default detailed explanations include low-cost `teaching_sequence[]`, `interactive_checks[]`, and optional `dynamic_visual_plan`; actual dynamic asset generation remains confirmation-gated.
- Confirmed video recommendation semantics: store recommended videos in `ExplanationArtifact.video_recommendations`, with title, URL, source, reason, and retrieval time; do not store them on `RawMistakeRecord`; video search is no longer default and should run only when explicitly requested.
- Confirmed id scope: no student id is needed; wrong-question ids increment globally within each subject.
- Confirmed ingestion constraint: original source documents are deduplicated by source file name plus processing status; no content hash is required.
- Confirmed duplicate handling: same-file-name documents with `status=processed` or `status=confirmed` are skipped as already handled; only `status=failed` can be retried.
- Confirmed source document storage: store `SourceDocument` entries in `data/source-documents.json` with file name, paper metadata, status, processed/confirmed timestamps, and error fields; use it for dedupe and status flow instead of scanning subject mistake-bank JSON files.
- Confirmed failure tracking: recognition failures still write/update `SourceDocument` with `status=failed`, `error_message`, `failed_at`, and optional `retry_count`.
- Confirmed retry semantics: retrying a failed source document updates the existing same-`file_name` `SourceDocument`, increments `retry_count`, and transitions through `processing` to `processed` or back to `failed`.
- Confirmed paper id semantics: derive `paper_id` from the source file name stem, normalize to lowercase kebab-case, and strip a generic leading `img-` prefix, e.g. `IMG_2026620_152551.pdf` -> `2026620-152551`.
- Confirmed paper metadata semantics: extract `paper_date` only from the source file name and store it as `YYYY-MM-DD` using the first parseable date; recognize `paper_name` during wrong-question recognition and write it into paper metadata.
- Confirmed subject semantics: have the vision model judge `subject` during recognition and normalize to default slugs `math`, `physics`, `chemistry`, `english`, or `chinese`; use `unknown` only as a low-confidence fallback.
- Confirmed knowledge tag semantics: use lightweight structured `knowledge_tags` objects with `tag`, `subject`, and `confidence`; aggregate by tag first, without building a complex knowledge graph initially.
- Confirmed recognition confidence semantics: store only one overall `confidence` on `RawMistakeRecord`; do not add field-level confidence fields for now.
- Confirmed no cross-paper aggregation: do not add `canonical_mistake_id`; different papers produce independent raw records.
- Confirmed status semantics: `processed` means machine recognition completed; `confirmed` means the user reviewed and accepted or corrected the recognized mistakes.
- Confirmed review report flow: after recognition, the normal skill flow generates a non-persisted `MistakeReviewReport` asking the user to review recognized wrong questions; if the user does not review, the records remain `processed` and usable. Review changes write back to mistake-bank JSON and source document status.
- Confirmed user review semantics: user confirmation may change recognition fields, and `is_wrong` controls whether an item is treated as a final wrong question.
- Confirmed count semantics: do not store per-paper count or index fields; derive paper counts by querying records with the same `paper_id` and `is_wrong=true`.
- Confirmed ordering semantics: display paper wrong-question lists by `page_number`, then parsed `question_number`, with record creation order as the fallback.
- Confirmed question label semantics: store `question_number` as a string, not a numeric-only field.
- Confirmed visual evidence semantics: persist only the wrong-question crop image; do not store full-page image refs or bbox fields. If a wrong question spans pages or discontinuous regions, store one stitched crop image.
- Confirmed crop storage semantics: keep crop images in one flat local directory, with file names carrying `paper_id` and `wrong_question_id`; store the relative path in `crop_image_ref`.
- Confirmed mistake-bank storage format: use subject JSON files under `data/mistake-bank/`, not YAML.
- Confirmed id allocation: `wrong_question_id` is assigned at recognition-time record creation; records default to `is_wrong=true`; ids are not reused if later marked `is_wrong=false`. If `subject=unknown`, use a temporary `unknown-0001` style id and replace it with a formal subject-scoped id when the subject is confirmed, updating `crop_image_ref` accordingly.
- Confirmed correction state semantics: do not store a single `corrected` boolean; store correction counters for original attempts/correct attempts, similar-practice attempts/correct attempts, and last attempt timestamp.
- Confirmed mastery score semantics: derive `mastery_score = original_correct_count * 1.0 + similar_correct_count * 1.0`; treat `mastery_score >= 1.0` as mastered.
- Confirmed correction candidate semantics: mastered wrong questions are excluded from correction-practice candidates by default, but remain visible in overview and can be included if the user explicitly requests mastered-question review.
- Confirmed correction candidate ordering: sort non-mastered candidates by `mastery_score` ascending, so score `0` and low-score mistakes come first.
- Confirmed knowledge-point mastery semantics: group `is_wrong=true` records by `knowledge_tags[].tag`, derive `tag_mastery = min(1.0, average(mastery_score))`, and show wrong-question count plus mastered count.
- Confirmed learning progress semantics: derive `learning_progress = mastered_wrong_count / total_wrong_count`, where both counts only consider `is_wrong=true` records and mastered means `mastery_score >= 1.0`.
- Confirmed original redo semantics: store original-question redo attempts inside `RawMistakeRecord.original_attempts` and summarize them into `correction.original_attempt_count` / `original_correct_count`; durable correction-paper generated practice uses `PracticeQuestionRecord`.
- Confirmed answer attempt semantics: use the shared `AnswerAttempt` shape for original redo attempts and generated practice attempts; `attempt_id` only needs to be unique within its parent record.
- Confirmed generated practice semantics: durable non-original correction-paper practice questions use separate single-subject `PracticeQuestionRecord` entries under `data/practice-questions/<subject>.json` with answer history and `linked_wrong_question_ids`, because one practice question may relate to multiple same-subject original wrong questions. Practice records must not link across subjects. Inline explanation-page practice is archived through submitted answer bundles and updates linked wrong-question counters after grading without maintaining long-lived practice ids.
- Confirmed practice id semantics: `practice_question_id` is subject-scoped and formatted as `practice-<subject>-NNNN`, e.g. `practice-math-0001`.
- Confirmed practice counting semantics: one practice answer attempt updates similar-practice counters on every linked original wrong question, while total generated-practice overviews deduplicate by `practice_question_id`.
- Confirmed exclusion behavior: `is_wrong=false` records remain in storage with exclusion metadata but are filtered out of final mistake-bank workflows.
- Confirmed workflow preference: during grill-with-docs, batch commits until the full grill session is complete unless the user asks for an immediate commit.
- Confirmed source scan scope: scan only the top level of the configured source directory, and support `.pdf`, `.png`, `.jpg`, and `.jpeg` in the baseline.
- Confirmed PDF handling: scripts convert PDFs to ordered PNG page images before vision recognition, and rendered intermediate pages are kept as debug/cache artifacts.
- Confirmed standalone image handling: do not implicitly combine image files into one paper; each standalone image is its own `SourceDocument` unless a future explicit grouping rule is introduced.
- Confirmed agent/script boundary: scripts manage deterministic file queue, PDF rendering, JSON writes, id assignment, crop persistence, and status transitions; the agent handles visual understanding, teacher-mark interpretation, grading judgment, subject/paper-name recognition, lightweight analysis, knowledge tagging, and review-report generation.
- Confirmed batch behavior: scripts may process all pending supported files in one run, one `SourceDocument` at a time, and a failed file should not block remaining files.
- Confirmed fallback behavior: if the running agent's native vision fails for a source document, use Volcengine Ark `doubao-seed-2.0-pro` as fallback; do not commit provider credentials.
- Confirmed persistence boundary: long-lived JSON files are written by scripts after validation, not directly by LLM output. The agent/fallback model produces structured `RecognitionResult` data; scripts assign ids, update statuses, write subject JSON, persist crops, and update counters.
- Confirmed recognition artifact behavior: keep intermediate recognition results under `data/recognition-runs/<paper_id>/recognition-result.json` for debugging, but canonical business queries read scripted JSON files.
- Confirmed fallback conflict behavior: native agent output is primary unless it fails; fallback output substitutes for failed native output or serves as explicit review/comparison material. Do not write duplicate competing mistake sets.
- Confirmed LearningProfile direction: keep a single local personalization profile initialized by a first-use interview; it may store learner alias, grade/stage, term, explanation preferences, difficulty preference, goals, or weak subjects, but no student ids or multi-user model.
- Confirmed explanation flow: use `RawMistakeRecord` plus `crop_image_ref` for detailed explanations, let the agent re-interpret the visual crop, compare against recognition-time lightweight analysis, then generate structured teaching content.
- Confirmed TeachAny adaptation: use TeachAny's paged HTML courseware and content-section patterns as inspiration for default local `ExplanationPage` output, but do not import TeachAny's full publishing, knowledge-tree, mandatory TTS, or full courseware baseline for every wrong-question explanation.
- Confirmed explanation presentation semantics: detailed explanations default to local HTML plus generated Xiaohei-style teaching illustrations. The four illustration purposes are root-cause portrait, concept anchor, solution path, and trap guardrail. These explain thinking and must not replace exact subject diagrams or source-question assets.
- Confirmed teaching order: explanation normally precedes practice; direct practice generation is allowed when explicitly requested by the user.
- Confirmed correction-paper format: correction practice should produce a printable PDF, with layout inspired by K12 Smart Teacher's grouped practice design but readable in grayscale.
- Confirmed offline correction loop: user prints the PDF, student answers on paper, then user returns a scan/photo/PDF to be graded by model-native vision and matched back to generated paper metadata.
- Confirmed correction-paper persistence: scripts own PDF rendering, metadata writes, practice-record persistence, and attempt/counter updates.
- Confirmed correction-paper subject scope: a correction paper may mix subjects, but generated practice records remain single-subject.
- Confirmed correction-paper print markers: print a plain-text subjectless id such as `correction-paper-0001`; do not require QR codes.
- Confirmed student PDF content: do not include answers, explanations, or grading keys in the student-facing printable PDF.
- Confirmed correction-paper storage: PDFs go under `data/correction-papers/files/`, metadata under `data/correction-papers/index.json`, and returned-paper recognition/debug artifacts under `data/correction-paper-runs/<correction_paper_id>/`.
- Confirmed knowledge-learning scope: generate reusable TeachAny-style HTML pages for a subject/knowledge tag, focused on first-principles decomposition and TeachAny knowledge-point templates.
- Confirmed knowledge-learning persistence: archive generated pages and reuse them for the same normalized knowledge point; do not create learning-session records or extra completion/progress tracking for knowledge pages.
- Confirmed overview scope: compute text/Markdown reports on demand from canonical JSON stores; do not store aggregate tables.
- Confirmed overview dimensions: include total wrong questions, subject breakdown, mastered/unmastered counts, learning progress, weak knowledge-point Top N, prioritized correction candidates, recent source papers, and recent correction-paper status.
- Confirmed weak-tag sorting: unmastered wrong-question count descending, then `tag_mastery` ascending, then total wrong-question count descending.
- Reviewed both local reference projects and distilled borrow/do-not-borrow decisions into `docs/agents/REFERENCE_ADAPTATION.md`.
- Confirmed reference adaptation boundary: borrow K12 Smart Teacher's teaching loop, subject/stage clues, explanation checklist, practice tiers, and video-quality criteria; borrow TeachAny's progressive disclosure, KCP-style knowledge context, first-principles learning page structure, section templates, interaction choices, assessment rules, and validators; do not import OCR-first behavior, WorkBuddy memory, Word-first output, TeachAny publishing, mandatory TTS/KG/AI tutor, remote courseware registry, or auto-update/install flows.
- Published first implementation milestone issues:
  - #1 Skill Skeleton And Packaging Guardrails
  - #2 Core Data Schemas And Script-Owned Persistence
  - #3 Source Queue To Source Manifest Pipeline
  - #4 Recognition Result To Mistake Bank Intake
  - #5 Vision Recognition With Doubao Fallback
  - #6 Explanation And Rich Teaching Artifacts
  - #7 Correction Practice Loop
  - #8 KnowledgePage And Overview Reports
- Completed #1 with TDD:
  - Added `skills/peter-zhou/` navigator skill and six focused subskill skeletons.
  - Added package guardrails in `skills/peter-zhou/.skillignore`.
  - Added read-only `skills/peter-zhou/scripts/doctor.py`.
  - Added `tests/test_skill_skeleton.py` coverage for navigator routing, package exclusions, doctor behavior, and portable runtime-path guardrails.
  - Validated with `python3 -m unittest`, `python3 skills/peter-zhou/scripts/doctor.py --json`, and skill `quick_validate.py`.
- Completed #2 with TDD:
  - Added `skills/peter-zhou/scripts/validate_record.py` validators for `SourceDocument`, `RecognitionResult`, `RawMistakeRecord`, `PracticeQuestionRecord`, `CorrectionPaper`, `ExplanationArtifact`, `AnswerAttempt`, and `LearningProfile`.
  - Added status-transition validation for source documents, including `processed -> confirmed` and terminal `confirmed`.
  - Added `skills/peter-zhou/scripts/allocate_id.py` for wrong-question, practice-question, explanation, correction-paper, and attempt ids.
  - Added `skills/peter-zhou/scripts/json_store.py` for validated atomic appends and source-document status updates.
  - Added `skills/peter-zhou/references/schema.md` plus valid/invalid executable fixtures for the four core intake records.
  - Validated with `python3 -m unittest`, skill `quick_validate.py`, and `python3 skills/peter-zhou/scripts/doctor.py --json`.
- Completed #3 with TDD:
  - Added `skills/peter-zhou/scripts/source_queue.py`.
  - Covered top-level-only scanning for `.pdf`, `.png`, `.jpg`, and `.jpeg`.
  - Created/updated `SourceDocument` records in `source-documents.json` using file name as duplicate key.
  - Skipped `processed` and `confirmed` files; allowed `failed` files only with explicit `--retry-failed` and retry metadata.
  - Rendered PDFs to ordered retained PNG page images and emitted standalone image manifests without merging images.
  - Wrote per-source manifests under `data/source-manifests/` and continued after per-file rendering failures.
  - Validated with `python3 -m unittest`, skill `quick_validate.py`, `python3 skills/peter-zhou/scripts/doctor.py --json`, and `git diff --check`.
- Completed #4 with TDD:
  - Added `skills/peter-zhou/scripts/intake_recognition.py`.
  - Persisted fixture `RecognitionResult` data into subject mistake-bank JSON with script-allocated wrong-question ids.
  - Saved flat crop artifacts named with `paper_id` and `wrong_question_id`.
  - Added documented stitched-crop stub sidecars for cross-page/multi-region crop metadata without coordinates.
  - Updated matching `SourceDocument` records to `processed` on success and `failed` with error details on invalid intake.
  - Generated non-persisted review reports from canonical source/mistake data.
  - Applied review updates for allowed recognition fields, including `is_wrong`, and marked the source `confirmed` only when requested.
  - Adjusted id allocation so `unknown-0001` style ids are allowed only for temporary wrong-question ids.
- Completed #5 with TDD:
  - Added `skills/peter-zhou/scripts/recognize_manifest.py`.
  - Added `build-prompt` to generate manifest-preserving native-vision prompts covering teacher-marked papers, unmarked grading, non-contiguous page order, structured `RecognitionResult`, and crop requirements.
  - Added `select-result` to prefer valid native output and use fallback output only when native output is structurally invalid.
  - Added canonical single-result writes under `data/recognition-runs/<paper_id>/recognition-result.json`.
  - Added `doubao-fallback` with runtime-only `ARK_API_KEY`, `ARK_BASE_URL`, and `ARK_MODEL`; no secrets are committed.
- Completed #6 with TDD:
  - Added `skills/peter-zhou/scripts/explain_mistake.py`.
  - Added crop-aware explanation prompts that include `RawMistakeRecord` plus `crop_image_path`.
  - Required stable `ExplanationArtifact.sections` for question restatement, student mistake, root cause, visual explanation, step-by-step solution, wrong-vs-right comparison, method card, common traps, and follow-up practice plan.
  - Required `ExplanationArtifact.teaching_illustrations` with default Xiaohei-style `root_cause_portrait` and `trap_guardrail` shot-list items.
  - Added TeachAny-style `teaching_sequence[]`, `interactive_checks[]`, and `dynamic_visual_plan` to ExplanationArtifacts and HTML rendering.
  - Added explanation quality validation to reject obviously generic placeholder advice before writing durable JSON.
  - Cached ExplanationArtifacts under `data/explanations/<subject>.json` with script-allocated explanation ids, default wrong-question reuse, and explicit `--regenerate` for new archive entries.
  - Added `generated_assets[]` so generated HTML pages, teaching illustrations, dynamic visuals, and subject diagrams can be archived and reused.
  - Added `optional_generation_tasks[]` for high-cost generation reminders that require explicit user confirmation.
  - Added local HTML ExplanationPage rendering from `skills/peter-zhou/templates/explanation-page.html`, with wrong-question crop, teaching-illustration plan, generated HTML asset indexing, placeholder validation, and interaction validation.
  - Kept video recommendations empty by default; non-empty entries must include verification metadata.
- Completed automated #7 slice with TDD; issue remains HITL-open:
  - Added `skills/peter-zhou/scripts/correction_practice.py`.
  - Generated practice records and correction-paper metadata from selected non-mastered wrong questions sorted by `mastery_score`.
  - Created student-facing ReportLab PDFs with plain-text correction paper id, clean original redo prompts, safe `student_facing_assets[]`, similar-practice items, type-sized answer/work spaces, and no answers/grading keys/raw wrong-question screenshots.
  - Recorded original redo attempts and updated original correction counters.
  - Recorded generated-practice attempts and updated all linked source wrong-question similar-practice counters.
  - Built returned answer-sheet vision prompts from saved correction-paper metadata.
  - Still need real returned scan/photo/PDF examples from the user before closing #7.
- Completed #8 with TDD:
  - Added `skills/peter-zhou/scripts/knowledge_overview.py`.
  - Added reusable KnowledgePage generation/reuse under `data/knowledge-pages/<subject>/<normalized_tag>/index.html`.
  - Added `data/knowledge-pages/index.json` archive indexing and overview `knowledge_page_recommendations[]`; recommendations are not generated until the user confirms, while archived pages are reused.
  - Added local `skills/peter-zhou/templates/knowledge-page.html`.
  - Added overview computation for total wrong count, subject breakdown, mastered/unmastered counts, learning progress, weak tags, correction candidates, recent sources, and recent correction papers.
  - Kept overview derived from canonical JSON with no aggregate tables.
- Completed #10 with TDD:
  - Updated issue #10 to include first-install requirements and the pure-skill-vs-npm decision.
  - Added `skills/peter-zhou/scripts/learning_profile.py` with `interview-prompt`, `upsert`, and `show`.
  - Persisted the single local `LearningProfile` at `data/learning-profile.json` through script-owned validation and atomic writes.
  - Rejected `student_id` and avoided multi-user semantics.
  - Documented first install as pure skill by default: run `doctor.py --json`, run `smoke_test.py --json`, then initialize the profile only when personalized flows need it.
  - Documented profile usage in explanation, correction-practice, knowledge-learning, and overview subskills.
- Continued #12 with TDD:
  - Added `skills/peter-zhou/scripts/knowledge_learning.py`.
  - Added `KnowledgeModuleContext` validation as `validate_record.py --kind knowledge-module-context`.
  - Built system-topic contexts from related mistake-bank tags or curated `--wrong-question-id` evidence, with problem anchors, at least three knowledge atoms, ABT framing, pretest/posttest checks, ConcepTest distractor diagnosis, scaffolded examples, Bloom-level transfer tasks, dynamic-visual plan, and default Xiaohei `concept_anchor` / `solution_path` / `trap_guardrail` plans.
  - Added `render-page` to create deep KnowledgeModule HTML pages under `data/knowledge-modules/<subject>/<normalized_topic>/index.html`.
  - Added `build-xiaohei-prompt` and `attach-xiaohei-image` for KnowledgeModule `concept_anchor`, `solution_path`, and `trap_guardrail` assets, keeping JSON mutation script-owned.
  - Generated and attached real Xiaohei assets for the sample `幂等于1的完整分类讨论` module under `data/knowledge-modules/math/topic-bfde8d06dc6d/`; `data/` remains ignored and is for local review.
  - Documented that deep knowledge learning is separate from lightweight `KnowledgePage` tag pages, while reusing the existing pixel/Minecraft HTML style direction and adapted Xiaohei child skill.
- Created #14 and continued TDD for the knowledge-system-first correction:
  - `KnowledgeModuleContext` now includes `knowledge_context_pack` and `phase1_contract`.
  - `phase1_contract` reads `LearningProfile` when present and marks inferred learner assumptions when the profile is missing.
  - Validator rejects missing KCP/contract, repeated atom first principles, missing non-wrong-question canonical examples, and weak variant taxonomy.
  - Xiaohei module prompts now use Phase 1 contract + knowledge atoms + variant taxonomy + misconception signals, not full source wrong-question stems or student answers.
  - KnowledgeModule HTML now leads with `大问题` and `知识地图`, then method/practice, with wrong-question evidence moved to the final supporting section.
  - Added `knowledge_learning.py render-courseware` and `skills/peter-zhou/templates/knowledge-module-courseware.html`.
  - The courseware renderer produces local Minecraft-styled paged HTML (`courseware.html`) from the same `KnowledgeModuleContext`, using TeachAny-like learning beats without TeachAny branding, publishing, mandatory TTS/video, or remote registry assumptions.
  - Generated the sample acceptance page at `data/knowledge-modules/math/topic-bfde8d06dc6d/courseware.html` with 15 pages and browser-verified navigation, ConcepTest feedback, desktop layout, mobile stacking, and no unresolved placeholders.
  - Improved the courseware page so problem-anchor selection updates later `当前关注` prompts, and the dynamic-demo page has clickable branch controls that update the displayed route, cue, and trap.
- Created #15 for TeachAny courseware asset migration:
  - Wrote an issue-level asset interpretation covering TeachAny `SKILL.md`, `RULES.md`, Phase 1 checklist, content richness standards, content-section templates, course skeleton, section hints, tutor card, validator, animation/tool-choice references, and example courseware.
  - Added local Peter Zhou courseware assets under `skills/peter-zhou/assets/courseware/`: `peter-zhou-section-hints.*` and `peter-zhou-tutor-card.*`.
  - Extended `KnowledgeModuleContext` with TeachAny-adapted `five_lens`, `main_interaction`, `section_hints`, and `levelled_practice`.
  - Extended the context validator so deep modules must include five lenses, a main interaction contract, section hints, and Level 1/2/3 practice.
  - Upgraded `render-courseware` to output an 18-page local Minecraft courseware flow: problem anchor, pretest, core model, five-lens section, knowledge map, variants, main interaction, dynamic demo, scaffold, ConcepTest, adaptive branches, transfer, posttest, Xiaohei plan, evidence, and summary/agent-prompt card.
  - Added `knowledge_learning.py validate-courseware` as a local quality gate for placeholders, TeachAny/Gallery branding leakage, local assets, problem anchor, pre/post test, five lenses, main interaction, ConcepTest diagnoses, adaptive branches, Level 1/2/3 practice, and card density.
  - Added `skills/peter-zhou/references/teachany-source/manifest.json` plus `knowledge_learning.py audit-teachany-source --json` so the vendored TeachAny MIT source assets are verified by path, role, copy mode, license, and sha256; `smoke_test.py` now runs this audit, and `courseware-metadata.json` records a compact `source_asset_audit`.
  - Extended `audit-teachany-source` to extract source contracts from the vendored TeachAny Phase 1 checklist, course skeleton, and content-section template; `validate-courseware` now reports `teachany_source_contracts` and fails if required review sections are missing.
  - Upgraded the main interaction page with a clickable SVG branch map (`data-branch-map-svg`) synchronized with the text controls and diagnostic feedback. Browser verification clicked `variant-002` and confirmed both SVG/control selected state plus cue/risk text updates.
  - Regenerated the real math sample at `data/knowledge-modules/math/topic-bfde8d06dc6d/courseware.html` from curated evidence `math-0011`, `math-0025`, and `math-0038`; validation passed.
  - Browser-verified the sample at `http://127.0.0.1:8767/knowledge-modules/math/topic-bfde8d06dc6d/courseware.html?v=teachany-migration-1`: 18 pages, current URL has no console errors, problem-anchor choice propagates to later prompts, and the main interaction updates cue/risk text.
  - Added courseware rendering and validation to `smoke_test.py`.
  - Continued #15 quality correction after self-review:
    - Added `first_principles_model`; `幂等于1` topics now explain identity base, zero exponent, and `-1` parity, while non-power topics use object / relationship / boundary fallbacks instead of leaking math language.
    - Reworked the core model slide into a first-principles board and the main interaction slide into candidate keep/reject testing with feedback.
    - Replaced meta transfer prompts with concrete Level 1/2/3 practice for the power-equals-one topic.
    - Removed desktop inner-scroll, thick side-tab, and width-transition layout regressions from the courseware template.
    - Hardened `validate-courseware` with `first_principles_model`, `candidate_testing`, `xiaohei_generation_contract`, and `courseware_layout_quality` checks.
    - Regenerated and browser-verified the math sample at `http://127.0.0.1:8767/knowledge-modules/math/topic-bfde8d06dc6d/courseware.html?v=quality-fix-2`.
    - #15 remains open because the actual generated multi-panel Xiaohei courseware comic asset still needs to be produced and archived.
  - Extended #15 after the product direction shifted from static courseware polish to research-backed deep learning plus game review:
    - Added a GitHub issue comment requiring `research_pack`, student-facing `core_teaching_cards`, and Minecraft/XFPS-style `review_game_spec`.
    - Added those three fields to `KnowledgeModuleContext` and validated them through `validate_record.py`.
    - Updated `render-courseware` with `调研依据`, `核心知识卡`, and `像素靶场` slides.
  - The XFPS MVP is a static clickable target range: correct key points and misconception decoys produce feedback without a heavyweight game runtime.
  - `validate-courseware` now checks `research_pack`, `core_teaching_cards`, and `review_game_spec`.
  - Added optional junior-high K12 knowledge-point reference integration from `.reference-projects/k12-knowledge-points/split/初中/`.
  - Added `student_lesson_pack` to `KnowledgeModuleContext` and validation. It distills the K12/reference-backed contract into a student-facing 7-minute path: core move, life analogy, wrong-vs-right, method card, and micro-steps.
  - Updated courseware rendering so `research_pack` remains generation metadata and is hidden from the student HTML; `validate-courseware` now checks `student_speed_path` and `research_pack_hidden`.
  - Regenerated the real complete-square sample from wrong questions `math-0013`, `math-0018`, `math-0033`, `math-0034`, and `math-0045`: `data/knowledge-modules/math/topic-2483a690e554/courseware.html`.
  - Browser verification for that sample passed: the `7分钟抓住本质` page fits a 1440x900 viewport, displays `完全平方公式结构识别` and `两头平方先站好`, hides `调研依据`, and keeps the section hint from covering the micro-steps.
  - Updated the #15 output target again based on user feedback: deep knowledge learning now renders a dynamic-card HTML page rather than a long slide/courseware deck.
  - Replaced the old `.slide-page` / play-mode courseware shell with `dynamic-card-module-page`, `#card-container`, and `.dynamic-card-nav`.
  - Every generated card now carries `data-dynamic-card="true"`, `data-card-motion`, and a visible `data-card-motion-stage`; formula/structure cards include `data-formula-morph="true"` mini animations.
  - Merged standalone core teaching cards and five-lens content into compact dynamic cards: the core model card now contains first-principles lines, formula/structure animations, short `形象比喻` / `换皮例子` / `误区` chips, and the 7-minute path carries the five lenses without adding an extra page.
  - Removed the student-facing wrong-question evidence page from the courseware flow; wrong-question evidence remains in `context.json` and other workflows.
  - Regenerated the real complete-square sample at `data/knowledge-modules/math/topic-2483a690e554/courseware.html`; validation passes `dynamic_card_layout`, `card_motion_density`, `formula_transformations`, and the TeachAny source-contract gate.
  - Browser-verified the sample at `http://127.0.0.1:8767/knowledge-modules/math/topic-2483a690e554/courseware.html?v=dynamic-card-v1`: 14 cards, 0 old `.slide-page` nodes, 14 motion rails, 3 formula morphs, 14 nav dots, and no old toolbar/play-mode controls.
  - Corrected the animation definition after user feedback: required animation now means video-like explanatory animation, not decorative floating or breathing effects.
  - Each card now renders a frame-based explainer (`data-explain-animation="true"`, `data-video-like-animation="true"`) with frames, captions, play/pause control, and a transform-based timeline.
  - Formula/structure animations now use four-step storyboards, e.g. complete-square cancellation shows original structure, expanded terms, canceling `+2ab/-2ab`, and final result in separate frames.
  - Browser verification on `?v=video-like-v3` showed 14 cards, 17 video-like animations, 68 frames, 68 captions, 17 play buttons, 17 progress bars, and the core formula animation advancing from frame 1 to frame 2 after entering the viewport.

## Next Steps

- The six-card graph lesson and complete-square acceptance slice passed user review plus desktop and `390x844` browser checks. Knowledge-module practice now uses a two-step gate: submit and lock the answer first, then enable `显示答案`; exported submission JSON remains answer-key-free.
- #14 and #16 can close as complete. #15 can close as superseded because the graph-owned renderer intentionally removed the old TeachAny-owned page contract and mandatory Xiaohei courseware card.
- Build the Agent-chat dashboard from live canonical JSON so starting Peter Zhou or asking for status returns compact mistake counts, progress, weak points, and common actions.
- Keep #12 open for detailed single-mistake explanation quality, #7/#13 open for real returned-scan grading, #9 for safe geometry assets, and #11 for clean-host installation validation.
- If continuing math/physics interaction generation, review `.reference-projects/jsxgraph/` and `.reference-projects/physics-notebook/` in detail and record concrete borrowable patterns before implementation.
- Extend the graph to another topic only after the complete-square overlay and page are accepted; do not bulk-promote unverified candidate exercises.
- Ask for returned correction-paper examples when ready to finish #7 HITL matching.
- Optionally run the full local pipeline on newly added files in the configured source directory.

## 2026-07-16 — Issues #19, #13, and #21 implementation

- Added `workflow_run.v1` / `workflow_result.v1` and the stable
  `workflow.py start/status/resume/list` interface.
- Migrated recognition, grading, explanation, knowledge-courseware,
  correction-paper, and Agent-chat review normal paths.
- Recognition now routes returned Peter Zhou correction papers into scan
  extraction and unified grading instead of school-paper mistake intake.
- Added shared `MistakeRepository`, `Mastery`, `WorkflowStore`, atomic text/byte
  writers, staged `AssetPublisher`, and read-only `DataDoctor`.
- Unified Agent-chat, HTML, electronic-paper, and returned-scan submissions.
  Exactly-once evidence refs prevent duplicate mastery increments; failed bundles
  retain structured retry metadata.
- Added `⏱ 今日 10 分钟复习`, one-question-at-a-time chat review, concise grading
  feedback, early stop, and mastery before/after values.
- Added workflow-specific doctor checks, bounded adapter timeouts, workflow smoke
  coverage, focused tests, and updated navigator/subskill/runtime documentation.

## 2026-08-03 — Native Android TV route confirmed

- Validated a throwaway Leanback APK on the target TCL Android 9 television: install,
  launch, 1920x1080 rendering, and D-pad input all worked. The vendor firmware requires
  its system `PackageInstallerRenew` path instead of normal `adb install`.
- Confirmed the target architecture as a native TV shell plus embedded Android System
  WebView. It removes the system-browser application dependency without bundling a full
  browser engine.
- Audited 26 generated student HTML assets. Required compatibility includes local
  images, SVG, one nested local iframe animation, formula rendering without CDN,
  `localStorage`, practice controls, and removal or rewriting of host `file://` links.
- Created #28 for the production client, deterministic `tv_content_bundle.v1`, ADB
  publishing adapter, offline cache, D-pad behavior, and optional later submission
  outbox. P0 remains read-only; canonical assets and student data stay on the runtime
  host.
- The browser-based `tv_display.py` implementation remained the supported compatibility
  path during migration and stays available as a fallback after #28 real-device P0
  acceptance. The ignored POC is not a release artifact.
- Implemented the tracked `clients/android-tv/` client and native host adapter. The APK
  has a fixed Leanback package, embedded WebView, controlled local origin, complete
  MathJax 3.2.2 TeX-to-SVG runtime, hash-verifying ZIP import, bounded cache, D-pad
  focus styling, and no Internet permission or student data.
- `tv_display.py` now builds deterministic offline bundles for Dashboard, ExplanationPage,
  and validated KnowledgeModule content, including recursive HTML, CSS `url(...)`,
  image, SVG, and local iframe dependencies. Native `show` pushes one ZIP, launches only
  the fixed client, and accepts only a fresh `display_ready` status; `status/stop` retain
  the cache. Browser mode remains compatible.
- Added a fixed administrator build/install path with normal ADB and explicit TCL
  `PackageInstallerRenew` fallback. The user excluded TV answer submission from scope.
- Real-device testing found the TCL television input Activity reclaims the foreground
  several seconds after any side-loaded Activity launch. The native client therefore uses
  an administrator-authorized, bounded full-screen display service; Back, `stop`, or
  configured expiry removes it. Native success now requires both fresh content status
  and stable foreground ownership, with one bounded relaunch for a transient takeover.
- The installer now always rebuilds the latest APK, passes the actual version code to
  the TCL installer, verifies the exact device version, replaces only an outdated fixed
  package when TCL cannot update it in place, and grants only the fixed package's
  display-overlay app-op. This closes the previous same-version false success.
- Version 0.2.3 passed real TCL Android 9 P0 acceptance at 1920x1080. Dashboard remained
  foreground beyond the firmware takeover threshold and exposed visible D-pad focus;
  ExplanationPage rendered its source crop, Minecraft styling, scrolling, local dynamic
  iframe, and subject visual; KnowledgeModule rendered six cards and D-pad navigation
  changed 1/6 to 2/6. Back removed the overlay and wrote `stopped`; host `stop` then
  returned `inactive`. Legacy WebView OKLCH incompatibility is handled by deterministic
  sRGB conversion in the projection compiler.

## Constraints

- Do not put all capabilities into one oversized skill.
- Do not make OCR the primary recognition path.
- Do not commit `.reference-projects/`.
- Do not commit API keys or generated `tmp/` artifacts.
