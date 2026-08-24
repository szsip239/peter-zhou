---
name: peter-zhou-explanation
description: Generate structured wrong-question explanations and rich local teaching pages. Use for ExplanationArtifact caching, crop re-interpretation, Xiaohei-style teaching illustration plans, verified optional video recommendations, and TeachAny-style local ExplanationPage output.
---

# Explanation

Use this subskill when the user asks why a wrong question is wrong or how to solve it.

Core contract:

- Use `scripts/workflow.py start --kind mistake_explanation --wrong-question-id <id>` for the normal path. It reuses an existing archived HTML page without a model call, otherwise stops for one bounded `explanation_draft.v2` task and one default Xiaohei image task.
- Load the `RawMistakeRecord` and its crop image.
- Check `scripts/learning_profile.py show --data-dir <dir> --json` when personalization would help. If no profile exists, ask the short first-use interview through `scripts/learning_profile.py interview-prompt --json` and persist with `learning_profile.py upsert`; do not block the explanation if the user skips it.
- Use `scripts/explain_mistake.py build-prompt`. The workflow attaches the actual crop as an Agent image input and includes only a script-projected `explanation_evidence.v1`; do not send the full `RawMistakeRecord`.
- Re-interpret the visual crop and compare with the recognition-time lightweight analysis.
- Return only `explanation_draft.v2`. Do not duplicate the durable nine-section archive shape, generated-asset index, optional-task list, video list, or HTML reference. `cache-artifact` deterministically maps the compact draft to the existing `ExplanationArtifact` contract and remains the only durable writer.
- Generate student-facing Chinese teaching content by default unless the user asks for another language.
- Keep explanations concise. Prefer short diagnostic sentences and compact checklists over long prose paragraphs.
- Every explanation must first name the core knowledge point from the examiner's perspective, then explain how this specific question tests that point. Store this in `core_concept_analysis`, including `first_principle` and `invariant_across_variants` so the student can see the same essence through different surface variants.
- In `找错因`, reconstruct the student's likely wrong solving path from the visible answer/work: what they probably did, what rule or shortcut they misapplied, why that path may have looked reasonable, and what concrete check would have caught it.
- Include TeachAny-style low-cost teaching structure by default: `teaching_sequence[]`, `interactive_checks[]`, and `dynamic_visual_plan` when a staged visual explanation would help. `teaching_sequence[]` is source material for dynamic demos or fallback only; do not render it as a long separate explanation when a dynamic visual exists.
- Include one default original-Xiaohei teaching comic for the analysis/root-cause block. Read `../xiaohei-illustration/SKILL.md` before generating the bitmap. It should be a 16:9 multi-panel storyboard, not a single mascot scene: several Xiaohei actions, arrows/paths, and short Chinese handwritten labels should carry the core mistake diagnosis inside the image itself. Generate this bitmap by default before rendering the final HTML, attach it with `scripts/explain_mistake.py attach-xiaohei-image`, and do not scatter Xiaohei illustrations or duplicate side captions across every section.
- If the image backend is unavailable, use the workflow-provided `--skip-optional-asset` path. Preserve the Xiaohei prompt/shot list in the archived artifact and render the teaching page without a synthetic placeholder; never block the whole explanation or fabricate an image reference.
- Cache the mapped `ExplanationArtifact` by subject with `scripts/explain_mistake.py cache-artifact`. Reuse the existing archived explanation for a wrong question by default; use `--regenerate` only when the user explicitly asks to regenerate. Historical full-shape candidates remain accepted for compatibility, but new Agent runs must use `explanation_draft.v2`.
- Keep generated materials archived through `ExplanationArtifact.generated_assets`. HTML pages, generated illustration images, dynamic visuals, and subject diagrams should be appended as generated assets instead of being treated as disposable temp output.
- Use `optional_generation_tasks` for high-cost follow-up material only: dynamic visuals beyond the default, subject diagram generation/redraw, knowledge-page generation, or video search. Default Xiaohei generation is not optional.
- Leave `video_recommendations` empty by default. Only add videos when the user explicitly asks, and verify each recommendation at generation time; never invent links.
- Generate rich local HTML by default with `scripts/explain_mistake.py render-page`.
- `render-page` must first project the archive into script-owned `explanation_student_view.v1`; templates render that student view, not every `ExplanationArtifact` field. Do not expose ids, schema keys, asset kinds, model metadata, or process text.
- Keep four clickable stages (`看原题`, `找错因`, `搭正解`, `练一下`). Show clean canonical context/stem and the student's answer first, then a full-width crop that opens at native size.
- In `找错因`, use two desktop columns: core knowledge point + examiner intent + first principle on the left; reconstructed wrong path + missing check on the right. Put one full-width, click-to-open Xiaohei comic below them. Mobile uses the same blocks in one ordered column.
- In `搭正解`, show the canonical answer once. If a generated dynamic visual exists, show it instead of duplicating the textual sequence; otherwise show only 2-4 concise solution steps. Render a subject diagram only when the generated asset actually exists. Never render dynamic-plan or missing-asset placeholders as teaching content.
- In `练一下`, show the reusable trap/check logic beside 2-3 real `transfer_practice_questions`. Do not repeat the first principle, invent filler questions, or add another Xiaohei illustration.
- Explanation-page answers download as answer-free `AnswerSubmissionBundle` JSON. Only answered items are submitted. Page and grader share explicit keys when present and deterministic positional keys (`transfer-0001`, `check-0001`) otherwise. Import, prepare, and apply through `scripts/submission_intake.py`; script-confirmed matches need no Agent call, unresolved answers still do. A correct linked item awards `1.0` through the normal mastery path.
- On desktop and wide screens, use the available canvas for the media column so subject diagrams and embedded teaching HTML are readable without zooming or scrolling inside the frame.
- Render mathematical expressions from `formula_latex[]` as LaTeX in the HTML page, with MathJax enhancement and a local formatted fallback. Common inline notation (`^`, `_`, `\frac`, `\pm`, `\le`, `\ge`) should still be rendered readably in prose where the local renderer supports it.
- If image generation is unavailable, persist the illustration shot list and prompts instead of blocking the explanation.
