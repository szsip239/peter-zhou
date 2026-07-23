# Workflows

## Start Work

1. Read `AGENTS.md`.
2. Read `docs/agents/PROJECT_MEMORY.md`, `DECISIONS.md`, `GOTCHAS.md`, `WORKFLOWS.md`, `TASK_HANDOFF.md`, and `REFERENCE_ADAPTATION.md`.
3. Check `git status --short --branch`.
4. Keep `.reference-projects/` as read-only reference material unless the user explicitly asks to refresh it.

## First Install

1. Install Peter Zhou as a pure skill package by copying/installing `skills/peter-zhou/`; do not require npm for the current agent-driven workflow.
2. Ask for the local top-level source directory and run `skills/peter-zhou/scripts/runtime_config.py init --source-dir <dir> --json`. Do not infer a host-specific path. Use `init-ssh` only after the user explicitly chooses the optional remote Windows mode.
3. Run `skills/peter-zhou/scripts/doctor.py --json` for read-only capability checks. It must not auto-install dependencies.
4. Run `skills/peter-zhou/scripts/smoke_test.py --json` to verify the deterministic local workflow without real student data or model calls.
5. If the user starts explanation, correction-practice, knowledge-learning, or overview personalization and no `data/learning-profile.json` exists, run `skills/peter-zhou/scripts/learning_profile.py interview-prompt --json`, ask the short first-use questions, then persist the structured candidate with `learning_profile.py upsert`.
6. Do not introduce npm packaging unless a future requirement needs a long-running local service, cross-shell executable distribution, or non-agent entry point.

## Runtime Data Ownership

1. One configured runtime data directory is the only authoritative student-data store. GitHub and development clones own code, not production learning data.
2. Never perform bidirectional data synchronization or push a development copy back to a runtime host.
3. When production-shaped data is needed for development, optionally run `runtime_snapshot.py pull` into ignored `tmp/runtime-data-snapshot/`, then pass that path explicitly as `--data-dir` to read/debug commands.
4. The pull uses an incoming directory and swaps only after rsync succeeds. It must refuse the repository `data/` path. Run it only when no runtime workflow is actively mutating data; the current single-runtime model intentionally adds no cross-process or distributed lock.
5. Do not schedule automatic pulls or backups. Code deployment must preserve ignored runtime data unchanged.

## Planning Product Work

1. Use `to-issues` for PRDs, product plans, or independent follow-up work.
2. Keep issues vertical: each issue should produce one usable slice of the skill.
3. Prefer schema-first work before ingestion or generation logic.
4. During grill-with-docs sessions, update shared memory as decisions crystallize, but batch commits until the full grill session is complete unless the user asks for an immediate commit.

## Implementing Skill Work

1. Keep the top-level navigator skill short.
2. Put capability-specific instructions in subskills.
3. Add focused validation samples when behavior can be tested locally.
4. Run the smallest credible verification after edits.

## Running Agent Workflows

1. Use `skills/peter-zhou/scripts/workflow.py start/status/resume/list` for the normal path. Use the read-only `metrics` command for performance diagnosis. Lower-level CLIs remain diagnostic and repair adapters.
2. Read only the returned `workflow_result.v1.next_action`. The Agent performs the named vision, grading, teaching, or image task and returns exactly the required schema.
3. Reuse an existing run with the same fingerprint. Use `--refresh` only when the user explicitly requests regeneration or replacement.
4. Workflow manifests under `data/workflows/` contain operational refs and statuses only. Do not add learning-session, aggregate-progress, or hidden-answer content to them.
5. Use `doctor.py --workflow <kind> --json` before a workflow-specific capability check.
6. Use `data_doctor.py audit` for dangling refs, invalid published assets, visual questions without safe assets, and resumable/failed runs. Use `storage` to separate canonical bytes from caches. `prune-cache` is dry-run unless `--apply` is explicit.
7. `workflow.py metrics --data-dir <dir> --json` aggregates fixed operational fields only: durations, task/wait counts, prompt/image bytes, external adapters, and cache outcomes. Never put question text, answers, student content, or paths in `performance_metrics`.
8. Let scripts build the Agent task packet. Correction-practice generation uses a bounded wrong-question projection; grading sends submitted answers once and deduplicates canonical grading targets. Do not replace these prompts with full durable records.
9. Workflow IDs contain the fingerprint prefix. Normal idempotent lookup reads the deterministic run path directly; do not restore a scan over every workflow file.

## Ingesting Source Papers

1. Run `skills/peter-zhou/scripts/runtime_config.py refresh --json` to scan the configured local source directory's top level. Use `source_queue.py prepare` only for explicit diagnostics or repair.
2. Accept `.pdf`, `.png`, `.jpg`, and `.jpeg` files only.
3. Create or update `SourceDocument` entries before model recognition starts.
4. Sort pending documents by `paper_date`, then `file_name`.
5. Render each PDF to ordered PNG page images and keep those intermediate page images for debugging/cache.
6. Build a source manifest under `data/source-manifests/` that maps each PDF to its rendered page images or each standalone image to itself.
7. Start one `workflow.py start --kind paper_recognition_batch` command with every prepared manifest supplied as a repeated `--source-manifest <manifest>` argument. Use `paper_recognition` only for one explicit paper or diagnostics.
8. Follow the batch's returned `next_action`. It exposes exactly one paper's manifest/images at a time and advances to the next paper after each resume; do not manually assemble a combined multi-paper vision prompt.
9. If the agent determines from the visible title/layout and printed id that the source is a returned Peter Zhou correction paper, return `source_route_result.v1`; do not depend on the source file name. The workflow builds returned-scan extraction, uses printed page numbers rather than render order, normalizes only non-blank answers, stores `unanswered_item_reviews` for stem/diagram quality findings, and routes valid answers to grading.
10. Native Agent vision remains primary. The workflow calls Doubao only after structural/technical native failure.
11. The workflow selects one canonical result and ingests it; do not create duplicate native/fallback mistake sets.
12. Have the model return a structured `RecognitionResult`; do not let the model directly edit durable JSON files.
13. Present the batch summary after intake and keep every child workflow's review-report ref available for user审核.
14. Keep the intermediate recognition result under `data/recognition-runs/<paper_id>/recognition-result.json` for debugging.
15. Mark failed source documents as `failed` with error details, continue processing remaining files, and report completed/failed/needs-review child refs. Restarting the same batch resumes its unfinished child without repeating completed model calls; use `--refresh` only for an explicit rerun. Successful returned-scan grading marks the source and manifest `processed` and the correction paper `answered`.
16. Immediately present the returned review report as the next skill step for user审核. Regenerate it with `intake_recognition.py review-report` when needed, apply user corrections with `intake_recognition.py apply-review`, and repair bad crop coordinates with `intake_recognition.py repair-crops`.

### Optional Windows SSH Source Contract

- `ssh_source_sync.py` is optional and never used by a normal single-machine installation. Authentication comes from standard SSH configuration or runtime `SSHPASS`; Peter Zhou never reads a credential file.
- The adapter inventories supported top-level files over SSH, compares by file name with `data/source-documents.json`, and downloads only files that still need preparation into an ignored caller-selected cache.
- `processed` and `confirmed` files are not downloaded. `failed` files are skipped unless `--retry-failed` is explicit. Existing cached pending files may be prepared without downloading again.
- The adapter calls the existing source queue, so PDF rendering, document/page images, manifests, per-file rendering failures, and retry counters keep one implementation.
- A no-pending refresh is successful and returns `downloaded=0`, `manifest_count=0`. Transport/download failures are reported structurally and do not expose credentials.
- After refresh, rerun `chat_dashboard.py`; `pending_intake_count`, `pending_review_count`, and `failed_source_count` come from canonical source-document statuses.

## Maintaining JSON Data

1. Treat scripts as the only writer for durable JSON files under `data/`.
2. Use LLMs to produce structured candidate data, explanations, grading notes, or review material, not to hand-edit long-lived JSON.
3. Validate model output with `skills/peter-zhou/scripts/validate_record.py` before persistence.
4. Allocate ids with `skills/peter-zhou/scripts/allocate_id.py`.
5. Write list-style JSON records and source-document status updates with `skills/peter-zhou/scripts/json_store.py`.
6. Let scripts own source-document status transitions, correction counters, mastery counters, and array append operations.
7. Keep intermediate model artifacts separate from canonical business JSON.
8. For existing visual-question records, use `skills/peter-zhou/scripts/visual_asset_repair.py audit` before correction-paper generation when crop safety is uncertain, then `visual_asset_repair.py apply` to add safe `student-assets` and `formula_latex` through script-owned JSON writes. Prefer safe true-image crops. If a clean crop is impossible for a geometry-style figure, use a reviewed `diagram_spec`/SVG redraw; do not use generated-image replication as a canonical asset. Explanation HTML should use `formula_latex` as the canonical LaTeX source and render it through MathJax with local fallback.

## First-Use Interview

1. Check `skills/peter-zhou/scripts/learning_profile.py show --data-dir <dir> --json` before personalized explanation, practice generation, knowledge learning, or overview flows.
2. If `LearningProfile` does not exist, run `learning_profile.py interview-prompt --json` and ask a short first-use interview.
3. Collect only useful fields: learner display name or alias, grade/stage, current term if known, explanation preference, difficulty preference, and goals or weak subjects if the user wants to provide them.
4. Do not create student ids or multi-user records.
5. Write the profile through `learning_profile.py upsert --data-dir <dir> --candidate <json> --now <iso-time> --json`.
6. Do not block paper recognition if the profile is missing.

## Generating Explanations

1. Start `workflow.py start --kind mistake_explanation --wrong-question-id <id>`. A validated archived page is reused without an Agent call.
2. Load the source `RawMistakeRecord` and its `crop_image_ref`.
3. Build the prompt with `skills/peter-zhou/scripts/explain_mistake.py build-prompt`.
4. Have the agent re-interpret the visual crop and compare it with recognition-time lightweight analysis.
5. Generate structured explanation content: problem anchor, ABT, visual/raw consistency check, core concept analysis, question restatement, student mistake, root cause, student reasoning reconstruction, visual explanation, step-by-step solution, wrong-vs-right comparison, method card, common traps, ConcepTest, and follow-up practice plan.
6. Generate low-cost TeachAny-style structure by default: `teaching_sequence[]`, `interactive_checks[]`, and `dynamic_visual_plan` when staged visual teaching would help.
7. Generate the default teaching-illustration plan: `root_cause_portrait` plus `trap_guardrail`; add `concept_anchor` or `solution_path` when the concept or visual process needs it. If image generation is unavailable, persist the shot list and prompts rather than blocking the explanation.
8. Add `optional_generation_tasks` only for concrete high-cost follow-ups such as extra dynamic visuals, subject diagram generation/redraw, KnowledgePage generation, or video search. Default Xiaohei comic generation is part of the detailed explanation flow and is not optional.
9. Persist the `ExplanationArtifact` with `skills/peter-zhou/scripts/explain_mistake.py cache-artifact`; reuse an existing archived artifact unless the user asks to regenerate.
10. Generate the local HTML `ExplanationPage` by default with `skills/peter-zhou/scripts/explain_mistake.py render-page`; the page should use wide-screen canvas efficiently, place media next to the explanation stage it supports, and render stored/common math notation as formatted local HTML.
11. Inline `练一下` questions on an explanation page are part of the page experience and may be regenerated on user request. They do not require long-lived `PracticeQuestionRecord` ids; submitted answers should be archived through `AnswerSubmissionBundle` and update linked wrong-question similar-practice counters after grading.
12. For geometry, physics, and similar visual/process-heavy topics, include a dynamic-visual plan by default, but generate SVG/Canvas animation, staged reveal, toggles, sliders, or before/after demos only after user confirmation.
13. Video search is not part of the default workflow. Only search or verify videos when the user explicitly asks for video recommendations; leave `video_recommendations` empty otherwise.
14. Default to explanation before practice; allow direct practice generation when the user explicitly requests it.

## Generating Correction Papers

1. Start `workflow.py start --kind correction_paper` for the normal paper path. `--candidate <json>` is a compatibility/testing input only.
2. Select non-mastered wrong questions by ascending `mastery_score` unless the user specifies a different scope.
3. The workflow must stop at `printability_review` before rendering. Use native vision to compare every selected original question's raw crop with its clean stem, options, context, answer basis, and `student_facing_assets[]`. Reject incomplete, ambiguous, unsolvable, contaminated, truncated, mismatched, or answer-leaking items.
4. Resume with `correction_printability_review.v1`. Scripts persist `RawMistakeRecord.print_review` with the Agent decision plus a SHA-256 fingerprint of all student-visible question data, grading basis, and asset bytes. Rejected questions are excluded; any later content or asset change makes approval stale and requires another review.
5. Use the agent to generate structured paper content: clean original-question redo prompts, `student_facing_assets[]` for visual questions, similar-practice items, expected answers, grading notes, and links to source wrong-question ids. Visual assets must come from safe true-image crops or reviewed `diagram_spec`/SVG redraws, not generated-image replication.
6. Persist generated non-original items and correction-paper metadata with `skills/peter-zhou/scripts/correction_practice.py generate`. The compatibility command enforces the same approval fingerprint and cannot bypass review.
7. Allow the correction paper to contain multiple subjects, while keeping each generated practice question single-subject.
8. Render a clean printable student PDF through scripts, using K12 Smart Teacher's grouped practice-paper layout ideas, grayscale readability, numbered questions, answer lines, and answer space sized by question type.
9. Print the plain-text `correction_paper_id` in the header; do not require a QR code.
10. Do not include answers, explanations, grading keys, or raw wrong-question screenshots in the student-facing PDF.
11. Store the PDF under `data/correction-papers/files/` and correction-paper metadata in `data/correction-papers/index.json`.
12. When the user wants an electronic correction paper, render it with `skills/peter-zhou/scripts/correction_practice.py render-html --data-dir <dir> --correction-paper-id <id> --json`. The generated HTML uses the same clean question reconstruction and safe assets as the PDF, saves drafts in `localStorage`, and downloads an `AnswerSubmissionBundle` with `submission_source=correction_paper_html`.
13. Do not record attempts when the PDF or HTML is generated; record attempts only after the user returns completed answers and grading is finished.

## Printing Generated Papers

1. Treat printing as an adapter after paper generation; do not mix CUPS discovery or submission into the PDF renderer.
2. Run `skills/peter-zhou/scripts/print_paper.py discover --json` and prefer an existing queue. If only a Bonjour/IPP device exists, configure it explicitly with `setup --printer <safe-name> --uri <ipp-uri>`; never hard-code the discovered address.
3. Accept only complete PDF or full-page PNG assets validated by file header. CorrectionPaper PDF is the default printable asset; HTML, source scans, mistake crops, and individual question diagrams are not complete papers.
4. Default to A4, one-sided, monochrome, one copy. Build and inspect `print --dry-run` before physical submission.
5. An explicit user instruction to print authorizes submission. Otherwise ask once after presenting the plan. Return the CUPS job id and do not add print state to canonical learning JSON.

## Grading Returned Correction Papers

1. Accept a scan, photo, or PDF of the completed correction paper.
2. Build the returned-paper prompt with `skills/peter-zhou/scripts/correction_practice.py build-returned-prompt`.
3. Use model-native vision to identify the printed paper id when readable, question labels, and handwritten answers; do not use OCR as the primary path.
4. Match returned answers to the saved `CorrectionPaper` metadata.
5. Grade original redo answers against their linked `RawMistakeRecord`.
6. Grade durable correction-paper similar-practice answers against their linked `PracticeQuestionRecord`.
7. Store returned-paper recognition/debug artifacts under `data/correction-paper-runs/<correction_paper_id>/`.
8. Write original redo answers with `record-original-attempt`; write generated practice answers with `record-practice-attempt`.
9. Produce a grading summary for user review before or after persistence depending on confidence and ambiguity.

## Importing HTML Answer Submissions

1. Static explanation/practice HTML and electronic correction-paper HTML default to downloading a submitted `AnswerSubmissionBundle` JSON file.
2. Import the downloaded file with `skills/peter-zhou/scripts/submission_intake.py import --data-dir <dir> --file <json> --json`.
3. The import step validates `answer_submission_bundle.v1`, rejects inline explanation practice submissions that include answer keys or solution notes, creates `data/answer-submissions/inbox/`, `processed/`, and `failed/`, and stages the submitted bundle in `inbox/`.
4. Do not grade `client_status=draft` bundles. Drafts belong in browser `localStorage` unless the user explicitly converts/submits them.
5. Build the grading prompt with `skills/peter-zhou/scripts/submission_intake.py build-grading-prompt --data-dir <dir> --submission-id <id> --output <md> --json`. The script sends each submitted answer once and deduplicates its canonical grading target; do not append the full submission bundle or complete mistake records.
6. Have the agent return `answer_grading_result.v1` JSON. The agent must not write durable JSON directly.
7. Apply high-confidence/no-review results with `skills/peter-zhou/scripts/submission_intake.py apply-grading --data-dir <dir> --submission-id <id> --grading-result <json> --json`.
8. `apply-grading` updates original attempts, durable practice attempts, or inline-practice linked counters, then moves the submission from `inbox/` to `processed/`. If any grading item has `needs_review=true`, review before applying.

## Running Agent-Chat Correction

1. Start `workflow.py start --kind agent_chat_review --data-dir <dir> --json`. The first Agent task creates 2-3 transfer questions; scripts build the private grading context and show the first student question.
2. Show only `next_action.question` and prior feedback. Never expose or quote the file at `next_action.agent_context_ref` to the student.
3. Before asking the question, read the current task's expected answer and grading notes from that private context. After the student answers, return `agent_chat_item_grading.v1`, then call `resume` once with both `--student-answer <answer>` and `--agent-output <grading.json>`.
4. The combined resume stages the same `AnswerSubmissionBundle`, normalizes to `answer_grading_result.v1`, applies through `apply_grading`, and immediately returns the next question or completion summary. Agent judgment and mastery rules do not move into Python.
5. Runs created before this contract remain compatible with the two-step path: resume with `--student-answer`, then resume the emitted grading task with `answer_grading_result.v1`.
6. If correction-paper selection is empty, finish deterministically without an Agent task. An empty configured source refresh likewise returns zero manifests and no recognition task.

## Generating Knowledge Pages

1. Trigger when the user asks to learn a knowledge point, or when overview surfaces a weak high-frequency tag and the user confirms the recommendation.
2. Normalize the subject and knowledge tag.
3. Check `data/knowledge-pages/index.json`; if an archived page exists for the same normalized subject/tag, reuse its `html_ref`.
4. If no page exists, generate a TeachAny-style HTML page focused on first-principles decomposition of the knowledge point.
5. Build the page from a local KCP-lite context: related wrong questions, prerequisite guesses, concept decomposition, common errors, scaffolded examples, ConcepTest/check, transfer question, and gaps.
6. Generate default teaching illustrations for the page: concept anchor, solution path, and trap guardrail; add root-cause portrait for repeated mistake clusters only when useful.
7. Use related wrong questions as examples when available, but do not create separate learning-session records.
8. Archive the page under `data/knowledge-pages/<subject>/<normalized_tag>/index.html` with lightweight metadata and register it in `data/knowledge-pages/index.json`.
9. Do not record completion, pretest/posttest scores, or study-plan state for this workflow.

## Generating Deep Knowledge Modules

1. Trigger when the user asks to deeply learn a larger system topic, not merely one wrong question or one surface tag. Examples: `指数方程中的幂等于 1 与分类讨论`, `英语阅读主旨题证据链`, or `历史材料题的主体-措施-作用结构`.
2. Read the local LearningProfile when present. `build-context` must carry profile-backed grade/stage, explanation preference, difficulty, goals, and weak subjects into `phase1_contract`; if the profile is missing, generation can continue only with `learner_context.source="inferred"` and an explicit assumption note.
3. Gather one or more weak tags from the user's request, overview weak tags, or related mistake-bank records. When a broad tag would pull in unrelated variants, curate exact evidence with `--wrong-question-id` instead of relying only on tag matching.
4. Audit packaged sources and validate the normalized seed with `knowledge_graph.py audit-sources` and `validate-seed`, then run `resolve-topic-package --topic <slug> --data-dir <dir> --json`. Resolution prefers a versioned `packaged_reviewed` overlay and otherwise reuses a validated `agent_generated` runtime archive.
5. If resolution reports no package, the running Agent may author one candidate from the packaged graph, current student evidence, and checked subject knowledge. It must use `asset_origin=agent_generated`, `verification_status=agent_verified`, provenance fields, one coherent learning unit, and exactly three verified prerequisite/core/transfer exercises. Archive it only through `archive-agent-topic`; failure of graph or exercise validation blocks courseware. Runtime candidates never enter `skills/.../overlays/` and never masquerade as packaged review.
6. Build the topic slice with `build-topic-slice --topic <slug> --data-dir <dir>`, then apply script-owned `knowledge_refs` and use `select-subgraph --mode deep-learning`. One eligible wrong question is sufficient evidence. Select one coherent `learning_units[]` entry; do not force every downstream node sharing a broad tag into one lesson.
7. Promote upstream candidate exercises only through a reviewed verification file, or normalize the topic package's three checked exercises through `build-topic-exercise-pool`. All five checks must pass: answer, notation, context, uniqueness, and node alignment. Build the three-level practice selection with `select-practice`; student tasks must not contain answers.
8. The running agent writes `graph_teaching_draft.v1` for one selected learning unit. Every mechanism card cites selected node ids and contains one core sentence, friendly explanation, analogy, verified example, misconception, check, and a semantic animation spec with `autoplay=false`.
9. Run the single script entry `skills/peter-zhou/scripts/knowledge_learning.py build-courseware --data-dir <dir> --subject <subject> --system-topic <topic> [--wrong-question-id <id> ...] --knowledge-selection <selection.json> --knowledge-practice <practice.json> --teaching-draft <draft.json> --json`. The script filters evidence, assembles context/blueprint, renders HTML, and validates it in one command.
10. Treat `status=rendered_and_validated` as the only successful default result. After semantic validation passes, `build-courseware` atomically promotes `courseware-metadata.json` to that status and records the passed checks. A context without `graph_lesson_blueprint.v1` is rejected; no historical renderer fallback is allowed. Direct `render-courseware` output remains `status=rendered` and is not publishable.
11. Validation requires source-node traceability, actual visible question/student-answer/mistake-analysis fields for every selected evidence anchor, submit-gated practice answers, exactly three default-paused mechanism animations, cumulative animation state, purposeful visual adapters, responsive layout, and no reference-project process markers. Removing visible evidence must make validation fail. The page may reveal its local reference answer only after that task is submitted; exported submission JSON must not include the grading key. Electronic and printable correction papers remain answer-free.
12. Do not create learning-session, score, or completion records for viewing the module. Exercises remain linked to wrong questions for the existing answer-submission/grading flow; merely rendering the module does not change mastery.
13. Archive generated module assets under `data/knowledge-modules/<subject>/<normalized_topic>/` and reuse them unless the user requests refresh/regeneration. Keep the lightweight `knowledge_overview.py knowledge-page` flow for simple confirmed weak-tag pages.

## Generating Overview

1. Compute overview on demand with `skills/peter-zhou/scripts/knowledge_overview.py overview`; do not maintain aggregate tables.
2. Read subject mistake-bank files, generated practice records, source documents, and correction-paper metadata.
3. Report total wrong questions, wrong questions by subject, mastered/unmastered counts, and overall learning progress.
4. Report weak knowledge-point Top N sorted by unmastered count descending, `tag_mastery` ascending, then total wrong-question count descending.
5. Report prioritized correction candidates and recent source-paper/correction-paper activity.
6. Produce a text or Markdown report as the baseline output.

## Showing The Agent-Chat Dashboard

1. Trigger the dashboard for general Peter Zhou startup, status/progress questions, or “what should I do next”. A specific operation request bypasses it and routes directly.
2. Run `skills/peter-zhou/scripts/chat_dashboard.py --data-dir <dir> --top-n 3 --json`, send its `markdown` field in chat, and retain `actions` for the next numeric reply. The script dynamically scans `knowledge-modules/*/topic-*/courseware-metadata.json`; it shows only `rendered_and_validated` modules with an existing HTML file contained by `data/`.
3. Treat `status=new` as待入库, `status=processed` as已入库待审核, and `status=failed` as待重试. These counts reflect the latest prepared source queue.
4. For `检查待入库试卷`, run `runtime_config.py refresh --json`. If pending sources exist, the Dashboard changes the action to `处理待入库试卷`.
5. Preserve its compact emoji sections, numbered actions, validated-course links, and links to existing local assets. Numbered actions are chat commands, not fake click handlers. Never register deep modules in `knowledge-pages/index.json` or maintain a second Dashboard index.
6. Resolve a numeric reply against the most recently displayed dashboard. Execute its structured `execution` contract first: use an `argv` array directly for script/workflow actions, or route the named subskill/operation with its validated arguments. Use `prompt` only as a natural-language fallback; never execute it as shell text.
7. Keep links only for files that exist. Plain Agent skills can provide clickable Markdown file links, but cannot promise portable click-to-run buttons across hosts.

## Reference Project Review

Use `.reference-projects/k12-smart-teacher/` for existing K12 mistake-analysis and exercise-generation ideas.

Use `.reference-projects/teachany/` for learning-science, interactive explanation, scaffolding, and knowledge-path ideas.

Use `.reference-projects/jsxgraph/` as a candidate reference for browser-native math interaction, especially geometry, coordinate graphs, function plots, and draggable construction demos.

Use `.reference-projects/physics-notebook/` as a candidate reference for physics Canvas simulations, formula-plus-slider explanations, and concept-page structure.

Use `docs/agents/REFERENCE_ADAPTATION.md` as the durable borrowing map. Copy nothing blindly. Record durable adaptations in `DECISIONS.md` when they affect architecture or user-visible behavior.

Reference projects do not define the graph-backed deep-learning runtime interface. They may inform a human review, but the production path is KnowledgeGraph selection -> Agent teaching draft -> LessonBlueprint -> deterministic renderer.

When implementing a Peter Zhou skill file, script, template, or validator:

1. Check the relevant row in `REFERENCE_ADAPTATION.md`.
2. Borrow the reference's intent or pattern, not its full runtime assumptions.
3. Keep TeachAny publishing/TTS/knowledge-tree machinery out unless a future user request explicitly asks for it.
4. Keep K12 OCR/Word/WorkBuddy-memory behavior out.
5. Prefer small Peter Zhou templates and validators over direct full-file copies from reference projects.
