# Peter Zhou Local Data Schema

This skill uses schema-like Python validators instead of letting an LLM write durable JSON directly.

Public scripts:

- `scripts/workflow.py start|status|resume|list ... --json` is the normal Agent-facing orchestration interface. New starts accept `--agent-model-identity <agent:model>` (or private `PETER_ZHOU_AGENT_MODEL_IDENTITY`) to isolate model-owned cache entries; the value is a bounded safe identifier, not user content. It persists `workflow_run.v1` under `data/workflows/` and always returns `workflow_result.v1`. `metrics` returns the read-only `workflow_metrics_report.v1`.
- `scripts/data_doctor.py audit|storage|prune-cache --data-dir <dir> --json` reports reference/status/storage problems and previews safe reproducible-cache cleanup.
- `scripts/validate_record.py --kind <kind> <record.json>` validates a single record.
- `scripts/validate_record.py --kind source-document --previous-status <status> <record.json>` also validates a source status transition.
- `scripts/allocate_id.py --kind <kind> --store <store.json> [--subject <subject>]` allocates the next local id from an existing JSON list.
- `scripts/json_store.py append --kind <kind> --store <store.json> --record <record.json>` validates and atomically appends a record.
- `scripts/json_store.py update-source-status --store <store.json> --file-name <file> --status <status> --timestamp <iso-time>` updates source status with transition checks.
- `scripts/source_queue.py prepare --source-dir <dir> --data-dir <dir> --json` prepares source documents and emits source manifests for vision recognition.
- `scripts/runtime_config.py init --source-dir <dir> [--data-dir <dir>] --json` creates a private local runtime configuration. `init-ssh --ssh-target <user@host> --remote-dir <path> --cache-dir <dir>` configures the optional remote Windows adapter. `configure-home-control --timezone <iana> --daily-mastery-threshold <points> --service <key=PZ_RULE_ID>... --dlna-host <private-ip> [--ikuai-url <url> --ikuai-username <name> --ikuai-password-env <ENV_NAME> --ikuai-rule-binding <PZ_RULE_ID=acl_l7:tag_name>]` adds the optional validated `peter_zhou_home_control_config.v1` section. `configure-tv-display --host <private-ip> [--adb-port 5555 --adapter browser|native --session-seconds 1800]` independently adds `peter_zhou_tv_display_config.v1`; it stores no ADB key, package, activity, installer, URL, or command. Multiple logical services may share one bound physical rule. The iKuai block stores only the local API endpoint, Web username, credential environment-variable name, and pre-created rule binding. `show` resolves either source mode and preserves validated optional home control and television display; `refresh` scans sources without repeating paths. Runtime configuration contains no credentials.
- `scripts/tv_display.py build-bundle|probe|show|status|stop --config <runtime-config> --json` owns the optional television interface. It accepts only `dashboard/minecraft/index.html`, `explanation-pages/<subject>/explanation-*/index.html`, or a `rendered_and_validated` `knowledge-modules/<subject>/topic-*/courseware.html` under the configured data directory. Native mode builds `tv_content_bundle.v1`, recursively captures local HTML/CSS/image/SVG/iframe dependencies, substitutes the APK-local MathJax runtime, removes answer submission, publishes one ZIP to the fixed app inbox, and requires a fresh hash-verified client status for `display_verified`. Browser mode remains a bounded compatibility adapter. No command can write grading or mastery data.
- `scripts/learning_access.py evaluate --config <runtime-config> --at <offset-aware-iso-time> --json` derives `learning_access_decision.v1` from Dashboard `total_mastery_score` and `data/home-control/learning-access-state.json`. `plan` derives the same decision and preflights every iKuai binding without writes. `refresh --trigger keyword --adapter ikuai` is the only public production reconciliation command. Grading unlock-only runs only through the post-persistence workflow hook; no CLI accepts caller-supplied grading points. `reconcile --adapter fake --decision <json> --state-file <json>` remains a development-only deterministic seam.
- `scripts/home_control_observation.py compile --config <runtime-config> --input <batch.json>... --at <offset-aware-iso-time> --output <report.json> --json` validates private `home_control_observation_batch.v1` records and emits `home_control_observation_report.v1`. Direct router-log fields become `observed`, missing identity/endpoint evidence becomes `unknown`, unsupported Agent inference fields are rejected, and `rule_write_allowed` is always false.
- `scripts/ikuai_control.py probe --config <runtime-config> --json` authenticates to the configured local iKuai Web JSON API, reads `homepage/sysstat`, and emits a credential-free `ikuai_probe.v1`. It never enables router writes.
- `scripts/ikuai_control.py status --config <runtime-config> --json` reports only behavior-audit switches and rule counts as `ikuai_status.v1`; it omits traffic and rule contents.
- iKuai production reconciliation is internal to `learning_access.py`: it resolves each allowlisted binding by `func_name` plus `tag_name`, preflights all rules before writing, writes only mismatches, verifies by rereading, and rolls back prior writes on later failure. `ikuai_control.py` exposes only administrator `probe` and `status`; it accepts no caller-authored decision.
- `scripts/intake_recognition.py ingest --data-dir <dir> --recognition-result <json> --source-manifest <json> --now <iso-time> --json` persists a validated recognition result into the mistake bank.
- `scripts/intake_recognition.py review-report --data-dir <dir> --paper-id <paper_id> --json` derives a non-persisted mistake review report.
- `scripts/intake_recognition.py apply-review --data-dir <dir> --paper-id <paper_id> --updates <json> --confirm --now <iso-time> --json` applies user review updates and optionally confirms the source document.
- `scripts/intake_recognition.py repair-crops --data-dir <dir> --paper-id <paper_id> --updates <json> [--source-manifest <json>] --json` recrops existing wrong-question screenshots from script-owned normalized bbox updates.
- `scripts/visual_asset_repair.py audit --data-dir <dir> [--subject <subject>] --json` reports visual mistake records that lack printable `student-assets` images or formula backups.
- `scripts/visual_asset_repair.py apply --data-dir <dir> --source-manifest <json> --updates <json> --json` applies script-owned repairs to existing visual mistake records, including cropping safe `asset_regions`, copying prepared clean asset files, and updating `formula_latex`.
- `scripts/visual_asset_repair.py apply-print-review --data-dir <dir> --reviews <correction_printability_review.v1.json> --reviewed-at <iso-time> --json` persists Agent printability decisions and computes the student-visible payload fingerprint itself.
- `scripts/recognize_manifest.py build-prompt --source-manifest <json> --output <md> --json` creates the native-vision prompt for the running agent.
- `scripts/recognize_manifest.py select-result --data-dir <dir> --source-manifest <json> --native-result <json> [--fallback-result <json>] --json` selects one canonical RecognitionResult.
- `scripts/recognize_manifest.py doubao-fallback --source-manifest <json> --output <json> --json` calls Ark Doubao fallback using runtime environment credentials. It reads `ARK_API_KEY`, `ARK_BASE_URL`, and `ARK_MODEL` from the environment or private `~/.peter-zhou.env`; do not put secrets inside the skill package. The request uses `response_format=json_schema` by default to maximize standard JSON output, with a no-schema retry if the endpoint rejects that option.
- `scripts/explain_mistake.py build-prompt --data-dir <dir> --wrong-question-id <id> --output <md> --json` creates the crop-aware explanation prompt.
- `scripts/explain_mistake.py cache-artifact --data-dir <dir> --wrong-question-id <id> --candidate <json> --now <iso-time> --json` stores a structured ExplanationArtifact. If that wrong question already has an archived explanation, the script reuses it by default. Pass `--regenerate` only when the user explicitly asks to create a new explanation archive entry.
- `scripts/explain_mistake.py render-page --data-dir <dir> --subject <subject> --explanation-id <id> --json` renders a local HTML ExplanationPage and links it from the artifact.
- `scripts/correction_practice.py generate --data-dir <dir> --candidate <json> --now <iso-time> --max-wrong <n> --json` generates practice records, correction-paper metadata, and a printable student PDF.
- `scripts/correction_practice.py render-html --data-dir <dir> --correction-paper-id <id> --json` renders an electronic correction-paper HTML page that downloads an `AnswerSubmissionBundle` without embedding answers or solution notes.
- `scripts/correction_practice.py record-original-attempt --data-dir <dir> --wrong-question-id <id> --student-answer <text> --is-correct true|false --answered-at <iso-time> --json` records an original redo attempt.
- `scripts/correction_practice.py record-practice-attempt --data-dir <dir> --practice-question-id <id> --student-answer <text> --is-correct true|false --answered-at <iso-time> --json` records a generated-practice attempt and updates linked mistake counters.
- `scripts/correction_practice.py build-returned-prompt --data-dir <dir> --correction-paper-id <id> --returned-file <path> --output <md> --json` creates the returned answer-sheet vision prompt.
- `scripts/submission_intake.py import --data-dir <dir> --file <json> --json` validates a downloaded/submitted `AnswerSubmissionBundle` and stages it under `data/answer-submissions/inbox/`.
- `scripts/submission_intake.py prepare-grading` resolves canonical archived answers, confirms only normalized exact text, short terminal-punctuation variants, and strict pure-number/fraction rational equivalence as correct, and builds an Agent prompt containing unresolved items only. Percentages, units, variables, expressions, and other nonmatches remain unresolved. `merge-grading` combines Agent-reviewed unresolved grades with deterministic correct grades before `apply-grading`. Returned correction scans reuse source-manifest page images and a deterministic item-number map; they create no per-question crops or assets, omit normal blanks, report only visible defects/uncertainty, and do not attach the issued PDF during semantic grading.
- `scripts/submission_intake.py apply-grading --data-dir <dir> --submission-id <id> --grading-result <json> --json` validates an agent grading result, updates canonical attempts/counters, and moves the submission to `processed/`.
- `scripts/submission_intake.py normalize-scan ...` converts Agent-vision returned-paper extraction into the same `AnswerSubmissionBundle`.
- `scripts/submission_intake.py route-source ...` classifies a returned Peter Zhou correction paper away from normal school-paper intake.
- `scripts/submission_intake.py mark-failed ...` preserves the original submitted bundle under `failed/` with stable error and retry metadata.
- `scripts/learning_profile.py interview-prompt --json` prints the short first-use interview prompt and candidate shape.
- `scripts/learning_profile.py upsert --data-dir <dir> --candidate <json> --now <iso-time> --json` validates and writes the single local `LearningProfile` at `data/learning-profile.json`.
- `scripts/learning_profile.py show --data-dir <dir> --json` reads and validates the current local profile when present.
- `scripts/chat_dashboard.py --data-dir <dir> [--top-n 3] [--json]` computes a compact Agent-chat dashboard from the canonical overview and latest source queue. Markdown is the default output; `--json` exposes the same rendered `markdown` plus source counts and actions with stable `action_id`, optional `workflow_kind`, structured `execution`, and a natural-language `prompt` fallback.
- `scripts/ssh_source_sync.py refresh --ssh-target <runtime-user@host> --remote-dir <windows-path> --cache-dir <ignored-cache> --data-dir <dir> [--identity-file <private-key-path>] [--retry-failed] --json` is an optional adapter for a remote Windows source. A configured identity path forces non-interactive public-key-only authentication; otherwise standard SSH configuration or runtime `SSHPASS` applies. It delegates queue/manifests to `source_queue.py`, emits `peter_zhou_ssh_source_refresh.v1`, and never includes credentials, SSH targets, identity paths, or raw transport stderr in output.
- `scripts/runtime_snapshot.py pull --ssh-target <runtime-user@host> --remote-data-dir <absolute-path> [--snapshot-dir tmp/runtime-data-snapshot] [--dry-run] --json` optionally pulls runtime data into an isolated development snapshot. Its output schema is `runtime_data_snapshot.v1`; it has no push mode and refuses the repository production `data/` destination.
- `scripts/knowledge_learning.py audit-teachany-source --json` validates the vendored TeachAny source manifest, MIT license, original asset paths, copy mode, and sha256 hashes used by the deep courseware adaptation.
- `scripts/knowledge_learning.py build-context --data-dir <dir> --subject <subject> --system-topic <topic> --tag <tag> [--tag <tag> ...] [--wrong-question-id <id> ...] --json` builds and validates a system-level `KnowledgeModuleContext` from related wrong-question evidence. Use `--wrong-question-id` when the agent has curated the exact evidence set and tag matching would be too broad.
- `scripts/knowledge_learning.py render-page --data-dir <dir> --context <context.json> --json` renders a deep KnowledgeModule HTML page from a validated context.
- `scripts/knowledge_overview.py knowledge-page --data-dir <dir> --subject <subject> --tag <tag> [--refresh] --json` generates or reuses an archived KnowledgePage.
- `scripts/knowledge_overview.py overview --data-dir <dir> --top-n <n> --json` computes an on-demand progress and mastery overview.
- `scripts/doctor.py --json` checks local runtime capabilities without installing dependencies.
- `scripts/smoke_test.py --json` runs a deterministic local workflow smoke test without real student data or model calls.

Supported subjects:

- `math`
- `physics`
- `chemistry`
- `english`
- `chinese`
- `history`
- `politics`
- `biology`
- `geography`
- `unknown`

## Record Kinds

Source manifests emitted by `source_queue.py prepare` are workflow inputs rather than durable records. For PDFs they include:

- `document_image_path` / `document_image_ref`: one stitched whole-paper PNG for the model to inspect first.
- `pages[]`: individual page PNGs for close reading and crop-region page references.

`agent_chat_item_grading.v1` is a transient Agent output used only by the combined Agent-chat resume path. It contains `task_id`, `is_correct`, `grading_notes`, `confidence`, and `needs_review`. Scripts bind it to the deterministic submission id, normalize it to `answer_grading_result.v1`, and apply it through the existing submission intake; the compact object is not a new durable learning record.

`recognition-result.wrong_questions[].crop_regions[]` must include normalized crop coordinates so scripts can create accurate durable screenshots:

- `image_ref`: `document` when the bbox is relative to the whole-paper image, or `page` when relative to an individual page image.
- `page_number`: the logical source page number for review and cross-page stitching.
- `bbox`: `{ "x": 0-1000, "y": 0-1000, "width": 1-1000, "height": 1-1000 }`, normalized to the referenced image.
- `crop_policy`: optional crop behavior. Use `auto_expand` for normal wrong-question screenshots so the script treats the bbox as a rough anchor and expands to nearby visible content. Use `exact_bbox` only when a tight crop is intentional.
- `description`: a human-readable region description for review/debugging.

The fallback model request attaches the whole-paper image first for document-level reasoning and then the individual page images for close reading and crop coordinates. Prefer `image_ref=page` for crop regions because page images produce more accurate normalized coordinates. The model does not need pixel-perfect coordinates: for `auto_expand` crops, ingestion expands the rough bbox using image content detection before saving the audit screenshot. If a wrong question depends on a visually separate diagram, table, chart, graph, map, circuit, or labeled illustration, return additional crop regions for those visual areas; ingestion stitches all crop regions for one wrong question into one durable screenshot. If the screenshot is incomplete or too loose during review, update only the normalized `crop_regions` through `intake_recognition.py repair-crops`; do not hand-edit durable mistake-bank JSON.

Recognition should preserve `student_answer` and `correct_answer` in the natural answer format. When `correct_answer` comes from teacher correction, state that in `simple_mistake_analysis`; when teacher correction is unclear or conflicts with a reliable derivation, lower `confidence` and include review wording such as `正确答案来源：题面推导；批改字迹需复核`. `context_text` stores the full passage, dialogue, shared instructions, experiment setup, or other preceding source text needed to answer the question; use an empty string only when the question is self-contained. For any reading-comprehension question, including Chinese and English, do not store only the subquestion: put the original reading passage or a sufficient passage excerpt in `context_text`, and keep the subquestion plus choices in `original_question`. If the question explicitly asks the student to combine the answer with "本文", "文章", "全文", "选文", or a passage, a short summary is not enough; store the passage itself or a sufficient original excerpt. `question_kind` is `text` for pure text questions and `visual` when the question requires a diagram, table, chart, graph, map, circuit, geometry figure, or labeled illustration. `original_question` should be a clean student-facing reconstruction in the paper's original language; it must not include the source paper's visible question number/section label, student handwriting, teacher correction marks, or helper text such as `参考信息：...`. For visual questions, keep the full printed stem in `original_question` and put reusable visual information into `student_facing_assets[]`.

Printed emphasis that changes the task is stored structurally in `text_marks[]`, not inferred later from prose. Each item is `{ "field": "context_text|original_question", "text": "...", "occurrence": 1, "style": "dot|underline|wavy_underline" }`. `occurrence` is one-based within the named field, so repeated option words can be marked independently. Questions that say 加点、着重号、画线、横线 or 波浪线 but omit the required marks receive `missing_text_marks` in the intake review and cannot pass correction-paper printability review. PDF output renders dots below marked characters and a printable underline fallback for straight/wavy lines; electronic HTML uses native dot, straight-underline, and wavy-underline styles.

The `review_report` returned by intake and regenerated by `review-report` is the normal next step after recognition intake. It naturally sorts question labels, includes `confidence`, `needs_review`, and `review_reasons`, and asks the agent to show the report to the user for audit. `needs_review` is derived from low confidence, missing answers, or ambiguity markers; it is not a durable field on `RawMistakeRecord`.

`crop_image_ref` and `recognition-result.wrong_questions[].crop_regions[]` are audit/explanation evidence and may include student answers or teacher corrections. They must not be printed on correction papers. Printable visual assets use this priority:

1. Safe true-image crop: if a visual question has a clean printed figure/table/chart region with no student answer, handwriting, or teacher mark, recognition may return `student_facing_assets[].asset_regions[]`; ingestion crops those regions into `student-assets/<paper_id>__<wrong_question_id>__asset-001.png` and persists that as `student_facing_assets[].asset_ref`.
2. Controlled redraw: if no safe true-image crop exists for a geometry-style figure, use a reviewed `diagram_spec`/SVG redraw workflow to create a student-facing asset.

Do not use generated-image replication as a canonical printable asset. If neither safe crop nor controlled redraw is available, leave out `asset_regions`, reconstruct the visual data in `student_facing_assets[].content`, and lower confidence or mark the record for review.

JSON is stored as UTF-8 and may preserve natural symbols such as `△`, `∠`, `≅`, `⊥`, `㎡`, and `°` directly in `original_question`, `student_answer`, and `correct_answer`. For complex formulas, roots, fractions, equations, geometry relations, or units that need stable rendering later, add `formula_latex[]` entries with `{ "text": "...", "latex": "..." }`. Asset entries may also include optional `latex` for table/diagram expressions. Use Chinese for `simple_mistake_analysis`, `solution_outline`, `knowledge_tags[].tag`, and crop-region descriptions so the persisted lightweight analysis is immediately student-facing.

Correction PDFs size answer areas by question type. The renderer infers compact `choice` or `short` blank space for simple items and larger `work` areas for calculation, proof, explanation, and visual-data items. Generated candidates may provide `answer_space_kind` as `choice`, `short`, `work`, or `extended` only when the default inference would be wrong. Student papers print the correction paper's own question number followed directly by the question content; they do not print source names, source page numbers, wrong-question ids, linked ids, or knowledge-tag metadata. Short multiple-choice options render inline with spacing; longer option groups render with A/B/C/D on separate lines. The PDF renderer also beautifies common math notation at render time: `^`/`^{}` superscripts, `_`/`_{}` subscripts, `\sqrt{}` radicals, `\frac{}{}` compact fractions, and common operators such as `<=`, `>=`, and `\times`.

Every original wrong question selected for a new correction paper requires a current `print_review`. The Agent returns `correction_printability_review.v1` with one `approved` or `rejected` decision per requested wrong-question id. Scripts store `status`, `reviewed_by=agent_native_vision`, `reviewed_at`, `issue_types`, `review_notes`, and `payload_sha256` on the `RawMistakeRecord`. The hash covers question kind, context, clean stem, `text_marks`, answer/solution basis, formula data, student-facing asset metadata, asset refs, and referenced file bytes. `correction_practice.py generate` refuses missing or stale reviews; current rejections are skipped during selection. Raw mistake crops may be used as private comparison evidence during review but never enter the student paper.

Electronic correction-paper HTML uses the same cleaned question rendering and safe `student_facing_assets[]` policy as printable PDFs, but replaces blank answer space with text areas, browser `localStorage` drafts, and a final downloaded `AnswerSubmissionBundle` with `submission_source=correction_paper_html`. The page must not embed `expected_answer`, `solution_notes`, durable wrong-question crops, or raw correct-answer fields; `submission_intake.py prepare-grading` resolves those answers from canonical records after submission.

`submission_intake.py apply-grading` returns a script-owned `grading_summary`. Each item contains `is_correct`, feedback, and `mastery_changes[]` with `before`, `after`, `points_awarded`, `currently_mastered`, and `needs_repeat_correction`. Original redo and linked similar-practice success each award `1.0`; Agents must relay these values rather than recomputing score text. Current mastery requires `mastery_score >= 1.0` and no failed latest original redo. The normal correction-paper workflow may omit `--candidate`: after selection and printability review it requests `correction_practice_candidate.v1`, validates that every repeated original has linked transfer coverage, then persists practice records and renders the paper.

Returned correction-paper vision uses `returned_scan_answers.v1` as a transient Agent result. Its `items[]` contains only visibly answered original or stored-practice targets; an empty `student_answer` is invalid. Optional `unanswered_item_reviews[]` records `question_number`, `subject`, linked id, `question_status` (`answerable`, `defective`, or `unclear`), concrete `issue_types`, Chinese `review_notes`, and confidence. For every unanswered original with non-empty expected `text_marks`, a review is mandatory and includes one exact `text_mark_checks[]` item per expected target plus `visibility=visible|missing|unclear`. Missing targets require `question_status=defective` with `missing_text_marks`; unclear targets require `question_status=unclear` with `unclear_text_marks`. Scripts compare these checks with canonical targets before accepting the scan result. Reviews are stored as workflow artifacts and never update mastery counters.

- `source-document`: one original input file, keyed by `file_name`; statuses are `new`, `processing`, `processed`, `confirmed`, and `failed`.
- `recognition-result`: one structured vision result for an input file; includes paper metadata, model metadata, and recognized wrong-question candidates.
- `raw-mistake`: canonical mistake-bank entry; always includes explicit `is_wrong` so audit records can be kept without affecting stats.
- `practice-question`: generated non-original practice question; belongs to one subject and links to one or more same-subject original wrong questions.
- `correction-paper`: printable correction paper metadata; may cross subjects and must not contain answers.
- `explanation-artifact`: generated explanation for one original wrong question; links to the same-subject wrong-question id.
- `knowledge-module-context`: system-topic learning context for deeper TeachAny-style knowledge modules; it is broader than one wrong-question tag and is generated from multiple mistake-bank signals when available.
- `answer-submission-bundle`: submitted answers from explanation HTML, knowledge-module HTML, electronic correction-paper HTML, returned correction-paper scans, or Agent-chat review. It is a transient inbox/processed/failed artifact, not the canonical attempt store.
- `answer-grading-result`: structured agent grading output for one `AnswerSubmissionBundle`. It is applied through `submission_intake.py apply-grading`, not edited into durable stores by the model.
- `answer-attempt`: local answer record for either an original wrong question or a practice question.
- `learning-profile`: single-user local learning profile; no `student_id` is used.
- `workflow-run`: resumable operational status and refs only. It is not a learning-session or aggregate-progress record.

## Workflow Status

Statuses are `prepared`, `running`, `waiting_for_agent`,
`waiting_for_user_review`, `validating`, `completed`, and `failed`. Completed runs
are terminal and reused by fingerprint; `--refresh` allocates a new run. Agent waits
resume only with the exact schema named by `next_action`. Answer evidence refs make
grading exactly-once even if a process is retried after a partial failure.

`LearningProfile` lives at `data/learning-profile.json`. Initialize it only after a short first-use interview and write it through `learning_profile.py upsert`; never add `student_id` or multiple profile records. The profile is optional for recognition, but explanation, correction-practice, knowledge-learning, and overview workflows should read it when present to tune wording, difficulty, and subject focus.

## Id Rules

- Wrong question ids: `<subject>-0001`, for example `math-0001`.
- Practice question ids: `practice-<subject>-0001`, for example `practice-math-0001`.
- Explanation ids: `explanation-<subject>-0001`, for example `explanation-math-0001`.
- Correction paper ids: `correction-paper-0001`.
- Attempt ids: `attempt-0001`.

Ids may use `unknown`, such as `unknown-0001`, when the subject cannot be confidently mapped yet. Prefer a concrete subject once recognized or reviewed.

## Status Transitions

- `new` -> `processing` or `failed`
- `processing` -> `processed` or `failed`
- `processed` -> `confirmed`
- `failed` -> `processing`
- Repeating the current status is allowed for idempotent script retries.

`confirmed` is terminal.

## Explanation Sections

Every `ExplanationArtifact.sections` object must include:

- `question_restatement`
- `student_mistake`
- `root_cause`
- `visual_explanation`
- `step_by_step_solution`
- `wrong_vs_right_comparison`
- `method_card`
- `common_traps`
- `follow_up_practice_plan`

Every detailed `ExplanationArtifact` must also include `teaching_illustrations`.
Default one-question explanations include one Xiaohei plan:

- `root_cause_portrait`, linked to `root_cause`

Every detailed `ExplanationArtifact` should include `student_reasoning_reconstruction` for the root-cause stage. It reconstructs the student's likely wrong solving path rather than only naming the final error:

- `likely_steps[]`: probable student steps before writing the wrong answer
- `misapplied_rule`: mistaken rule, shortcut, memory, or reading strategy
- `why_it_looked_reasonable`: why that path may have felt plausible to the student
- `missing_check`: the concrete check that would have caught the mistake

Every detailed `ExplanationArtifact` must include a complete `core_concept_analysis` before root-cause teaching. It helps the student stand in the examiner's position before solving the specific item:

The validator still accepts a completely absent object when reading historical archived artifacts. New generation fills it before validation; a present but incomplete object is always rejected.

- `core_knowledge_point`: the single core knowledge point being tested
- `first_principle`: the invariant or first principle behind that point, phrased so it still works across problem variants
- `examiner_intent`: what the question setter is trying to distinguish or diagnose
- `why_this_question_tests_it`: why this item exposes that knowledge point
- `invariant_across_variants`: how to recognize the same underlying idea when numbers, symbols, diagrams, or wording change
- `extension_to_this_question`: how the core point becomes the concrete steps in this question

### Explanation generation boundary

New Agent runs return the transient `explanation_draft.v2`, not the durable
`ExplanationArtifact` shape. The workflow attaches the crop image directly and
provides a script-projected `explanation_evidence.v1` containing only the question,
student/correct answers, lightweight analysis, formulas, student-facing assets,
knowledge tags, and confidence.

The compact draft contains `summary`, `visual_evidence`, `core_concept_analysis`,
`student_reasoning_reconstruction`, `root_cause`, `solution_summary`,
`trap_analysis`, `teaching_sequence`, `interactive_checks`,
`transfer_practice_questions`, `dynamic_visual_plan`, `xiaohei_comic`, and `model`.
`cache-artifact` maps those fields into the stable nine-section archive, creates the
default `root_cause_portrait`, and initializes script-owned `generated_assets`,
`optional_generation_tasks`, `video_recommendations`, and `html_ref`. Historical
full-shape candidates remain accepted only for compatibility.

Each teaching illustration item includes:

- `purpose`: one of `root_cause_portrait`, `concept_anchor`, `solution_path`, `trap_guardrail`
- `linked_section`: one of the required explanation section keys
- `style`: currently `xiaohei`
- `structure_type`
- `core_idea`
- `prompt`
- `alt_text`
- `image_ref`: string or `null`
- `needs_review`: boolean

The default `root_cause_portrait` should be an original Xiaohei 16:9 multi-panel comic/storyboard. The comic itself carries the diagnostic content through several Xiaohei actions, short Chinese labels generated inside the image, and arrows/paths; the HTML page should not add a separate explanatory caption beside it. Do not use blank label boxes plus later local text overlay as the default asset path.

`video_recommendations` is empty by default. If a user explicitly asks for videos and an artifact stores a non-empty recommendation, each item must include `title`, `url`, `source`, `reason`, `retrieved_at`, and `verification_note`.

Every detailed `ExplanationArtifact` includes low-cost TeachAny-style teaching structure:

- `teaching_sequence[]`: step-by-step scaffolding for dynamic-demo generation or text fallback. Each step includes `step_id`, `title`, `goal`, `teacher_explanation`, `student_action`, and `reveal`. When a generated dynamic visual exists, the HTML renderer should not show this as a second long explanation.
- `interactive_checks[]`: local concept checks. Each check includes `check_id`, `check_kind`, `question`, `expected_answer`, and `feedback`.
- `transfer_practice_questions[]`: 2-3 concrete 举一反三 questions for the page's `练一下` flashcard. These are new tasks with `question`, `expected_answer`, `solution_notes`, and `difficulty_tier`; they must not be meta-questions about the original mistake.
- `dynamic_visual_plan`: an object or `null`. It records the plan for staged geometry/physics/process visualization, with `visual_kind`, `summary`, `steps[]`, `status`, and `confirmation_required=true`. It does not generate animation assets by itself.

Every `ExplanationArtifact` includes `generated_assets`, a script-owned archive index for generated materials attached to that explanation. Empty arrays are valid before page or media generation. Asset entries include:

- `asset_kind`: one of `html_page`, `teaching_illustration`, `dynamic_visual`, `subject_diagram`
- `asset_ref`: local relative path or durable reference
- `status`: one of `planned`, `generated`, `failed`

`render-page` records the generated local HTML page as a `generated_assets[]` entry and updates `html_ref`. Future image, diagram, and dynamic-visual generators should append their own generated asset entries rather than replacing the explanation artifact.

`render-page` deterministically projects `explanation_student_view.v1` instead of displaying every archive field. Its four stages are `看原题`, `找错因`, `搭正解`, and `练一下`: clean source text and student answer before an expandable crop; examiner-perspective concept and reconstructed wrong path; one full-width Xiaohei comic; one canonical answer plus a real dynamic asset or 2-4 concise steps; then trap logic and archived transfer practice. Missing subject/dynamic assets are omitted rather than represented by process placeholders. On mobile every block becomes one ordered column.

Explanation-page practice downloads only answered items and never embeds `expected_answer` or `solution_notes`. The page and `submission_intake.py` preserve an explicit inline key when one exists; otherwise both derive `transfer-NNNN` or `check-NNNN` from archive order. `prepare-grading` may therefore script-confirm exact archived answers without an Agent call. Nonmatches and unsupported answer forms still route to Agent review. `apply-grading` archives the processed submission and awards the normal linked similar-practice `1.0` exactly once.

HTML pages should render `formula_latex[]` entries as LaTeX with MathJax enhancement and a local formatted fallback, so formulas remain readable if the page is opened offline. The local prose renderer also supports common inline notation such as superscripts/subscripts, `\frac{}`, `\pm`, `\le`, `\ge`, `\neq`, and `\times`.

Every `ExplanationArtifact` also includes `optional_generation_tasks`, a natural reminder list for high-cost actions that should not run automatically. Empty arrays are valid. Default Xiaohei comic generation is not optional; it should be generated and attached before final HTML rendering when image generation is available. Entries include:

- `task_kind`: one of `dynamic_visual`, `subject_diagram`, `knowledge_page`, `video_search`
- `asset_kind`: the generated asset kind that would be created
- `label`
- `reason`
- `status`: one of `suggested`, `confirmed`, `generated`, `skipped`, `failed`
- `confirmation_required`: always `true`

Do not use vague labels like "complete enhanced version". The default explanation is already complete; optional tasks only describe concrete high-cost material generation.

## Knowledge Page Archive

Knowledge pages are user-confirmed or explicitly requested artifacts. The overview may recommend them, but the script generates them only when `knowledge-page` is called.

`data/knowledge-pages/index.json` archives generated pages. Each entry includes:

- `subject`
- `tag`
- `normalized_tag`
- `html_ref`
- `generated_at`
- `source_wrong_question_ids`
- `status`

`knowledge_overview.py overview` returns `knowledge_page_recommendations[]` from weak tags. A recommendation with `status="recommended"` needs user confirmation before generation. A recommendation with `status="archived"` should reuse the stored `html_ref`.

## Knowledge Module Context

`KnowledgeModuleContext` archives the evidence and generated `LessonBlueprint` for one coherent system-learning unit. It is separate from the lightweight `KnowledgePage` renderer and from one-question `ExplanationArtifact` pages.

For graph-backed courseware, first prepare:

- `knowledge_subgraph_selection.v1` with selected nodes, edges, `learning_units[]`, inclusion reasons, and graph version;
- `knowledge_practice_selection.v1` with three verified answer-hidden tasks and a separate grading key;
- `graph_teaching_draft.v1`, generated by the running agent from one selected learning unit.

The selected topic package has one of two explicit origins:

- `packaged_reviewed`: shipped under `references/knowledge-graph/overlays/` and version-controlled with the Skill;
- `agent_generated` with `verification_status=agent_verified`: archived under `data/knowledge-assets/topics/<topic>/package.json` only by `knowledge_graph.py archive-agent-topic`.

Agent archives also require `generated_by`, `generated_at`, `base_graph_version`, non-empty `source_refs`, `content_hash`, and a passing `validation_report`. Package resolution always prefers `packaged_reviewed`; the runtime archive remains separately identifiable. Exactly three verified exercises cover `prerequisite`, `core`, and `transfer`. This requirement is independent of source evidence: one eligible wrong question is sufficient.

Build it with:

```bash
python skills/peter-zhou/scripts/knowledge_learning.py build-context \
  --data-dir data \
  --subject math \
  --system-topic "指数方程中的幂等于 1 与分类讨论" \
  --wrong-question-id math-0013 \
  --knowledge-selection data/knowledge-graph/selections/complete-square-deep-learning.json \
  --knowledge-practice data/knowledge-graph/practice-selections/complete-square.json \
  --teaching-draft data/knowledge-graph/teaching-drafts/complete-square-core.json \
  --json
```

The build script writes `data/knowledge-modules/<subject>/<normalized_topic>/context.json` and validates it as `knowledge-module-context`. Render the archival continuous page with:

```bash
python skills/peter-zhou/scripts/knowledge_learning.py render-page \
  --data-dir data \
  --context data/knowledge-modules/math/topic-.../context.json \
  --json
```

The continuous renderer writes `data/knowledge-modules/<subject>/<normalized_topic>/index.html` plus `metadata.json`.

Render the default graph lesson with:

```bash
python skills/peter-zhou/scripts/knowledge_learning.py render-courseware \
  --data-dir data \
  --context data/knowledge-modules/math/topic-.../context.json \
  --json
```

The renderer writes `courseware.html` and `courseware-metadata.json`. Metadata records the blueprint schema, topic id, graph version, active learning-unit id, and teaching-translation source. A direct render has `status="rendered"`. The single-command `build-courseware` path promotes it to `status="rendered_and_validated"` only after semantic validation passes and stores `passed_checks`; only that promoted state is discoverable by the Dashboard. Validate it with:

```bash
python skills/peter-zhou/scripts/knowledge_learning.py validate-courseware \
  --data-dir data \
  --html data/knowledge-modules/math/topic-.../courseware.html \
  --json
```

Generate and attach Xiaohei images with script-owned persistence:

```bash
python skills/peter-zhou/scripts/knowledge_learning.py build-xiaohei-prompt \
  --data-dir data \
  --context data/knowledge-modules/math/topic-.../context.json \
  --purpose concept_anchor \
  --output data/knowledge-modules/math/topic-.../assets/concept_anchor_prompt.txt \
  --json

python skills/peter-zhou/scripts/knowledge_learning.py attach-xiaohei-image \
  --data-dir data \
  --context data/knowledge-modules/math/topic-.../context.json \
  --purpose concept_anchor \
  --image-ref knowledge-modules/math/topic-.../assets/concept_anchor.png \
  --json
```

Valid purposes are `concept_anchor`, `solution_path`, and `trap_guardrail`. After attaching one or more images, run `render-page` again so the HTML uses the real assets instead of only showing the shot-list prompt.

`graph_teaching_draft.v1` requires:

- matching topic id, graph version, and one selected `learning_unit_id`;
- `generated_by=agent-native-model`;
- one concise entry and exactly three mechanism cards;
- graph node refs on every mechanism card;
- core sentence, friendly explanation, analogy, worked example, misconception, and student check;
- one semantic animation spec per mechanism with three to six steps and `autoplay=false`;
- one summary checklist.

The script assembles `graph_lesson_blueprint.v1` with exactly six roles: `entry`, three `mechanism`, `practice`, and `summary`. Its content-source policy targets 55% graph/verified exercises, 25% current-model translation, 15% mistake evidence, and 5% fixed template copy. Previously frozen Agent prose is capped at 5% and cannot ground factual claims.

The courseware quality gate requires node traceability, submit-gated practice answers, exactly three purposeful animations, default-paused controls, cumulative step history, desktop/mobile layout safety, and absence of reference-project process markers. Each task renders separate `提交答案` and `显示答案` controls. The latter is disabled until that task has a non-empty submitted answer; submitting locks the field but does not reveal the grading key automatically.

The context is an archiveable generation input, not a learning-session record. It should be reused for page generation unless the user asks to refresh or the underlying topic scope changes.

## Fixtures

Executable fixture examples live under:

- `references/fixtures/valid/`
- `references/fixtures/invalid/`

Run `python3 -m unittest tests.test_schema_fixtures` after changing fixtures or validators.
