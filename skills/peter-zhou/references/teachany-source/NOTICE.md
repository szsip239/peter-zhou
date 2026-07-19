# TeachAny Source Assets Vendored For Peter Zhou

This directory contains selected source files copied from the local reference project:

`.reference-projects/teachany/teachany/` in the local development checkout

These files are vendored so Peter Zhou's KnowledgeModule courseware work can reference concrete TeachAny contracts, templates, and validators instead of relying only on a prose summary.

## License

The copied files come from TeachAny's nested `teachany/` skill directory, which includes the MIT license copied here as `LICENSE`.

Copyright remains with the upstream TeachAny author/contributors. Keep the MIT license with these copied files.

## Copied Files

- `references/phase1-checklist.md`
- `docs/content-richness-standards.md`
- `guides/interaction-patterns.md`
- `guides/assessment.md`
- `guides/examples.md`
- `templates/course-skeleton-v2.html`
- `templates/content-section-templates-v2.html`
- `scripts/validate-courseware.cjs`
- `tech/math-animations.md`
- `tech/animation-toolchain.md`

## Runtime Boundary

Peter Zhou does not load these files directly in the browser. The runtime renderer in `scripts/knowledge_learning.py` adapts their contracts into local static HTML with Peter Zhou's Minecraft visual style.

TeachAny root-level assets such as `assets/scripts/ai-tutor.js`, `teachany-section-hints.js`, `teachany-tutor-card.js`, TTS modules, Gallery/publish scripts, and remote knowledge-graph runtime are not copied here because they are outside the nested MIT skill directory or bring runtime behaviors that Peter Zhou intentionally excludes.
