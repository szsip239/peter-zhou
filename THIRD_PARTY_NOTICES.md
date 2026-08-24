# Third-Party Notices

Peter Zhou's original software is licensed under the repository-level MIT License. The following packaged source assets and data are excluded from that grant and retain their upstream licenses.

## TeachAny

- Upstream: `weponusa/teachany`
- Packaged location: `skills/peter-zhou/references/teachany-source/`
- License: MIT
- Use: selected teaching contracts, templates, validators, and animation guidance adapted by Peter Zhou
- Full notice and license: `skills/peter-zhou/references/teachany-source/NOTICE.md` and `LICENSE`

## Marble OS Taxonomy

- Upstream: `withmarbleapp/os-taxonomy`
- Packaged location: `skills/peter-zhou/references/knowledge-graph-source/os-taxonomy/`
- Database license: ODbL 1.0
- Authored content license: CC BY-SA 4.0
- Use: knowledge-topic and prerequisite schema/source contracts
- Full licenses and provenance are retained in the packaged directory.

## K12-KGraph

- Upstream: `haolpku/K12-Dataset`
- Packaged location: `skills/peter-zhou/references/knowledge-graph-source/k12-kgraph/`
- Dataset license: CC BY-NC-SA 4.0
- Source-code license: MIT
- Use: Chinese junior-high mathematics graph data, extraction contracts, and candidate exercise data
- Full licenses are retained as `LICENSE` and `LICENSE-CODE` in the packaged directory.

## Normalized Knowledge-Graph Assets

`skills/peter-zhou/references/knowledge-graph/math-junior-high/` contains deterministic normalized graph and exercise assets derived from the source materials above. These data assets are not relicensed under Peter Zhou's MIT License. In particular, K12-KGraph-derived material remains subject to CC BY-NC-SA 4.0, including its non-commercial and share-alike terms.

The exact upstream revisions, file roles, hashes, and license identifiers are recorded in:

- `skills/peter-zhou/references/knowledge-graph-source/manifest.json`
- `skills/peter-zhou/references/knowledge-graph/math-junior-high/manifest.json`

## MathJax

- Upstream: `mathjax/MathJax-src`, npm package `mathjax@3.2.2`
- Packaged location: `clients/android-tv/app/src/main/assets/runtime/mathjax/tex-svg.js`
- License: Apache-2.0
- Use: offline TeX-to-SVG formula rendering inside the embedded Android TV WebView
- Full license: `clients/android-tv/app/src/main/assets/runtime/mathjax/LICENSE`
