# POC: Vision Recognition From PDF vs Rendered Images

Date: 2026-06-21

Sample file: a local representative two-page handwritten paper (not tracked)

## Question

Can Peter Zhou send a PDF directly to a model for visual understanding, or should it first render PDF pages to PNG/JPEG images?

## Local Finding

For this Codex POC, the reliable path is:

1. Render PDF pages to high-resolution images with Poppler.
2. Send page images to the vision model.
3. Ask the model to identify teacher correction marks and student handwriting from the visual page.

The sample PDF is a 2-page scanned/photo-style PDF. Rendering it at 220 DPI produced:

- `tmp/pdfs/img_2026620_152551/page-1.png`
- `tmp/pdfs/img_2026620_152551/page-2.png`

This path avoids OCR and preserves handwriting, teacher red marks, and page layout.

## Direct PDF Input Assessment

Use rendered images as the default product path. Direct PDF input may be supported by some providers through separate document/file APIs, but provider support is inconsistent and may not preserve the same visual semantics as page-image analysis.

Provider notes from official docs:

- Volcengine Ark has separate image understanding, document understanding, and file input docs. Its image-understanding examples accept image URLs or base64 image data.
- DashScope visual understanding docs describe image/video inputs and local file upload by base64 or path; the visual path is framed around image/video, not arbitrary PDF-as-image input.
- MiniMax docs list file management support for PDF documents, but that is not the same as confirming MiniMax-M3 vision chat accepts raw PDF pages as visual input through OpenAI-compatible chat.

Conclusion: Peter Zhou should normalize PDF to ordered page images before recognition. A future adapter can add provider-specific direct-PDF support only after measured accuracy proves it handles scanned handwriting and teacher marks correctly.

## My Vision Baseline On The Sample

Marked wrong by teacher red cross:

| Page | Question | Student answer | Confidence | Notes |
| ---- | -------- | -------------- | ---------- | ----- |
| 1 | 1 | likely `C` or `D` | low | The answer letter is partly obscured by a red cross and should be marked `needs_review`. |
| 1 | 2 | `A` | high | Answer in parentheses is crossed out. |
| 1 | 3 | `D` | high | Answer in parentheses is crossed out. |
| 1 | 4 | `D` | high | Answer in parentheses is crossed out. |
| 1 | 7 | `4` | high | Fill-in answer is crossed out. |
| 1 | 8 | `v = 4` | high | Fill-in answer is crossed out. |

Not classified as wrong from teacher marking:

- Question 5: answer appears to be `130°`, marked with a red check.
- Question 6: answer appears to be `2`, marked with a red check.
- Questions 9 and 10: solution areas are marked with red checks.
- Question 11: no clear final teacher red cross was visible in the inspected image.

## External Model Run

Run date: 2026-06-21

Input modes tested:

- Rendered PNG pages through OpenAI-compatible `image_url` content.
- Direct PDF data URL through the same `image_url` content shape.

| Provider/model | Base URL | Input | Result |
| -------------- | -------- | ----- | ------ |
| Ark `doubao-seed-2.0-pro` | `https://ark.cn-beijing.volces.com/api/plan/v3` | rendered PNG pages, 120 DPI, `max_tokens=8192` | HTTP 200, successful recognition. |
| Ark `doubao-seed-2.0-pro` | `https://ark.cn-beijing.volces.com/api/plan/v3` | direct PDF data URL | HTTP 400 `InvalidParameter`. |
| Ark `minimax-m3` | `https://ark.cn-beijing.volces.com/api/plan/v3` | rendered PNG pages, 80 DPI, `max_tokens=8192` | HTTP 200, successful recognition. |
| Ark `minimax-m3` | `https://ark.cn-beijing.volces.com/api/plan/v3` | direct PDF data URL | HTTP 400 `InvalidParameter`. |
| DashScope `qwen3.6-plus` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | rendered PNG pages, 80 DPI, `max_tokens=4096` | HTTP 200, successful recognition. |
| DashScope `qwen3.6-plus` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | direct PDF data URL | HTTP 400, `The image format is illegal and cannot be opened`. |

Accuracy summary on rendered PNG pages:

- All three successful external runs identified the same wrong-question set: `1`, `2`, `3`, `4`, `7`, `8`.
- Student answers consistently identified: question `1` as `C`, question `2` as `A`, question `3` as `D`, question `4` as `D`, question `7` as `4`, question `8` as `4`.
- All three treated `5`, `6`, `9`, and `10` as checked/not wrong.
- `11` was treated as unclear or not wrong because no clear teacher red cross was visible.

Operational findings:

- Direct PDF-as-`image_url` is not viable for these tested compatible APIs.
- Reasoning-heavy models can return empty content if `max_tokens` is too low because tokens are consumed by hidden reasoning. Ark Doubao and MiniMax needed `max_tokens=8192` for this prompt.
- Large rendered pages can time out. In this sample, 80 DPI was enough for MiniMax M3 and Qwen to identify wrong questions; 120 DPI worked for Doubao. Production should prefer page-level calls with adaptive image sizing instead of one large multi-page request.

## Model Routing Decision

Default recognition should use the native vision capability of the agent currently running the skill. This keeps the primary workflow local to the assistant's visual understanding path and avoids unnecessary external API calls.

Use Ark `doubao-seed-2.0-pro` as the preferred external review/fallback model when:

- the running agent has no usable image input;
- the user explicitly asks for external-model verification.

The product should still apply deterministic safety rules on top of model confidence. For example, if teacher red ink overlaps the student's answer, mark `needs_review=true` even when multiple models agree on the same answer.

## Repro Script

Run without secrets:

```bash
python3 scripts/poc_vision_pdf_vs_image.py \
  --pdf /absolute/path/to/sample.pdf \
  --dry-run
```

Run external provider tests after setting keys securely in the shell environment:

```bash
export ARK_API_KEY=...
export DASHSCOPE_API_KEY=...

python3 scripts/poc_vision_pdf_vs_image.py \
  --pdf /absolute/path/to/sample.pdf
```

The script tests two input modes for each configured provider:

- rendered PNG pages through `image_url` data URLs
- direct PDF data URL through the same OpenAI-compatible chat shape

Expected result: rendered PNG pages should be the primary compatible path; direct PDF may fail or require provider-specific file/document APIs.

## Security Note

Do not commit API keys. The POC script reads keys only from environment variables and does not print or store secret values.

## References

- Volcengine Ark image understanding: https://www.volcengine.com/docs/82379/1362931
- Volcengine Ark document understanding: https://www.volcengine.com/docs/82379/1902647
- Volcengine Ark OpenAI compatibility: https://www.volcengine.com/docs/82379/1330626
- DashScope visual understanding: https://www.alibabacloud.com/help/en/model-studio/vision
- MiniMax API overview and file management: https://platform.minimax.io/docs/api-reference/api-overview
