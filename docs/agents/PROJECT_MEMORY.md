# PROJECT_MEMORY — Peter Zhou

## What This Is

Peter Zhou is a Codex skill project for a student-facing "super teacher": part 周伯通, part Peter Pan. The product goal is to help a student move from paper mistakes to durable mastery through a structured loop:

1. Recognize papers and wrong-question files.
2. Identify wrong answers and missing corrections.
3. Store mistakes by subject.
4. Explain each mistake systematically.
5. Generate original-question correction and similar practice.
6. Track answers, correction counts, learning progress, and knowledge-point mastery.

The paper input source is selected during first-use initialization and stored only in private runtime configuration. Host paths and credentials must not be hard-coded in repo docs.

Current product assumption: Peter Zhou is a single-student/single-user local skill. Do not add student identifiers to record ids unless a future multi-user requirement is explicitly introduced.

Runtime ownership assumption: one installed host runs real Peter Zhou workflows, and its configured data directory is the sole authoritative student-data store. A development clone may use a disposable one-way snapshot in ignored `tmp/runtime-data-snapshot/`, but it never writes back or participates as a second production writer. No automatic production-data backup or cross-host write lock is required under this operating model.

## Architecture

The intended architecture is a navigator skill plus focused subskills:

- **Navigator skill** — routes user requests to the right capability and keeps the top-level instructions short.
- **Recognition subskill** — reads paper/wrong-question files using model-native vision, handles non-contiguous page order, and identifies wrong questions. If a paper has teacher marking, focus only on questions marked wrong; if not, grade first and then extract wrong questions. Its durable output is a `RawMistakeRecord`, not only a visual candidate.
- **Mistake-bank subskill** — stores `RawMistakeRecord` entries by subject in local JSON files. Required fields include paper name/id/date, subject, wrong-question id, original question, student answer, correct answer, lightweight mistake analysis, solution outline, knowledge-point tags, correction counters, and wrong-question crop image link.
- **Explanation subskill** — gives systematic explanations with local HTML teaching pages, stepwise/dynamic reasoning, and explanation illustrations.
- **Correction-practice subskill** — generates correction papers for uncorrected or under-corrected mistakes, with original questions and non-original practice questions. Original redo outcomes are recorded on the source `RawMistakeRecord`; non-original practice outcomes are recorded on `PracticeQuestionRecord`.
- **Print adapter** — discovers CUPS/IPP printers, optionally configures a driverless queue, validates complete PDF/PNG paper assets, and submits explicit A4/one-sided/monochrome print jobs without changing learning records.
- **Runtime data snapshot** — a disposable, one-way runtime-to-development copy used for real-data debugging. It is not authoritative, not synchronized automatically, and never writes back to the runtime host.
- **Knowledge-learning subskill** — builds graph-grounded lessons for common weak knowledge points and larger system knowledge topics.
- **Overview subskill** — reports total mistakes, learning progress, and knowledge-point mastery.
- **Optional Home Control subskill** — derives a fixed daily access policy from canonical mastery, preflights and reconciles only administrator-bound iKuai rules, and sends transition-only DLNA notices. It is not a general firewall or TV-display interface.

External reference projects are local-only and intentionally ignored by git:

- `.reference-projects/k12-smart-teacher/`
- `.reference-projects/teachany/`
- `.reference-projects/k12-knowledge-points/`
- `.reference-projects/jsxgraph/`
- `.reference-projects/physics-notebook/`
- `.reference-projects/os-taxonomy/`
- `.reference-projects/k12-kgraph/`
- `.reference-projects/edukg/`

Reference adaptations are recorded in `docs/agents/REFERENCE_ADAPTATION.md`. That file is the source of truth for which reference-project ideas should be copied into Peter Zhou and which reference features should be intentionally excluded.

## Domain Vocabulary

- **Peter Zhou** — the product and skill identity: a playful but rigorous super teacher.
- **Navigator skill** — the small top-level skill that delegates to focused subskills.
- **Subskill** — a focused capability module, such as recognition, explanation, mistake-bank storage, or practice generation.
- **Paper recognition** — vision-model interpretation of scanned or photographed papers, including handwriting and teacher markings.
- **Paper** — one source exam/workbook/worksheet unit with a stable id, display name, date, subject, ordered pages, and processing status. Its `paper_id` is derived from the source file name stem, normalized to lowercase kebab-case, with a generic leading `img-` prefix removed.
- **Source scan** — scripted top-level scan of the configured source directory. The baseline accepts `.pdf`, `.png`, `.jpg`, and `.jpeg` files only, with no recursive directory traversal.
- **Runtime config** — one private, machine-local `peter_zhou_runtime_config.v1` document that selects the authoritative data directory and either a local paper source or the optional Windows SSH source adapter. It contains paths and connection targets, never credentials, and is not committed.
- **Source adapter** — the configured way to refresh paper files. `local` is the normal single-machine mode; `windows_ssh` is an explicit advanced mode that downloads into a private cache before reusing the same source queue.
- **Paper name** — the display name/title of a paper, recognized by the vision model during wrong-question recognition and written into paper metadata.
- **Paper date** — the paper date extracted only from the source file name. Store it as `YYYY-MM-DD`, using the first parseable date in the file name. If the file name has no parseable date, leave the date empty rather than inferring it from paper content or filesystem metadata.
- **Subject** — a normalized subject slug judged by the vision model during wrong-question recognition. Default slugs are `math`, `physics`, `chemistry`, `english`, and `chinese`; `unknown` is only a low-confidence fallback.
- **SourceDocument** — the original file being ingested, either a PDF or a standalone image. Its duplicate-detection key is the source file name, and it must have processing status so the same named source paper is not imported twice. Source documents are indexed in `data/source-documents.json`.
- **Source manifest** — the handoff object from scripts to the agent. It makes the image-to-paper relationship explicit: one PDF maps to its rendered page PNGs; one standalone image maps to that single image. The agent uses the manifest to reason about page order, teacher markings, and question boundaries.
- **Rendered page image** — a PNG page image produced from a PDF before vision recognition. Rendered pages are kept as intermediate debug/cache artifacts, but they are not the durable visual evidence in the mistake bank.
- **RecognitionResult** — the structured model output for one source manifest. It is an intermediate result for validation and persistence; scripts write the canonical mistake-bank and source-document JSON files from it.
- **Processing status** — source document lifecycle marker. `processed` means recognition has completed and raw records were produced; `confirmed` means the recognized mistakes were shown to the user and the user accepted or corrected them. `failed` marks unsuccessful processing and should retain failure details for retry.
- **Wrong question** — a question the student answered incorrectly or failed to correct.
- **Final wrongness (`is_wrong`)** — user-confirmable flag that controls whether a recognized item is treated as a real wrong question after review. Recognition-created records default to `is_wrong=true`.
- **Wrong-question id** — stable subject-scoped id assigned when a `RawMistakeRecord` is created, formatted as subject plus number, e.g. `math-0001`. It is global within the subject for this local single-student skill and does not include a student id. If the subject is only known as `unknown`, use a temporary `unknown-0001` style id until the subject is confirmed.
- **Question number** — the source-paper label for a question, stored as a string because real papers can mix Arabic numerals, section labels, Chinese numerals, and special labels.
- **Context text** — the passage, dialogue, shared stem, short cloze context, experiment setup, or other source material needed to answer a question. Any reading-comprehension record, including Chinese and English, should store the original passage or sufficient excerpt in `context_text`, while `original_question` stores the subquestion and choices. If a prompt asks the student to combine the answer with "本文", "文章", "全文", "选文", or a passage, a short summary is not enough.
- **Wrong-question crop image** — the only durable visual artifact stored for a wrong question. If the question spans pages or discontinuous regions, store a single stitched crop image.
- **Crop image ref** — a relative path to a crop image in one flat local directory, with the file name carrying the paper id and wrong-question id.
- **Student-facing assets** — safe printable visual/text material needed by a question, stored as `student_facing_assets[]` with `asset_type`, `title`, and `content`. Use these for graph/table/diagram/circuit/map questions in correction papers; do not print raw wrong-question crops. Asset priority is safe true-image crop first, then controlled `diagram_spec`/SVG redraw for geometry-style figures. Do not use generated-image replication as canonical student-facing assets.
- **RawMistakeRecord** — the persisted output of recognition. It combines visual evidence with lightweight interpretation: crop image ref, original question text, student answer, correct answer, simple mistake analysis, solution outline, knowledge-point tags, confidence, and review flags.
- **Excluded raw record** — a retained `RawMistakeRecord` with `is_wrong=false`, usually caused by recognition error or user correction. It preserves audit and model-improvement context but is excluded from final mistake-bank workflows.
- **MistakeReviewReport** — the non-persisted report generated after recognition completes, asking the user to review recognized wrong questions and key fields. It is derived from `SourceDocument` and `RawMistakeRecord` data; review changes are written back to the mistake bank and source document status.
- **User confirmation** — review step where the user can correct recognition-related fields, including `is_wrong`, before marking the source document `confirmed`. If the user does not confirm, records remain `processed` and usable.
- **Volcengine fallback** — the external Ark/Doubao path used when the running agent's native vision fails for a source document. The preferred fallback model is `doubao-seed-2.0-pro`; credentials must stay outside committed docs and scripts.
- **Script-owned persistence** — durable JSON files are updated by scripts after validation, not directly edited by model prose or ad hoc LLM output.
- **LearningProfile** — a single local personalization profile initialized by a first-use interview. It may store learner alias, grade/stage, term, explanation preferences, difficulty preference, and goals, but it does not introduce student ids or multi-user behavior.
- **Mistake bank** — subject-specific JSON records of wrong questions and learning state, stored locally under `data/mistake-bank/`.
- **ExplanationArtifact** — cached detailed teaching output generated on demand after raw intake, stored under `data/explanations/<subject>.json`, and compared against the `RawMistakeRecord` instead of replacing it. It has an `explanation_id` like `explanation-math-0001`, records the source wrong-question id and crop image ref it was based on, and may link to a generated local HTML page and teaching illustrations. It is an archive: reuse it by default for the same wrong question, and create a new one only when the user explicitly asks to regenerate.
- **Generated explanation asset** — a durable material attached to an `ExplanationArtifact`, indexed in `generated_assets[]`. Examples include the rendered HTML page, generated Xiaohei illustration image, dynamic visual, or subject diagram. These are not temp files and should be reused unless the user asks to regenerate them.
- **Optional generation task** — a natural reminder attached to an explanation for a concrete high-cost follow-up, such as generating extra dynamic visuals, a subject diagram, a KnowledgePage, or a verified video search. Default Xiaohei comic generation is part of the detailed explanation flow, not an optional task. Optional tasks always require user confirmation and must not be described as a vague "enhanced version".
- **ExplanationPage** — the default local HTML presentation for a detailed wrong-question explanation. It is template-driven, should be intentionally designed before implementation, and should use staged/dynamic teaching for geometry, physics, and other visual/process-heavy concepts when useful. It does not require TeachAny publishing, knowledge-tree registration, mandatory TTS, or AI tutor modules.
- **Teaching sequence** — the low-cost TeachAny-style step-by-step scaffold inside an `ExplanationArtifact`. Each step states the learning goal, teacher explanation, student action, and reveal text.
- **Interactive check** — a local low-cost concept check inside an `ExplanationArtifact`, such as short answer, true/false, multiple choice, or reflection. It gives expected answer and feedback without needing external services.
- **Dynamic visual plan** — a stored plan for staged geometry, physics, or process visualization. It can explain what SVG/Canvas/dynamic asset should be generated later, but actual animation generation is high-cost and requires confirmation.
- **Teaching illustration** — a generated explanatory image used inside an `ExplanationPage` or `KnowledgePage` to make thinking visible. The default visual direction is handled by the `xiaohei-illustration/` child skill. For detailed mistake explanations, the default `root_cause_portrait` is a 16:9 multi-panel comic/storyboard with several Xiaohei actions, arrows/paths, and short Chinese labels generated inside the image itself; do not pair a single mascot scene with a separate side caption, and do not use blank labels plus local overlay as the default path. Fixed teaching purposes are `root_cause_portrait`, `concept_anchor`, `solution_path`, and `trap_guardrail`. These images explain thinking and must not replace exact source diagrams, safe student-facing assets, formula rendering, or reviewed SVG redraws.
- **KnowledgePage** — a reusable archived HTML page for learning one normalized subject/knowledge tag. It is the lightweight path for confirmed overview recommendations or direct tag-level requests. Pages are indexed in `data/knowledge-pages/index.json`; overview may recommend generation, but generation requires user confirmation unless the user directly asks for the page.
- **KnowledgeModuleContext** — an archived system-topic evidence package under `data/knowledge-modules/<subject>/<normalized_topic>/context.json`. Default student courseware requires a validated `graph_lesson_blueprint.v1`; historical planning fields may remain in archived JSON but `render-courseware` rejects contexts without a blueprint.
- **Graph learning unit** — a coherent connected subset declared by the reviewed knowledge graph. It owns one lesson's target nodes, teaching groups, goal, expected duration, and downstream unit links. Broad tags must not collapse unrelated downstream applications into one unit.
- **GraphTeachingDraft** — `graph_teaching_draft.v1`, generated by the running agent for one selected learning unit. It translates node-grounded knowledge into friendly student language and semantic animation steps while preserving node refs.
- **GraphLessonBlueprint** — `graph_lesson_blueprint.v1`, assembled and validated by scripts from a selected graph, verified practice, a GraphTeachingDraft, and mistake evidence. It is the sole student-courseware content interface for graph-backed modules.
- **Excluded wrong-question evidence** — records rejected from a KnowledgeModule by deterministic preflight, currently when total confidence is below `0.70` or question/student-answer/mistake-analysis text is missing. They remain in the mistake bank but are absent from lesson evidence and linked mastery updates.
- **Research pack** — the structured internet-research planning layer for a deep knowledge module. It records cited sources, source types, usable teaching ideas, distilled teaching moves, misconception signals, and animation/game affordances. Production generation should let the agent perform live internet research first; scripts validate and render the structured pack.
- **Core teaching card** — a blueprint mechanism card grounded in selected node ids. It contains one core sentence, friendly explanation, analogy, worked example, misconception, student check, and one semantic animation spec.
- **Review game spec** — a Minecraft/XFPS-style final review contract generated from the core teaching cards. Correct targets come from key points; decoy targets come from misconceptions. The default courseware renderer may implement it as a clickable target range while preserving the option to replace it with Three.js/KAPLAY later.
- **Video recommendation** — an external learning video reference stored inside an `ExplanationArtifact` only when explicitly requested or otherwise verified. Videos are no longer part of the default #12 teaching-quality workflow; the focus is local HTML teaching and generated understanding illustrations.
- **Correction** — the student's attempt to redo an original wrong question.
- **Print job** — an ephemeral CUPS submission for a complete generated PDF or full-page PNG. Its interface returns a dry-run plan or CUPS job id; it is not persisted in canonical student-learning JSON.
- **Correction counters** — the stored correction state for a mistake: original attempts, original correct attempts, similar-practice attempts, similar-practice correct attempts, and the last attempt timestamp. A boolean "corrected" view is derived from these counters.
- **Mastery score** — a cumulative derived wrong-question score: each original correction success adds `1.0`, and each correct linked similar-practice answer adds `1.0`. Current mastery additionally requires that the latest original redo is not wrong. A latest failed original redo derives `needs_repeat_correction=true`, reopens the question even when its historical score is already `>= 1.0`, and prioritizes it for the next original redo plus at least one linked transfer question.
- **CorrectionPaper** — a printable PDF generated for correction practice. It can mix subjects, clean original-question redo items, and generated similar-practice items. Its id is subjectless, such as `correction-paper-0001`, and it contains enough metadata to match a later scanned/photo answer sheet back to the source wrong questions and practice questions. It should look like a normal practice paper with numbered questions and answer lines, not a form table, and it must not print raw wrong-question screenshots.
- **Original attempt** — a redo attempt for the original wrong question, stored in `RawMistakeRecord.original_attempts` and summarized into the record's correction counters.
- **AnswerAttempt** — the shared lightweight attempt shape used for both original redo attempts and generated practice attempts. It records attempt id, answered time, student answer, correctness, and grading notes.
- **AnswerSubmissionBundle** — a submitted answer package downloaded from static HTML or normalized from returned scans before grading. It is staged under `data/answer-submissions/inbox/`, later moved to `processed/` or `failed/`, and is not the canonical attempt store.
- **WorkflowRun** — a resumable operational manifest under `data/workflows/<workflow_id>/run.json`. It stores fingerprints, completed/current steps, next Agent/user action, and artifact refs only; it is not a learning-session or progress table.
- **Recognition batch** — a parent `WorkflowRun` that snapshots prepared source-manifest refs and exposes one child paper-recognition action at a time. It owns ordering, interruption recovery, failure isolation, and aggregate review refs; each child `paper_recognition` workflow remains the sole owner of one paper's routing, fallback, intake, and review artifacts.
- **Agent-chat review** — the `⏱ 今日 10 分钟复习` flow. It presents one currently non-mastered original redo plus 2-3 transient transfer tasks one at a time, creates normal `AnswerSubmissionBundle` evidence from each natural-language response, and may stop early without recording unanswered attempts. Script-owned grading summaries report exact awarded points and repeat-correction state to the Agent.
- **Similar practice** — generated practice that targets the same knowledge point without merely copying the original.
- **PracticeQuestionRecord** — a separate single-subject record for a durable generated non-original practice question and its answer history, stored under `data/practice-questions/<subject>.json`. It is used for correction-paper practice items that need stable matching across PDF/HTML/returned scans. It has a `practice_question_id` like `practice-math-0001`, links back to one or more same-subject original wrong questions through `linked_wrong_question_ids`, and each answer attempt updates the similar-practice counters on every linked original wrong question.
- **Inline explanation practice** — temporary 举一反三 questions shown inside an `ExplanationPage`. They are part of the explanation artifact/page experience and may be regenerated on user request. They do not require long-lived `practice_question_id` maintenance; submitted answers are archived through `AnswerSubmissionBundle` and update linked wrong-question similar-practice counters after grading.
- **Knowledge-point tag** — a lightweight structured tag describing the tested concept or skill, stored with `tag`, `subject`, and `confidence`.
- **Mastery overview** — on-demand report of mistake count, progress, correction history, recent activity, and weak knowledge points. Overall learning progress is `mastered_wrong_count / total_wrong_count` over `is_wrong=true` records. Knowledge-point mastery groups wrong questions by `knowledge_tags[].tag`, averages `mastery_score`, caps the result at `1.0`, and shows wrong-question count plus mastered count.

Do not introduce `canonical_mistake_id` or cross-paper mistake aggregation. Different papers produce independent `RawMistakeRecord` entries; same-paper duplicates are prevented at the `SourceDocument` level by source file name.

## Current Status

Completed:

- GitHub repository created: `https://github.com/szsip239/peter-zhou`.
- External reference projects isolated under `.reference-projects/` and ignored by git.
- Matt Pocock engineering skill setup initialized with GitHub issues, default triage labels, and `docs/agents/` shared memory.
- Reference projects reviewed and distilled into `docs/agents/REFERENCE_ADAPTATION.md`.
- Navigator skill and focused subskill skeletons created under `skills/peter-zhou/`.
- Package guardrails created with `.skillignore`, `agents/openai.yaml`, and read-only `scripts/doctor.py`.
- Idempotent repository installer created in `install.py`. It explicitly installs dependencies only when requested, links Peter Zhou into Codex, Claude Code, or a generic Agent Skills directory, initializes private runtime paths, and runs Doctor/Smoke without introducing a service.
- Peter Zhou original software is MIT licensed. Packaged TeachAny, Marble, K12-KGraph, and normalized graph data retain their upstream licenses through `THIRD_PARTY_NOTICES.md` and vendored license files.
- Core schema-like validators created in `skills/peter-zhou/scripts/validate_record.py` for `SourceDocument`, `RecognitionResult`, `RawMistakeRecord`, `PracticeQuestionRecord`, `CorrectionPaper`, `ExplanationArtifact`, `AnswerAttempt`, and `LearningProfile`.
- Script-owned id allocation and JSON persistence helpers created in `scripts/allocate_id.py` and `scripts/json_store.py`.
- Executable schema fixtures added under `skills/peter-zhou/references/fixtures/`.
- Source queue preparation script created in `skills/peter-zhou/scripts/source_queue.py`. It scans a configured local source directory top level, creates/updates `SourceDocument` entries, skips completed sources, supports explicit failed retries, renders PDFs to ordered PNG pages, emits per-source manifests, and continues after per-file failures.
- Recognition intake script created in `skills/peter-zhou/scripts/intake_recognition.py`. It validates `RecognitionResult` files, persists `RawMistakeRecord` entries into subject mistake-bank JSON, writes flat crop artifacts, updates `SourceDocument` status to `processed` or `failed`, returns the derived review report as the next user-audit step, applies review updates before optional `confirmed` status, and supports script-owned screenshot bbox repair.
- Vision-recognition runner created in `skills/peter-zhou/scripts/recognize_manifest.py`. It builds the native-vision prompt from a source manifest, selects exactly one canonical `RecognitionResult`, and provides an Ark Doubao fallback subcommand that reads credentials only from runtime environment variables.
- Generic optional Windows SSH source adapter created in `skills/peter-zhou/scripts/ssh_source_sync.py`. It inventories supported top-level files, downloads only unregistered/pending or explicitly retried sources into an ignored cache, and reuses `source_queue.py` for durable statuses, PDF rendering, and manifests. Normal installations use the first-use configured local source and do not require SSH.
- Codex and Claude Code installation paths, Doctor, Smoke, durable learning data, source refresh, and Dashboard workflows have been validated on macOS.
- Installed user hosts now route confirmed Peter Zhou product problems through the packaged `references/issue-reporting.md` contract: diagnose locally, obtain one external-write confirmation, search duplicates, submit a sanitized GitHub Issue with `needs-triage`, and return the Issue URL without uploading student data.
- Explanation workflow script created in `skills/peter-zhou/scripts/explain_mistake.py`. It builds crop-aware prompts from `RawMistakeRecord`, caches structured `ExplanationArtifact` records with required teaching sections, and renders local Peter Zhou HTML ExplanationPages from a tracked template.
- Correction-practice script created in `skills/peter-zhou/scripts/correction_practice.py`. It selects non-mastered mistakes by mastery score, creates generated practice records, writes correction-paper metadata and printable student PDFs, builds returned answer-sheet prompts, and records original/practice attempts with counter updates.
- CUPS print adapter created in `skills/peter-zhou/scripts/print_paper.py`. It discovers configured and Bonjour/IPP printers, creates driverless queues when explicitly requested, validates complete PDF/PNG assets, defaults to A4 one-sided monochrome output, supports dry-run planning, and returns localized CUPS job ids after submission.
- One-way runtime data snapshot adapter created in `skills/peter-zhou/scripts/runtime_snapshot.py`. It manually pulls runtime data into ignored `tmp/runtime-data-snapshot/` through a staging swap, refuses the development clone's `data/`, and has no reverse/automatic synchronization path.
- Electronic correction-paper HTML rendering added to `skills/peter-zhou/scripts/correction_practice.py`. It renders clean student-facing original redo and generated practice items, preserves browser drafts, downloads `AnswerSubmissionBundle` JSON with `submission_source=correction_paper_html`, and does not embed answers, solution notes, or raw wrong-question crops.
- Answer-submission intake script created in `skills/peter-zhou/scripts/submission_intake.py`. It imports downloaded/submitted `AnswerSubmissionBundle` JSON into `data/answer-submissions/inbox/`, builds agent grading prompts from inbox submissions plus canonical context, applies high-confidence grading results through script-owned attempt/counter updates, and moves processed submissions to `data/answer-submissions/processed/`.
- Knowledge/overview script created in `skills/peter-zhou/scripts/knowledge_overview.py`. It archives reusable KnowledgePages by normalized subject/tag and computes total wrong counts, subject breakdowns, mastery progress, weak tags, correction candidates, and recent activity on demand from canonical JSON stores.
- Agent-chat Dashboard created in `skills/peter-zhou/scripts/chat_dashboard.py`. One `--json` call returns compact emoji-rich `markdown` plus stable structured actions (`action_id`, controlled execution data, and natural-language fallback) from canonical data. Deep KnowledgeModule courses are discovered on demand from `courseware-metadata.json`; only `rendered_and_validated` modules with contained, existing HTML are shown, so no secondary course index exists. `检查待入库试卷` refreshes the first-use configured local source. Numbered actions route through the Agent; they are not fake browser buttons.
- The same Dashboard object can optionally render a Minecraft knowledge-world HTML with `chat_dashboard.py --minecraft-html <path>`. Subject regions visualize derived mastery, the mission board copies real Agent commands, and existing course/PDF links remain directly openable. The page is a refreshable read-only projection: it owns no learning state and cannot invoke Agent workflows from the browser.
- Knowledge-learning script created in `skills/peter-zhou/scripts/knowledge_learning.py`. Graph-backed builds now require a selected graph, verified practice, and an Agent-generated `graph_teaching_draft.v1`. Scripts assemble `graph_lesson_blueprint.v1`, and the student renderer reads only that blueprint: entry, three node-traceable mechanism cards, linked practice, and summary. Animations default paused and expose controlled cumulative steps. Previous reference-project courseware contracts no longer participate in this runtime path.
- Historical `student_lesson_pack` generation is deterministic and uses only tracked built-in scaffolds. The runtime no longer reads `.reference-projects/k12-knowledge-points`; useful taxonomy content must first be copied into a reviewed, tracked graph topic package. This keeps installed-skill output identical across development and runtime hosts.
- Source-backed junior-high knowledge graph support is implemented in `skills/peter-zhou/scripts/knowledge_graph.py`. The installed skill packages audited Marble/K12-KGraph source contracts plus a deterministic math seed (557 nodes, 424 edges, 256 candidate exercises), validates hashes/endpoints/ids/hard-prerequisite DAG/exercise links, and does not require `.reference-projects/` at runtime. The default `prepare-courseware-inputs` preflight consolidates source/seed audit, topic resolution or Agent bootstrap, topic-slice and verified-practice preparation, bounded learning-unit/evidence choice, idempotent resume, and the exact workflow handoff. Its state is archived under `data/knowledge-preparations/`. Topic resolution distinguishes versioned `packaged_reviewed` overlays from validated runtime `agent_generated` archives under `data/knowledge-assets/topics/`; packaged assets win, while Agent archives retain provenance and content hashes through final courseware metadata. Reviewed complete-square and power-equals-one overlays provide coherent learning units and exactly three verified practice roles. Graph-backed courseware stores node/source refs and renders submit-gated practice: the student submits and locks an answer before `显示答案` is enabled. Exported `knowledge_module_html` submission JSON never contains the grading key and reuses the existing grading/counter path so each correct linked similar-practice answer contributes `1.0` mastery.
- JSXGraph and Physics Notebook have been added as local reference projects for future math/physics interactive generation. Treat them as newly registered references until their relevant examples, simulation patterns, and license boundaries are reviewed in detail.
- LearningProfile workflow script created in `skills/peter-zhou/scripts/learning_profile.py`. It prints the short first-use interview prompt, validates candidate JSON, rejects `student_id`, writes the single local profile to `data/learning-profile.json`, and reads the profile when personalization is needed.
- First-install decision recorded: Peter Zhou remains a pure skill installation by default. Run read-only `doctor.py --json`, deterministic `smoke_test.py --json`, and initialize `LearningProfile` only when a personalized flow needs it; do not introduce npm packaging unless a future service or non-agent CLI requirement appears.
- Resumable orchestration added in `scripts/workflow.py` with
  `workflow_run.v1`/`workflow_result.v1` for recognition, grading, explanation,
  graph courseware, correction papers, and Agent-chat review. Shared repository
  and mastery modules own exactly-once updates; returned correction papers route
  through the unified submission flow. Workflow metrics record privacy-safe timing,
  Agent task, payload-size, external-adapter, and cache data. Agent-chat answers can
  submit a compact Agent grade in the same resume while preserving the unified
  answer-evidence path; legacy two-resume runs remain readable.
- Runtime hardening added with atomic text/byte/JSON replacement, staged
  `AssetPublisher`, workflow-specific doctor checks, `DataDoctor` audit/storage
  reporting, dry-run cache pruning, and bounded external adapter timeouts.

Not yet implemented:

- Optional Windows SSH inventory, SCP download, multi-page PDF rendering, and manifest creation were verified in an isolated temporary data directory. Native-vision intake remains independently validated through the normal local-source workflow.
- Returned-paper grading workflow validated against real scan/photo/PDF examples.
- Optional Xiaohei/XFPS enhancement for KnowledgeModule courseware. It is no longer a default acceptance requirement for the six-card graph lesson and should be generated only when requested.

Next likely work:

- #7 HITL remainder: validate returned scan/photo/PDF matching with real user examples before closing the issue.
