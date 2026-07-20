# Reference Adaptation — Peter Zhou

This document records what Peter Zhou should borrow from local reference projects after reading their skill files, scripts, templates, data files, and examples.

Reference projects stay local-only under `.reference-projects/` and are ignored by git. Do not depend on them at runtime unless a specific asset or idea is intentionally copied into tracked Peter Zhou skill files.

## Reading Coverage

K12 Smart Teacher has a small footprint and all files were reviewed:

- `SKILL.md`
- `README.md`
- `references/math_knowledge.md`
- `references/subject_identification.md`
- `references/video_resources.md`
- `scripts/generate_paper.py`
- `scripts/quick_setup.py`
- `scripts/setup_dependencies.sh`

TeachAny has a large footprint. The useful runtime/skill material was reviewed by file family:

- Root skill and user docs: `SKILL.md`, `SKILL_CN.md`, `README.md`, `README_CN.md`, install docs, changelog, admin review notes.
- Packaging/support files: GitHub workflows, sparse-checkout presets, `.skillignore`, `.gitignore`, release/install scripts, reports, and setup docs.
- Nested skill core: `teachany/SKILL.md`, `teachany/RULES.md`, `teachany/README.md`, `teachany/INSTALL.md`.
- Teaching references: `teachany/references/baseline-rules.md`, `phase1-checklist.md`, `guides/assessment.md`, `guides/project-based.md`, `guides/examples.md`, `guides/interaction-patterns.md`.
- Workflow and gates: `teachany/phases/workflow.md`, `phase3-5-gates.md`, `video-audio.md`, plus root `references/workflow-development.md`, `technical-implementation.md`, `packaging-distribution.md`, `media-pipeline.md`.
- Knowledge data and scripts: `knowledge_layer.py`, `knowledge_context.py`, `find_nodes.py`, `audit-kcp-gaps.py`, `kp-md-manifest.json`, `registry*.json`, `data/trees/other/user-generated.json`, and the example `knowledge-context.json`.
- HTML templates: `content-section-templates-v2.html`, `content-section-templates.html`, `course-skeleton-v2.html`, `course-skeleton.html`, `manifest-template.json`, `map-section-template.html`.
- Validation and build scripts: `validate-courseware.cjs`, `check_baseline.sh`, `check_images.sh`, `preflight-check.py`, `preflight-publish.py`, `finalize-courseware.py`, `apply-standard-modules.py`.
- Subject/visual tech references: `tech/math-animations.md`, `science-simulations.md`, `animation-toolchain.md`, `iframe-resources.md`, `page-structure.md`, `design-system.md`, `visual-stage-modes.md`, map topics.
- Community example: `community/ext-7be00e85/PLAN.md`, `manifest.json`, `knowledge-context.json`, `index.html`, and its assets/tts manifest. Binary media were inspected by type/role rather than semantically read.

Ian Xiaohei Illustrations was reviewed for the teaching-illustration child skill:

- `ian-xiaohei-illustrations/SKILL.md`
- `references/style-dna.md`
- `references/xiaohei-ip.md`
- `references/composition-patterns.md`
- `references/prompt-template.md`
- `references/qa-checklist.md`

Newly registered math/physics interaction references, not yet deeply reviewed:

- `jsxgraph/jsxgraph` cloned to `.reference-projects/jsxgraph/`; top-level README and MIT/LGPL license files were skimmed.
- `CasberryIndia/Physics-Notebook` cloned to `.reference-projects/physics-notebook/`; top-level README, project structure, and MIT license were skimmed.

Do not copy implementation from these new references until a follow-up review records the concrete files, interaction patterns, and license implications.

Newly registered knowledge-graph references, initially reviewed at their schema and sample-data seams:

- `withmarbleapp/os-taxonomy` cloned to `.reference-projects/os-taxonomy/`; reviewed the README, topic schema, dependency schema, and data manifest shape.
- `haolpku/K12-Dataset` cloned to `.reference-projects/k12-kgraph/`; reviewed the README, extraction prompt, junior-high math demo graph, and Concept/Skill/Exercise edge vocabulary.
- `THU-KEG/EDUKG` cloned to `.reference-projects/edukg/`; reviewed the README and top-level OWL ontology shape. Treat it as ontology vocabulary reference rather than a runtime graph dependency.

The project is currently personal and non-commercial, so K12-KGraph's non-commercial dataset license is not a product blocker. Preserve source and provenance metadata anyway so future packaging or sharing can distinguish imported data from Peter Zhou-authored data.

## Borrow From Knowledge-Graph References

### Marble OS Taxonomy

Borrow the compact micro-topic contract:

- stable topic id, type, subject/domain, name, description, and age range;
- observable mastery evidence and a short assessment prompt;
- prerequisite edges with `hard`/`soft` strength and a human-readable reason;
- versioned manifests and referential-integrity validation.

Do not use Marble's primary/elementary English-language topic content as the canonical Chinese junior-high curriculum. Its main value is the graph and evidence schema.

### K12-KGraph

Borrow the Chinese textbook-grounded graph vocabulary:

- `Concept`, `Skill`, `Experiment`, and representative `Exercise` nodes;
- `prerequisites_for`, `relates_to`, `tests_concept`, `tests_skill`, `verifies`, and hierarchy edges;
- source evidence on extracted relationships;
- the rule that a `Skill` must be reusable across questions rather than a one-off solving trick.

Use its local data and extraction patterns as non-commercial reference material. Do not make the reference repository a runtime requirement of the installed skill; intentionally normalize selected junior-high nodes into Peter Zhou-owned data files with source provenance.

The released K12-KGraph math assets were also checked directly:

- the subject math graph contains 1,470 `Concept`, 428 `Skill`, and 474 representative `Exercise` nodes;
- exercises connect to the graph through 406 `tests_concept` and 229 `tests_skill` edges;
- the separate PEP grade-8 first-term after-class file contains 151 questions with stem, answer, analysis, difficulty, and type; 125 have non-empty concept/skill name links, and 20 are related to complete-square or square-difference formulas;
- the after-class builder shows that answers, analyses, difficulty, type, and candidate-constrained concept/skill links are LLM-enriched. Treat these as candidate teaching/practice assets requiring validation, not as publisher-authoritative answer keys;
- the upstream extractor skips multimodal/table questions. Do not copy that limitation into Peter Zhou's own vision-first question workflows.

Peter Zhou should preserve exercises as a linked reference/practice pool rather than flattening them into knowledge nodes. A selected exercise may become a worked example, inline knowledge check, or `PracticeQuestionRecord`, but its source exercise id and linked knowledge-node ids must remain traceable.

Implemented adaptation:

- Exact Marble/K12-KGraph source contracts and licenses are packaged under `skills/peter-zhou/references/knowledge-graph-source/` with an executable sha256 manifest audit.
- `knowledge_graph.py build-seed` deterministically normalizes the junior-high portion of the released math graph and exercise pools into `references/knowledge-graph/math-junior-high/`; `validate-seed` checks ids, endpoints, hard prerequisite cycles, exercise links, manifest counts, byte counts, and hashes.
- `references/knowledge-graph/overlays/complete-square.json` is the reviewed Peter Zhou enrichment layer. It adds the ten complete-square micro-skills, first principles, mastery evidence, misconceptions, teaching groups, and the eight real mistake mappings without changing upstream source nodes.
- `complete-square-exercise-verifications.json` is the explicit promotion gate for the three K12 exercises. A candidate remains hidden until answer, notation, context, uniqueness, and node-alignment checks all pass.
- Student-facing HTML carries task/node/source refs but not answer keys. The separate grading key remains in the archived module context and is resolved only by `submission_intake.py` after JSON submission.
- After the source-backed graph was introduced, TeachAny stopped owning the visible page sequence. Its source contracts now operate as hidden validation markers inside a six-card graph-driven lesson. K12 language/analogy patterns are embedded inside mechanism cards; standalone five-lens, pre/post, scaffold, adaptive, Xiaohei, and XFPS cards are intentionally omitted from the default page.

### EDUKG

Use EDUKG only to review broader educational ontology vocabulary and cross-resource relationship ideas. Do not import its large heterogeneous graph, SPARQL runtime, or external datasets into the current local skill architecture.

## Borrow From K12 Smart Teacher

### Junior Knowledge-Point Reference

Use `mmlong818/k12-knowledge-points` under `.reference-projects/k12-knowledge-points/split/初中/` only while developing reviewed topic packages. Useful source fields include:

- canonical knowledge-point names;
- aliases;
- learning objectives;
- prerequisites;
- common misconceptions.

Peter Zhou adaptation:

- Never read this repository from a runtime script, even as an optional source. Optional local reads make output depend on the host installation.
- Copy selected, reviewed facts into tracked graph topic packages before they can ground student courseware. Example: a `完全平方公式结构识别` objective belongs in the reviewed complete-square overlay, not in a live lookup.
- Keep full source/research details out of student-facing HTML. The page should show the distilled learning path, not the reference or generation process.
- Historical continuous-page contexts use deterministic built-in scaffolds; default student courseware blocks until a reviewed topic package and verified practice exist.

### Teaching Loop

Borrow the simple loop:

1. Analyze wrong question.
2. Explain visually and systematically.
3. Recommend learning resources when reliable.
4. Generate similar practice.
5. Record learning progress.

Peter Zhou adaptation:

- Keep "understand before practice" as the default flow.
- Still allow direct correction-paper generation when the user explicitly asks for practice first.
- Store detailed explanation as `ExplanationArtifact`, not directly inside the raw mistake record.

### Recognition and Subject Clues

Borrow `references/subject_identification.md` as a seed for visual recognition prompts:

- subject clues by math, Chinese, English, physics, chemistry, and other subjects;
- grade/stage clues from terms, formula difficulty, and question style;
- common K12 topic indicators.

Peter Zhou adaptation:

- Use these clues inside the vision prompt/reference material, but do not keep the OCR-oriented flow.
- Normalize default subjects to `math`, `physics`, `chemistry`, `english`, `chinese`; use `unknown` only as fallback.
- Do not infer paper date from visual content; Peter Zhou extracts date only from file name.

### Wrong-Question Explanation Shape

Borrow the K12 explanation checklist:

- restate the question;
- identify the student's wrong thinking;
- explain root cause;
- show the correct method;
- compare wrong versus right;
- summarize a method card;
- give common traps.

Peter Zhou adaptation:

- Make this the stable shape of `ExplanationArtifact`.
- Re-read the wrong-question crop during explanation, because diagram-heavy geometry/physics questions need visual re-interpretation.
- Avoid pure text when a visual or stepwise explanation is needed, but do not require a full rich HTML page for every mistake.

### Practice Layout

Borrow the K12 three-level practice idea:

- basic consolidation;
- ability improvement;
- challenge/transfer.

Peter Zhou adaptation:

- Render printable PDF correction papers, not Word files.
- Mix original redo and generated similar practice in one `CorrectionPaper`.
- Keep answer keys out of the student-facing PDF.
- Store durable correction-paper generated non-original practice as `PracticeQuestionRecord`, not as loose text. Inline explanation-page practice can remain a submitted answer-bundle snapshot and does not need long-lived practice ids.

### Video Recommendation Guidance

Borrow video search templates and screening criteria from `video_resources.md`:

- search by subject, grade/stage, and knowledge tag;
- prefer clear explanations, correct level, focused topic, and reliable source;
- store title, URL, source, reason, and retrieval time.

Peter Zhou adaptation:

- Video recommendation is optional and verified at explanation time.
- Never invent links.
- Empty `video_recommendations` is acceptable when no reliable recommendation is found.

### What Not To Borrow From K12

Do not borrow:

- OCR as a recognition path;
- `.workbuddy/memory/MEMORY.md` persistence;
- a single oversized `SKILL.md`;
- mandatory video recommendations regardless of search quality;
- automatic dependency installation as a hidden side effect;
- Word document output as the main correction-paper format;
- the narrow hard-coded math question generator as content.

## Borrow From TeachAny

### Skill Architecture

Borrow the progressive-disclosure pattern:

- a short top-level skill that routes intent;
- satellite references for heavy instructions;
- scripts for deterministic operations;
- templates for repeatable artifacts.

Peter Zhou adaptation:

- Build a navigator skill plus focused subskills.
- Put schemas, prompts, page templates, and validation rules in references or scripts, not inside one giant skill.
- Avoid TeachAny's full publishing and community workflow.

### Knowledge Context Package

Borrow the KCP shape from `knowledge_context.py`, `knowledge_layer.py`, and the example `knowledge-context.json`:

- topic / subject / stage;
- curriculum or source excerpts;
- exercises;
- common errors;
- prerequisites;
- extends/leads-to;
- gaps and fallback flags.

Peter Zhou adaptation:

- Use a lightweight local `KnowledgeContext` for existing tag-level `KnowledgePage` generation, and use `KnowledgeModuleContext` for deeper system-topic learning.
- Fill `KnowledgeModuleContext` from current wrong questions, knowledge tags, source wrong-question evidence, common mistake clusters, and agent-generated structured analysis.
- Require TeachAny-style depth for `KnowledgeModuleContext`: at least three knowledge atoms, ABT framing, problem anchors, ConcepTest distractor diagnosis, scaffolded examples, Bloom-level transfer tasks, and explicit gaps.
- Do not require TeachAny's full 2394-node courseware registry or remote node tree.
- Do not build a separate learning-session table.

### Knowledge Page Design

Borrow TeachAny's first-principles page pattern:

- problem anchor;
- learner/profile assumptions;
- prerequisite check;
- concept decomposition;
- scaffolded worked example;
- ConcepTest-style concept check;
- common error diagnosis;
- summary and transfer question.

Peter Zhou adaptation:

- Generate archived reusable `KnowledgePage` HTML under `data/knowledge-pages/<subject>/<normalized_tag>/index.html`.
- Reuse an existing page for the same normalized subject/tag by default.
- For larger topics, generate a `KnowledgeModuleContext` first and then render a richer deep module under `data/knowledge-modules/<subject>/<normalized_topic>/`.
- Use related wrong-question crops/examples when available.
- Keep pages local; no publishing, gallery, feedback password, TTS, or knowledge-tree registration.

### Dynamic Card Courseware

Borrow TeachAny's source contracts, Phase 1 planning discipline, section hints, interaction sections, concept checks, adaptive branches, and validation gates, but do not copy its long slide/page deck as Peter Zhou's final deep-learning surface.

Peter Zhou adaptation:

- Render deep knowledge modules as dynamic card HTML: one board per learning beat, each with a visible motion rail or concrete interaction.
- Every card should make the concept move through video-like explanation: use frame-by-frame storyboards, captions, play/pause controls, and a visible timeline. Formula/structure cards should show the transformation across separate frames; decorative floating, breathing, or hover effects do not satisfy the animation requirement.
- Keep research/source-audit material in `context.json` and `courseware-metadata.json`; do not display it to the student.
- Merge supporting structures when possible: five-lens thinking can live inside the 7-minute path, and core teaching cards can live inside the core model card instead of becoming separate long pages.
- Preserve TeachAny's required review-section contract through local validation: pretest, core module, scaffold, ConcepTest, main interaction, adaptive branches, synthesis/transfer, posttest, and summary.

### Assessment and Practice Quality

Borrow `guides/assessment.md` and the validation checks from `validate-courseware.cjs`:

- cover multiple Bloom levels;
- use distractors to diagnose common errors;
- provide diagnostic feedback rather than only right/wrong;
- include rubrics for open-ended work;
- use three-level practice.

Peter Zhou adaptation:

- Apply these rules to generated similar-practice questions and printable correction papers.
- A generated question should state its target knowledge tags, linked wrong-question ids, expected answer, grading notes, and difficulty tier.
- Returned-paper grading should produce actionable notes before scripts update attempts/counters.

### HTML Templates and Interactions

Borrow lightweight pieces from TeachAny templates:

- `content-section-templates-v2.html` for pretest, scaffolded example, ConcepTest, canvas interaction, adaptive branch, summary;
- `course-skeleton-v2.html` for slide/page structure when a rich page is useful;
- `course-skeleton.html` for a continuous simpler page;
- `manifest-template.json` as inspiration for page metadata.

Peter Zhou adaptation:

- Create smaller Peter Zhou templates rather than copying TeachAny wholesale.
- Explanation pages and knowledge pages should be useful locally without TeachAny brand, TTS, AI tutor, gallery, or publish scripts.
- Validation should check local asset links, no placeholders, visible interactions, and section completeness.

Implementation update (#15):

- Selected MIT-licensed TeachAny source files are now vendored under `skills/peter-zhou/references/teachany-source/` with `LICENSE`, `NOTICE.md`, and `manifest.json`. This keeps the actual upstream Phase 1 contract, content-richness standard, interaction/assessment guides, examples, v2 skeleton, v2 content templates, validator script, and math/animation tool references available inside the Peter Zhou skill.
- `manifest.json` records each vendored original asset's upstream path, local path, role, `copy_mode=verbatim`, and sha256. `knowledge_learning.py audit-teachany-source --json` verifies the manifest, MIT license, paths, copy mode, and hashes; `smoke_test.py` runs this audit before the deterministic workflow.
- `course-skeleton-v2.html` is adapted as a local Peter Zhou paged-courseware model: `slide-page`, page progress, page count, side navigation, play/browse behavior, and mobile stacking are preserved conceptually while the style remains Minecraft/Peter Zhou.
- `content-section-templates-v2.html` is adapted into local section renderers for problem anchor, pretest, ABT/core model, five-lens deep understanding, main interaction, scaffolded example, ConcepTest, adaptive branches, Level 1/2/3 transfer, posttest, summary, and wrong-question evidence.
- `teachany-section-hints.js/css` is reimplemented as local `peter-zhou-section-hints.js/css`, reading `data-tsh` and `section-hints.json` without TeachAny branding.
- `teachany-tutor-card.js/css` is reimplemented as local `peter-zhou-tutor-card.js/css`, but it only prepares suggested prompts for the agent. It does not run a browser-side model adapter and does not include API keys.
- `knowledge_learning.py audit-teachany-source --json` now extracts source contracts from the vendored Phase 1 checklist, v2 course skeleton, and v2 content-section template; `validate-courseware` requires the rendered page to satisfy those source contracts for review-style modules.
- The default review/math main interaction is no longer a prose-only card. It includes a clickable SVG branch map with synchronized controls and diagnostic feedback, satisfying TeachAny's rule that the main interaction must change student judgment or produce feedback.
- `validate-courseware.cjs` is adapted as `knowledge_learning.py validate-courseware`, a local quality gate for placeholders, brand leakage, local assets, problem anchors, pre/post checks, five lenses, interactive SVG/main interaction, ConcepTest diagnoses, adaptive branches, Level 1/2/3 practice, source-contract coverage, and card density.
- TeachAny AI tutor runtime, TTS/audio player, feedback-password flow, Gallery publishing, remote knowledge graph, and publish/finalize scripts remain intentionally excluded.

### Visual and Simulation Tool Choices

Borrow TeachAny's subject-specific interaction choices:

- math geometry/graphs: GeoGebra, Desmos, Canvas, p5, or Manim-style rendered derivation;
- physics: PhET-style simulation, Matter.js, Canvas, or simple live parameter controls;
- chemistry: 3Dmol/JSmol-style molecular visualization when needed;
- language subjects: text annotation, sentence transformation, dialogue cards, structured writing scaffolds.

Peter Zhou adaptation:

- Use these only for optional `ExplanationPage` or `KnowledgePage`, not for core JSON ingestion.
- Re-verify external iframe or video/resource URLs at generation time because those links are time-sensitive.
- Prefer local/simple Canvas interactions when the concept can be taught without network dependencies.

### Validation and Doctor Scripts

Borrow the validation mindset from:

- `validate-courseware.cjs`;
- `check_baseline.sh`;
- `check_images.sh`;
- `preflight-check.py`;
- `preflight-publish.py`;
- `audit-kcp-gaps.py`.

Peter Zhou adaptation:

- Build read-only `doctor` checks for dependencies and environment.
- Build page validators for `ExplanationPage` and `KnowledgePage`.
- Build JSON validators for `RecognitionResult`, mistake bank, practice records, and correction-paper metadata.
- Do not auto-install dependencies or mutate global environment without an explicit command.

### Packaging Hygiene

Borrow a small amount from TeachAny's `.skillignore`, sparse-checkout presets, and release workflow:

- keep reference projects and generated artifacts out of the skill package;
- package only the navigator/subskills, references, scripts, and templates needed at runtime;
- exclude debug runs, caches, rendered intermediate pages, and local data.

Peter Zhou adaptation:

- Add Peter Zhou's own package-ignore rules when the skill directory exists.
- Do not borrow TeachAny's GitHub Pages release/deploy workflow or community upload flow.

### What Not To Borrow From TeachAny

Do not borrow:

- mandatory TTS/audio generation;
- mandatory video generation;
- mandatory AI tutor floating module;
- mandatory knowledge graph and 12-page slide baseline;
- gallery/community publishing;
- GitHub Pages deployment;
- feedback password workflow;
- automatic skill self-update;
- large image registry and hero-generation pipeline;
- remote courseware repository assumptions;
- full map/history publishing machinery for the initial default subjects;
- any runtime dependency on TeachAny's private courseware tree.

## Newly Registered Interaction References

### JSXGraph

Potential fit:

- interactive geometry construction, function plotting, charts, and math visualization in browser;
- draggable points, dynamic constraints, graph updates, and multi-touch interaction;
- local SVG/Canvas rendering that can support formula/geometry explanation cards without depending on remote iframes.

Peter Zhou adaptation:

- Use as a candidate tool for math-heavy `ExplanationPage` and `KnowledgeModule` interactions, especially geometry, coordinate systems, functions, and parameterized constructions.
- Prefer locally packaged/minimal usage if adopted; keep generated pages self-contained where possible.
- Keep the current JSON record model unchanged. JSXGraph is only a rendering/interaction candidate, not a persistence model.
- Review examples under `.reference-projects/jsxgraph/examples/` before deciding the exact template API.

Boundary:

- JSXGraph is dual licensed MIT/LGPL. If source or distributed files are copied into the skill package, preserve the selected license notices and choose the MIT path when possible.
- Do not make JSXGraph mandatory for all math pages; use simple SVG/Canvas when that is enough.

### Physics Notebook

Potential fit:

- vanilla JavaScript physics concept pages with Canvas simulations, MathJax formulas, sliders, responsive layout, and concept-page conventions;
- mechanics, waves/optics, electromagnetism examples that map well to Peter Zhou physics knowledge modules;
- `CONCEPT_PATTERN.md` and `STYLE_GUIDE.md` may be useful for structuring generated physics interactions after detailed review.

Peter Zhou adaptation:

- Borrow simulation-page patterns for physics `KnowledgeModule` cards: one concept, one clear parameterized visual, one formula block, and student-controlled sliders.
- Reuse the architectural idea of small concept-specific visual classes, but adapt the UI to Peter Zhou's Minecraft/pixel teaching style.
- Keep browser-side AI-assistant links out of Peter Zhou pages; our workflow remains agent-driven.
- Use Physics Notebook as reference for physics animation grammar, not as a runtime dependency.

Boundary:

- Physics Notebook is MIT licensed. If concrete code is copied later, preserve the required notice.
- Do not adopt its full homepage/library structure, theme system, or external assistant-button model unless explicitly needed.

## License Boundary

TeachAny's root repository files describe a dual-license model, while the nested `teachany/` skill directory includes an MIT license plus asset attribution notes. To keep Peter Zhou clean:

- Prefer reimplementing small local templates, scripts, and validators from the borrowed ideas instead of copying full files.
- If a future implementation copies a concrete MIT-licensed snippet from `teachany/`, preserve required copyright/license notices.
- Do not copy TeachAny root-level courseware, registry, image-vault, map assets, or branded materials into Peter Zhou without a separate licensing decision.
- K12 Smart Teacher does not provide a useful license boundary in the current local reference; treat it as inspiration, not source to copy.

## Proposed Peter Zhou Skill Layout

Use this as the target tracked layout when skill implementation begins:

```text
skills/peter-zhou/
  SKILL.md                         # navigator only
  recognition/SKILL.md             # source manifest -> RecognitionResult
  mistake-bank/SKILL.md            # review, confirm, persist/query mistake records
  explanation/SKILL.md             # ExplanationArtifact and optional ExplanationPage
  correction-practice/SKILL.md     # printable PDFs, returned-paper grading
  knowledge-learning/SKILL.md      # reusable KnowledgePage
  overview/SKILL.md                # computed reports
  references/
    schema.md
    recognition-vision.md
    subject-stage-clues.md
    teaching-patterns.md
    practice-quality.md
    knowledge-page-template.md
    video-recommendations.md
  scripts/
    source_queue.py
    render_pdf_pages.py
    validate_recognition_result.py
    persist_mistakes.py
    crop_mistakes.py
    generate_correction_pdf.py
    record_attempts.py
    render_knowledge_page.py
    validate_html_page.py
    overview_report.py
    doctor.py
  templates/
    correction-paper.html
    knowledge-page.html
    explanation-page.html
```

The names may change during implementation, but the boundaries should stay: agent-owned vision/teaching judgment, script-owned persistence/rendering/validation.

## File-Level Borrowing Notes

### K12 Smart Teacher

| File | Borrow | Do Not Borrow |
| --- | --- | --- |
| `SKILL.md` | Learning loop, first-use profile idea, mistake explanation checklist, three-tier practice, learning report idea | Monolithic skill, `.workbuddy` memory, OCR, mandatory videos, Word-first output |
| `README.md` | Product positioning and "mistake analysis -> explanation -> practice" flow | Install/platform docs |
| `references/subject_identification.md` | Subject/stage clues and topic indicators | OCR steps and broad nine-subject scope as baseline |
| `references/math_knowledge.md` | Knowledge reference format: concepts, common mistakes, examples | Treating it as complete middle-school data |
| `references/video_resources.md` | Search templates, screening criteria, recommendation fields | "Must recommend 1-2 videos" rule |
| `scripts/generate_paper.py` | Three-level practice output shape | Hard-coded narrow question bank and JSON-only paper generation |
| `scripts/quick_setup.py` | Dependency check/doctor pattern | Auto-install side effects, OCR dependencies |
| `scripts/setup_dependencies.sh` | Dependency list as a warning source | Global install behavior |

### TeachAny Core

| File/Family | Borrow | Do Not Borrow |
| --- | --- | --- |
| Root `SKILL.md`, `SKILL_CN.md` | Pointer skill and progressive disclosure | Full TeachAny identity/branding |
| `teachany/SKILL.md` | Routing table, Phase 1 planning, template-first workflow | Full courseware/publish workflow |
| `teachany/RULES.md` | Template-first, real validation, no placeholders | Mandatory TTS/KG/publish rules |
| `references/phase1-checklist.md` | KnowledgePage plan fields: learner, problem anchor, interaction, assessment | Blocking every lightweight page on full TeachAny planning |
| `guides/assessment.md` | Bloom levels, diagnostic distractors, open-task rubrics | Courseware-specific homework packaging |
| `guides/project-based.md` | Problem-chain and first-principles decomposition | Full PBL project tracking |
| `guides/interaction-patterns.md` | Interaction choice by subject and attention reset ideas | AI multimodal zone as mandatory |
| `guides/examples.md` | Example structure for math/history/English pages | Specific example content |
| `docs/content-richness-standards.md` | KCP minimum quality: excerpts, examples, common errors, no placeholders | TeachAny-specific coverage metrics |
| `phases/workflow.md` | Define -> knowledge context -> plan -> build -> validate | Publish and feedback gates |
| `validate-courseware.cjs` | HTML validation checks for local assets, ABT/problem anchor, feedback, Bloom, no placeholders | TTS/video/KG as mandatory checks |
| `check_baseline.sh` | Additional baseline ideas and KCP checks | 12-slide/TTS/image-count requirements |
| `knowledge_layer.py`, `knowledge_context.py` | KCP structure and lookup/audit functions | Remote Courseware dependency |
| `find_nodes.py` | Alias normalization and fuzzy knowledge-tag lookup | TeachAny node id as required field |
| `content-section-templates*.html` | Reusable learning sections | Full template with all sections mandatory |
| `course-skeleton*.html` | Optional page skeleton patterns | TeachAny brand/modules and external assets |
| `manifest-template.json` | Page metadata shape | Feedback, TTS, registry fields |
| `tech/*.md` | Subject-specific interaction/resource selection | Unverified external resources as permanent assumptions |
| install/release/sparse files | Packaging hygiene and keeping skill packages light | TeachAny release, update, mirror, and deployment workflow |
| publish/community scripts | Safety/checklist ideas only | Any automatic upload/publish behavior |

### Ian Xiaohei Illustrations

| File/Family | Borrow | Do Not Borrow |
| --- | --- | --- |
| `SKILL.md` | One-image-per-concept workflow, shot-list discipline, direct image generation when requested | Article/blog-only positioning and default 4-8 images |
| `references/style-dna.md` | Pure white hand-drawn style, sparse red/orange/blue handwritten labels, strong whitespace, not PPT/courseware | Any requirement that makes the page a generic article illustration instead of a teaching artifact |
| `references/xiaohei-ip.md` | Xiaohei as a black solid creature with white dot eyes, thin legs, blank serious expression, doing the core action | Cute mascot behavior, glasses-wearing Xiaojing variant, decorative standing character |
| `references/composition-patterns.md` | Small comic storyboard, concept metaphor, Xiaohei action verbs, anti-copy rules | Reusing existing example compositions by default |
| `references/prompt-template.md` | Prompt structure with theme, core idea, composition, elements, and Chinese labels generated inside the image | Blank-label generation followed by local text overlay |
| `references/qa-checklist.md` | Readability/style checks and regeneration/editing loop for bad labels or weak Xiaohei action | Accepting unreadable Chinese text or compensating with side captions |

Peter Zhou adaptation:

- Add `xiaohei-illustration/` as a child skill.
- Generate one default `root_cause_portrait` comic for detailed explanations, not multiple decorative images.
- The comic should make the student's wrong thinking visible and include generated-in-image Chinese labels.
- Use `explain_mistake.py build-xiaohei-prompt` to turn an `ExplanationArtifact` into a dedicated image prompt.
- Attach final assets through `explain_mistake.py attach-xiaohei-image`; scripts remain the source of truth for JSON updates.

## Implementation Consequences

- Peter Zhou should start by writing a small navigator skill and subskills, not a fully featured app.
- The first executable slice should be ingestion/recognition schema and scripted persistence because wrong-question recognition is the core risk.
- Explanation and knowledge pages should be generated from local templates after JSON schemas are stable.
- Video/search/resource recommendations must be verified at use time.
- Validators should be implemented early; they are the main way to keep agent-generated JSON and HTML from drifting.
