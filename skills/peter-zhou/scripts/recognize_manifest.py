#!/usr/bin/env python3
"""Recognition prompt and canonical result selection for Peter Zhou."""

from __future__ import annotations

import argparse
import base64
import io
import json
import mimetypes
import os
import sys
import urllib.error
from pathlib import Path
from typing import Any
from urllib import request

from json_store import atomic_write_json
from validate_record import ValidationError, load_json, validate_recognition_result


MAX_IMAGE_BYTES = 9 * 1024 * 1024
MAX_FALLBACK_IMAGE_WIDTH = 2400
DEFAULT_REQUEST_TIMEOUT_SECONDS = 240
ALLOWED_SUBJECTS = [
    "math",
    "physics",
    "chemistry",
    "english",
    "chinese",
    "history",
    "politics",
    "biology",
    "geography",
    "unknown",
]
SUBJECT_ALIASES = {
    "数学": "math",
    "math": "math",
    "物理": "physics",
    "physics": "physics",
    "化学": "chemistry",
    "chemistry": "chemistry",
    "英语": "english",
    "英文": "english",
    "english": "english",
    "语文": "chinese",
    "中文": "chinese",
    "chinese": "chinese",
    "历史": "history",
    "history": "history",
    "道法": "politics",
    "政治": "politics",
    "politics": "politics",
    "生物": "biology",
    "biology": "biology",
    "地理": "geography",
    "geography": "geography",
    "unknown": "unknown",
    "未知": "unknown",
}


def build_response_format() -> dict[str, Any]:
    subject_property = {"type": "string", "enum": ALLOWED_SUBJECTS}
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "peter_zhou_recognition_result",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "source_file_name",
                    "paper_id",
                    "paper_name",
                    "paper_date",
                    "subject",
                    "model",
                    "wrong_questions",
                ],
                "properties": {
                    "source_file_name": {"type": "string"},
                    "paper_id": {"type": "string"},
                    "paper_name": {"type": "string"},
                    "paper_date": {"type": "string"},
                    "subject": subject_property,
                    "model": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["provider", "model", "fallback_used"],
                        "properties": {
                            "provider": {"type": "string"},
                            "model": {"type": "string"},
                            "fallback_used": {"type": "boolean"},
                        },
                    },
                    "wrong_questions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "question_number",
                                "page_number",
                                "question_kind",
                                "is_wrong",
                                "crop_regions",
                                "context_text",
                                "original_question",
                                "text_marks",
                                "formula_latex",
                                "student_facing_assets",
                                "student_answer",
                                "correct_answer",
                                "simple_mistake_analysis",
                                "solution_outline",
                                "knowledge_tags",
                                "confidence",
                            ],
                            "properties": {
                                "question_number": {"type": "string"},
                                "page_number": {"type": "integer", "minimum": 0},
                                "question_kind": {"type": "string", "enum": ["text", "visual"]},
                                "is_wrong": {"type": "boolean"},
                                "crop_regions": {
                                    "type": "array",
                                    "minItems": 1,
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["page_number", "image_ref", "bbox", "description"],
                                        "properties": {
                                            "page_number": {"type": "integer", "minimum": 0},
                                            "image_ref": {"type": "string", "enum": ["document", "page"]},
                                            "crop_policy": {
                                                "type": "string",
                                                "enum": ["auto_expand", "exact_bbox"],
                                            },
                                            "bbox": {
                                                "type": "object",
                                                "additionalProperties": False,
                                                "required": ["x", "y", "width", "height"],
                                                "properties": {
                                                    "x": {"type": "integer", "minimum": 0, "maximum": 1000},
                                                    "y": {"type": "integer", "minimum": 0, "maximum": 1000},
                                                    "width": {"type": "integer", "minimum": 1, "maximum": 1000},
                                                    "height": {"type": "integer", "minimum": 1, "maximum": 1000},
                                                },
                                            },
                                            "description": {"type": "string"},
                                        },
                                    },
                                },
                                "context_text": {"type": "string"},
                                "original_question": {"type": "string"},
                                "text_marks": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["field", "text", "occurrence", "style"],
                                        "properties": {
                                            "field": {
                                                "type": "string",
                                                "enum": ["context_text", "original_question"],
                                            },
                                            "text": {"type": "string"},
                                            "occurrence": {"type": "integer", "minimum": 1},
                                            "style": {
                                                "type": "string",
                                                "enum": ["dot", "underline", "wavy_underline"],
                                            },
                                        },
                                    },
                                },
                                "formula_latex": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["text", "latex"],
                                        "properties": {
                                            "text": {"type": "string"},
                                            "latex": {"type": "string"},
                                        },
                                    },
                                },
                                "student_facing_assets": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["asset_type", "title", "content"],
                                        "properties": {
                                            "asset_type": {
                                                "type": "string",
                                                "enum": [
                                                    "diagram",
                                                    "table",
                                                    "chart",
                                                    "graph",
                                                    "geometry",
                                                    "map",
                                                    "circuit",
                                                    "figure",
                                                    "other",
                                                ],
                                            },
                                            "title": {"type": "string"},
                                            "content": {"type": "string"},
                                            "latex": {"type": "string"},
                                            "asset_regions": {
                                                "type": "array",
                                                "items": {
                                                    "type": "object",
                                                    "additionalProperties": False,
                                                    "required": ["page_number", "image_ref", "bbox", "description"],
                                                    "properties": {
                                                        "page_number": {"type": "integer", "minimum": 0},
                                                        "image_ref": {"type": "string", "enum": ["document", "page"]},
                                                        "bbox": {
                                                            "type": "object",
                                                            "additionalProperties": False,
                                                            "required": ["x", "y", "width", "height"],
                                                            "properties": {
                                                                "x": {"type": "integer", "minimum": 0, "maximum": 1000},
                                                                "y": {"type": "integer", "minimum": 0, "maximum": 1000},
                                                                "width": {"type": "integer", "minimum": 1, "maximum": 1000},
                                                                "height": {"type": "integer", "minimum": 1, "maximum": 1000},
                                                            },
                                                        },
                                                        "description": {"type": "string"},
                                                    },
                                                },
                                            },
                                        },
                                    },
                                },
                                "student_answer": {"type": "string"},
                                "correct_answer": {"type": "string"},
                                "simple_mistake_analysis": {"type": "string"},
                                "solution_outline": {"type": "string"},
                                "knowledge_tags": {
                                    "type": "array",
                                    "minItems": 1,
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["tag", "subject", "confidence"],
                                        "properties": {
                                            "tag": {"type": "string"},
                                            "subject": subject_property,
                                            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                                        },
                                    },
                                },
                                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                            },
                        },
                    },
                },
            },
        },
    }


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value


def load_runtime_env() -> None:
    env_path = Path(os.environ.get("PETER_ZHOU_ENV", "~/.peter-zhou.env")).expanduser()
    load_env_file(env_path)


def load_manifest(path: Path) -> dict[str, Any]:
    raw = load_json(path)
    if not isinstance(raw, dict):
        raise ValidationError("source manifest must be a JSON object")
    if not isinstance(raw.get("paper_id"), str) or not isinstance(raw.get("source_file_name"), str):
        raise ValidationError("source manifest requires paper_id and source_file_name")
    pages = raw.get("pages")
    if not isinstance(pages, list) or not pages:
        raise ValidationError("source manifest requires non-empty pages")
    return raw


def build_prompt(manifest: dict[str, Any]) -> str:
    document_image_path = manifest.get("document_image_path", "")
    document_image_ref = manifest.get("document_image_ref", "")
    page_lines = []
    for page in manifest["pages"]:
        if not isinstance(page, dict):
            raise ValidationError("source manifest page entries must be objects")
        page_lines.append(
            "\n".join(
                [
                    f"- page_number: {page.get('page_number')}",
                    f"  image_path: {page.get('image_path')}",
                    f"  image_ref: {page.get('image_ref')}",
                ]
            )
        )

    subject_values = ", ".join(ALLOWED_SUBJECTS)
    json_shape = json.dumps(
        {
            "source_file_name": manifest["source_file_name"],
            "paper_id": manifest["paper_id"],
            "paper_name": "recognized paper name, or empty string",
            "paper_date": "YYYY-MM-DD from file name or visible paper, or empty string",
            "subject": "one of: " + subject_values,
            "model": {
                "provider": "volcengine-ark",
                "model": "doubao-seed-2.0-pro",
                "fallback_used": True,
            },
            "wrong_questions": [
                {
                    "question_number": "visible question number, such as 一、3 or 7",
                    "page_number": 1,
                    "question_kind": "visual",
                    "is_wrong": True,
                    "crop_regions": [
                        {
                            "page_number": 1,
                            "image_ref": "page",
                            "crop_policy": "auto_expand",
                            "bbox": {"x": 80, "y": 120, "width": 420, "height": 180},
                            "description": "plain description of the page area containing the whole wrong question",
                        },
                        {
                            "page_number": 1,
                            "image_ref": "page",
                            "crop_policy": "auto_expand",
                            "bbox": {"x": 540, "y": 120, "width": 220, "height": 180},
                            "description": "related diagram/table/chart/figure for the same wrong question, if it is visually separate",
                        }
                    ],
                    "context_text": "full reading passage, dialogue, instructions, or shared stem needed to answer this question; empty string if none",
                    "original_question": "clean student-facing reconstruction of the original question, including options and any needed diagram/table/chart data in text",
                    "text_marks": [
                        {
                            "field": "original_question",
                            "text": "需要加点或画线的原文",
                            "occurrence": 1,
                            "style": "dot",
                        }
                    ],
                    "formula_latex": [
                        {"text": "3.0 m²", "latex": "3.0\\,m^2"}
                    ],
                    "student_facing_assets": [
                        {
                            "asset_type": "table",
                            "title": "Tree Mansion dimensions",
                            "content": "Length: 2.0 m; Width: 1.5 m.",
                            "latex": "\\begin{array}{c|c}L&2.0\\\\W&1.5\\end{array}",
                            "asset_regions": [
                                {
                                    "page_number": 1,
                                    "image_ref": "page",
                                    "bbox": {"x": 540, "y": 120, "width": 220, "height": 180},
                                    "description": "干净表格或配图区，不含学生作答或批改痕迹",
                                }
                            ],
                        }
                    ],
                    "student_answer": "student's answer exactly as visible; empty string if unreadable",
                    "correct_answer": "correct answer if confidently derivable; otherwise empty string",
                    "simple_mistake_analysis": "用中文简要说明学生错因；如有不确定性也用中文说明",
                    "solution_outline": "用中文简要写出正确解题思路",
                    "knowledge_tags": [
                        {
                            "tag": "中文知识点名称",
                            "subject": "same value as top-level subject",
                            "confidence": 0.8,
                        }
                    ],
                    "confidence": 0.8,
                }
            ],
        },
        ensure_ascii=False,
        indent=2,
    )

    return f"""# Peter Zhou Native Vision Recognition Prompt

You are recognizing wrong questions from a student paper using model-native vision, not OCR.

Source manifest:

- source_file_name: {manifest['source_file_name']}
- paper_id: {manifest['paper_id']}
- source_type: {manifest.get('source_type', '')}
- paper_date_from_file_name: {manifest.get('paper_date', '')}

Whole-paper image:

- document_image_path: {document_image_path}
- document_image_ref: {document_image_ref}

Pages/images:

{chr(10).join(page_lines)}

Recognition rules:

- Use the whole-paper image first to identify the paper structure, page continuity, teacher marks, and likely wrong-question set.
- Use individual page images for close reading, ambiguous handwriting, and crop-region page references.
- Preserve the original file-to-page/image relationship from the source manifest.
- Do not assume rendered image order is the true paper order; handle non-contiguous page order by reasoning from visible page numbers, question continuity, and visual layout.
- If the paper is teacher-marked, focus only on questions marked wrong by the teacher.
- If the paper is unmarked, grade the student's answers first, then extract only the wrong questions.
- Separate student handwriting from teacher correction marks as carefully as possible.
- If a teacher mark, red pen correction, or handwriting boundary is ambiguous, keep the candidate only when the visible evidence supports a wrong answer; lower confidence and explain the ambiguity.

STRICT JSON OUTPUT CONTRACT:

- Return valid JSON only. Do not add Markdown fences, comments, explanations outside JSON, or trailing commas.
- Return exactly one JSON object. Do not return an array as the top-level value.
- Copy source_file_name exactly as "{manifest['source_file_name']}".
- Copy paper_id exactly as "{manifest['paper_id']}".
- Use only these lower-case English subject values: {subject_values}.
- Do not use Chinese subject names such as "初中英语" in subject fields.
- If there are no wrong questions, return "wrong_questions": [].
- Every wrong_questions item must include every required key, even when the value is an empty string.
- context_text must contain the full passage, dialogue, shared instructions, experiment setup, or other preceding source text needed to answer the question. Use an empty string only when the question is self-contained.
- For any reading-comprehension question, including Chinese and English, do not store only the subquestion. Put the original reading passage or enough passage excerpt for the question into context_text, and keep the subquestion plus choices in original_question.
- If the question asks the student to answer with "本文", "文章", "全文", "选文", "the passage", or a similar source-text reference, a one-sentence summary is not enough; store the source text itself or a sufficient original excerpt in context_text.
- question_kind must be "text" for pure text questions and "visual" when the question needs a diagram, table, chart, graph, map, circuit, geometry figure, or labeled illustration.
- text_marks must be an array. Use [] only when the printed question has no meaningful 加点、着重号、下划线、横线或波浪线.
- Preserve every printed emphasis that changes what the student must answer. Each text_marks item points to exact visible text in context_text or original_question, uses a 1-based occurrence when the same text repeats, and sets style to dot, underline, or wavy_underline.
- For paired-option questions such as 文言词义辨析, add one text_marks item for every marked occurrence in every option. Do not merely write “加点词” while returning text_marks=[].
- Do not encode student handwriting, answer-line blanks, table borders, or teacher correction marks as text_marks.
- formula_latex must be an array. Use [] when no formula backup is needed. For mathematical formulas, geometry symbols, units, equations, roots, fractions, and special symbols, preserve the natural text in original_question and add LaTeX backups in formula_latex.
- student_facing_assets must be an array. Use [] for text-only questions.
- page_number and crop_regions[].page_number must be integers from the manifest page numbers.
- crop_regions must be a non-empty array of objects shaped exactly as {{"page_number": 1, "image_ref": "page", "bbox": {{"x": 80, "y": 120, "width": 420, "height": 180}}, "description": "..."}}.
- Use crop_regions[].crop_policy="auto_expand" by default. The script will use your bbox as a rough anchor and expand to nearby printed/handwritten content, which is more reliable than pixel-perfect model coordinates. Use "exact_bbox" only when the crop must be tight around a clean standalone figure/table and the bbox is already precise.
- bbox uses normalized 0-1000 integer coordinates relative to the referenced image, not raw pixels. x/y are the top-left corner; width/height are the box size.
- Prefer image_ref "page" for crop_regions because page images give more accurate crop coordinates. Use image_ref "document" only when the region cannot be located reliably on a single page image.
- When image_ref is "page", bbox is relative to that page image, not the stitched whole-paper image.
- When image_ref is "document", bbox is relative to the stitched whole-paper image.
- Make each bbox tight around the target wrong question only: printed stem, options/diagram, student answer, and teacher mark for that same question.
- Do not include another question number, another question's options, or the next/previous question's answer area inside the bbox.
- For multiple-choice questions, options above the target question stem usually belong to the previous question; include only the options belonging to the target question.
- Stop the bbox before the next visible question number unless the target question truly continues there.
- If one wrong question is split across separated visual areas, return multiple tight crop_regions for the same wrong_questions item instead of one loose box.
- If the question depends on a diagram, geometry figure, physics setup, chemistry graph, table, chart, coordinate plane, circuit, map, or labeled illustration that is not adjacent to the text, add a separate crop_regions item for that visual area.
- A wrong-question crop must contain all visual evidence needed for later explanation: the printed stem, answer choices or subparts, relevant diagram/table/chart/figure, student's answer or working, and teacher mark.
- Do not omit a referenced figure just because the original_question text is readable; later explanation will rely on the cropped visual evidence.
- Use at most a 1-2 percent margin around the target question. Prefer a slightly clipped margin over including neighboring questions.
- knowledge_tags must be a non-empty array of objects shaped exactly as {{"tag": "...", "subject": "<same top-level subject>", "confidence": 0.8}}.
- Do not return knowledge_tags as an array of strings.
- confidence values must be numbers between 0 and 1, not strings.
- Keep original_question in the paper's original language. Do not translate English questions into Chinese.
- original_question must be a clean student-facing reconstruction, not a raw crop transcription with student handwriting or teacher correction marks.
- original_question must not include the source paper's visible question number or section label. Store source labels only in question_number; the correction paper will add its own numbering.
- Do not append explanatory helper text such as "参考信息：..." to original_question. If visual data is needed, put it in student_facing_assets; if preceding passage/context is needed, put it in context_text.
- The correction paper will not print crop screenshots because screenshots may leak student answers or teacher corrections.
- For diagram, geometry figure, physics setup, chemistry graph, table, chart, coordinate plane, circuit, map, or labeled illustration questions, set question_kind="visual".
- For visual questions, put the full printed stem and task in original_question. Put reusable visual information into student_facing_assets[].
- For printable visual assets, prefer safe true-image crops. If there is a clean printed figure/table/chart region that does not contain student handwriting, student answers, or teacher correction marks, add student_facing_assets[].asset_regions with tight normalized bboxes for only that clean visual region. Ingestion will crop these into safe student-assets for correction papers.
- If no safe true-image crop exists for a geometry-style figure, do not invent or image-generate a replacement. Reconstruct the figure relationships for a controlled diagram_spec/SVG redraw workflow and lower confidence if review is needed.
- If the only available non-geometry visual region is contaminated by answers or correction marks, do not add asset_regions; instead reconstruct the needed visual data in student_facing_assets[].content and lower confidence if needed.
- Never use crop_regions as printable student assets. crop_regions are audit/explanation evidence and may include answers or teacher marks.
- Keep student_answer and correct_answer exactly in the natural answer format for the subject.
- In simple_mistake_analysis, explicitly state the correct-answer source when it matters, using Chinese phrases such as "正确答案来源：老师批改" or "正确答案来源：题面推导".
- If teacher correction handwriting conflicts with the derivable answer or is hard to read, keep the mathematically/logically derived correct_answer when reliable, lower confidence, and write "批改字迹需复核" in simple_mistake_analysis.
- Use Chinese for simple_mistake_analysis, solution_outline, knowledge_tags[].tag, and crop_regions[].description.
- For English questions, explain the grammar/vocabulary/reading issue in Chinese while preserving the English source text in original_question.

RecognitionResult requirements:

- source_file_name, paper_id, paper_name, paper_date, subject
- model.provider, model.model, model.fallback_used
- wrong_questions[] with question_number, page_number, question_kind, is_wrong, crop_regions, context_text, original_question, text_marks, formula_latex, student_facing_assets, student_answer, correct_answer, simple_mistake_analysis, solution_outline, knowledge_tags, confidence
- crop_regions must describe the source page/area needed later to produce one crop artifact for each wrong question.

Required JSON shape:

{json_shape}
"""


def validate_result_for_manifest(result: dict[str, Any], manifest: dict[str, Any]) -> None:
    validate_recognition_result(result)
    if result["paper_id"] != manifest["paper_id"]:
        raise ValidationError("RecognitionResult paper_id must match source manifest")
    if result["source_file_name"] != manifest["source_file_name"]:
        raise ValidationError("RecognitionResult source_file_name must match source manifest")


def load_valid_result(path: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        raise ValidationError(f"RecognitionResult file not found: {path}")
    raw = load_json(path)
    if not isinstance(raw, dict):
        raise ValidationError("RecognitionResult must be a JSON object")
    normalized = normalize_result_subjects(raw)
    validate_result_for_manifest(normalized, manifest)
    return normalized


def canonical_result_path(data_dir: Path, paper_id: str) -> Path:
    return data_dir / "recognition-runs" / paper_id / "recognition-result.json"


def write_canonical_result(data_dir: Path, result: dict[str, Any]) -> Path:
    path = canonical_result_path(data_dir, result["paper_id"])
    atomic_write_json(path, result)
    return path


def compressed_image_bytes(path: Path) -> tuple[str, bytes]:
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValidationError("Pillow is required to compress oversized fallback images") from exc

    with Image.open(path) as image:
        image = image.convert("RGB")
        if image.width > MAX_FALLBACK_IMAGE_WIDTH:
            height = max(1, int(image.height * (MAX_FALLBACK_IMAGE_WIDTH / image.width)))
            image = image.resize((MAX_FALLBACK_IMAGE_WIDTH, height))

        quality = 85
        while quality >= 50:
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=quality, optimize=True)
            data = buffer.getvalue()
            if len(data) <= MAX_IMAGE_BYTES:
                return "image/jpeg", data
            quality -= 10
    raise ValidationError(f"compressed image still exceeds limit: {path}")


def image_data_url(path: Path) -> str:
    if not path.exists():
        raise ValidationError(f"manifest image not found: {path}")
    raw = path.read_bytes()
    if len(raw) > MAX_IMAGE_BYTES:
        mime_type, raw = compressed_image_bytes(path)
    else:
        mime_type = mimetypes.guess_type(path.name)[0] or "image/png"
    encoded = base64.b64encode(raw).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def fallback_image_entries(manifest: dict[str, Any]) -> list[tuple[str, Path]]:
    entries: list[tuple[str, Path]] = []
    sent_paths: set[Path] = set()

    document_image_path = manifest.get("document_image_path")
    if isinstance(document_image_path, str) and document_image_path:
        resolved = Path(document_image_path).resolve()
        entries.append(
            (
                f"Attached image: whole-paper image; image_ref=document; document_image_ref={manifest.get('document_image_ref', '')}",
                resolved,
            )
        )
        sent_paths.add(resolved)

    for page in manifest["pages"]:
        image_path = page.get("image_path")
        if not isinstance(image_path, str):
            raise ValidationError("source manifest page image_path must be a string")
        resolved = Path(image_path).resolve()
        if resolved in sent_paths:
            continue
        entries.append(
            (
                f"Attached image: page image; image_ref=page; page_number={page.get('page_number')}; page_image_ref={page.get('image_ref')}",
                resolved,
            )
        )
        sent_paths.add(resolved)
    return entries


def fallback_image_paths(manifest: dict[str, Any]) -> list[Path]:
    return [path for _label, path in fallback_image_entries(manifest)]


def extract_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValidationError("model response did not contain a JSON object")
    try:
        raw = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ValidationError(f"model response JSON is invalid: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValidationError("model response JSON must be an object")
    return raw


def normalize_bbox_1000(raw: Any) -> dict[str, int]:
    if not isinstance(raw, dict):
        return {"x": 0, "y": 0, "width": 1, "height": 1}

    def to_int(value: Any) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    x = max(0, min(1000, to_int(raw.get("x"))))
    y = max(0, min(1000, to_int(raw.get("y"))))
    width = max(1, min(1000, to_int(raw.get("width"))))
    height = max(1, min(1000, to_int(raw.get("height"))))

    width = min(width, 1000 - x)
    height = min(height, 1000 - y)
    if width <= 0:
        width = 1
        x = min(x, 999)
    if height <= 0:
        height = 1
        y = min(y, 999)

    return {"x": x, "y": y, "width": width, "height": height}


def normalize_subject_value(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    lowered = stripped.lower()
    direct = SUBJECT_ALIASES.get(lowered, SUBJECT_ALIASES.get(stripped))
    if direct:
        return direct
    for alias, subject in SUBJECT_ALIASES.items():
        if alias and alias in stripped:
            return subject
    return lowered


def normalize_result_subjects(result: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(result)
    subject = normalize_subject_value(normalized.get("subject"))
    normalized["subject"] = subject
    wrong_questions = []
    for item in normalized.get("wrong_questions", []):
        if not isinstance(item, dict):
            wrong_questions.append(item)
            continue
        wrong = dict(item)
        wrong.setdefault("question_number", "")
        wrong.setdefault("page_number", 1)
        wrong.setdefault("question_kind", "visual" if wrong.get("student_facing_assets") else "text")
        wrong.setdefault("is_wrong", True)
        wrong.setdefault("context_text", "")
        wrong.setdefault("original_question", "")
        wrong.setdefault("text_marks", [])
        wrong.setdefault("formula_latex", [])
        wrong.setdefault("student_facing_assets", [])
        wrong.setdefault("student_answer", "")
        wrong.setdefault("correct_answer", "")
        wrong.setdefault("simple_mistake_analysis", "")
        wrong.setdefault("solution_outline", "")
        try:
            wrong["confidence"] = min(max(float(wrong.get("confidence", 0.8)), 0.0), 1.0)
        except (TypeError, ValueError):
            wrong["confidence"] = 0.8

        crop_regions = []
        for crop in wrong.get("crop_regions", []):
            if not isinstance(crop, dict):
                crop_regions.append(crop)
                continue
            normalized_crop = dict(crop)
            if "page_number" not in normalized_crop:
                normalized_crop["page_number"] = wrong.get("page_number", 1)
            normalized_crop.setdefault("image_ref", "page")
            normalized_crop.setdefault("crop_policy", "auto_expand")
            normalized_crop.setdefault("bbox", {"x": 0, "y": 0, "width": 1000, "height": 1000})
            normalized_crop["bbox"] = normalize_bbox_1000(normalized_crop["bbox"])
            if "description" not in normalized_crop:
                normalized_crop["description"] = (
                    normalized_crop.get("region_description")
                    or normalized_crop.get("image_ref")
                    or "wrong-question region"
                )
            crop_regions.append(normalized_crop)
        if not crop_regions:
            crop_regions.append(
                {
                    "page_number": wrong.get("page_number", 1),
                    "image_ref": "page",
                    "bbox": {"x": 0, "y": 0, "width": 1000, "height": 1000},
                    "description": "wrong-question region",
                }
            )
        wrong["crop_regions"] = crop_regions
        tags = []
        for tag in wrong.get("knowledge_tags", []):
            if isinstance(tag, str):
                tags.append({"tag": tag, "subject": subject, "confidence": wrong["confidence"]})
                continue
            updated_tag = dict(tag)
            updated_tag.setdefault("tag", "未分类")
            updated_tag["subject"] = normalize_subject_value(updated_tag.get("subject"))
            if updated_tag.get("subject") == result.get("subject"):
                updated_tag["subject"] = subject
            if updated_tag.get("subject") not in SUBJECT_ALIASES.values():
                updated_tag["subject"] = subject
            try:
                updated_tag["confidence"] = min(max(float(updated_tag.get("confidence", wrong["confidence"])), 0.0), 1.0)
            except (TypeError, ValueError):
                updated_tag["confidence"] = wrong["confidence"]
            tags.append(updated_tag)
        if not tags:
            tags.append({"tag": "未分类", "subject": subject, "confidence": wrong["confidence"]})
        wrong["knowledge_tags"] = tags
        normalized_assets = []
        for asset in wrong.get("student_facing_assets", []):
            if not isinstance(asset, dict):
                normalized_assets.append(asset)
                continue
            normalized_asset = dict(asset)
            regions = []
            for region in normalized_asset.get("asset_regions", []):
                if not isinstance(region, dict):
                    regions.append(region)
                    continue
                normalized_region = dict(region)
                normalized_region["bbox"] = normalize_bbox_1000(normalized_region.get("bbox", {"x": 0, "y": 0, "width": 1, "height": 1}))
                regions.append(normalized_region)
            normalized_asset["asset_regions"] = regions
            normalized_assets.append(normalized_asset)
        wrong["student_facing_assets"] = normalized_assets
        wrong_questions.append(wrong)
    normalized["wrong_questions"] = wrong_questions
    return normalized


def doubao_fallback(source_manifest_path: Path, output_path: Path) -> dict[str, Any]:
    load_runtime_env()
    api_key = os.environ.get("ARK_API_KEY")
    if not api_key:
        raise ValidationError("ARK_API_KEY is required for Doubao fallback; set it in the environment or ~/.peter-zhou.env")

    base_url = os.environ.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/plan/v3")
    model = os.environ.get("ARK_MODEL", "doubao-seed-2.0-pro")
    try:
        timeout_seconds = int(os.environ.get("ARK_TIMEOUT_SECONDS", str(DEFAULT_REQUEST_TIMEOUT_SECONDS)))
    except ValueError:
        raise ValidationError("ARK_TIMEOUT_SECONDS must be an integer")
    manifest = load_manifest(source_manifest_path)
    prompt_text = build_prompt(manifest)

    content: list[dict[str, Any]] = [{"type": "text", "text": prompt_text}]
    for label, path in fallback_image_entries(manifest):
        content.append({"type": "text", "text": label})
        content.append({"type": "image_url", "image_url": {"url": image_data_url(path)}})

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0,
        "max_tokens": 8192,
    }
    if os.environ.get("PETER_ZHOU_DISABLE_RESPONSE_FORMAT") != "1":
        payload["response_format"] = build_response_format()
    endpoint = f"{base_url.rstrip('/')}/chat/completions"

    def send(payload_body: dict[str, Any]) -> dict[str, Any]:
        req = request.Request(
            endpoint,
            data=json.dumps(payload_body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with request.urlopen(req, timeout=timeout_seconds) as response:
            return json.loads(response.read().decode("utf-8"))

    try:
        response_payload = send(payload)
    except TimeoutError as exc:
        raise ValidationError(f"Doubao request timed out after {timeout_seconds} seconds") from exc
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:2000]
        if payload.get("response_format") and exc.code in {400, 422} and "response_format" in body:
            retry_payload = dict(payload)
            retry_payload.pop("response_format", None)
            try:
                response_payload = send(retry_payload)
            except TimeoutError as retry_exc:
                raise ValidationError(f"Doubao request timed out after {timeout_seconds} seconds") from retry_exc
            except urllib.error.HTTPError as retry_exc:
                retry_body = retry_exc.read().decode("utf-8", errors="replace")[:2000]
                raise ValidationError(f"Doubao HTTP {retry_exc.code}: {retry_body}") from retry_exc
        else:
            raise ValidationError(f"Doubao HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise ValidationError(f"Doubao network error: {exc.reason}") from exc

    try:
        content_text = response_payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValidationError("Doubao response did not include choices[0].message.content") from exc
    if not isinstance(content_text, str):
        raise ValidationError("Doubao response content must be a string")

    result = normalize_result_subjects(extract_json_object(content_text))
    result["model"] = dict(result.get("model", {}))
    result["model"]["provider"] = result["model"].get("provider", "volcengine-ark")
    result["model"]["model"] = result["model"].get("model", model)
    result["model"]["fallback_used"] = True
    try:
        validate_result_for_manifest(result, manifest)
    except ValidationError:
        atomic_write_json(output_path.with_suffix(".invalid.json"), result)
        raise
    atomic_write_json(output_path, result)
    return {
        "provider": "volcengine-ark",
        "model": model,
        "output": str(output_path),
    }


def select_result(
    data_dir: Path,
    manifest_path: Path,
    native_result_path: Path,
    fallback_result_path: Path | None,
) -> dict[str, Any]:
    manifest = load_manifest(manifest_path)
    native_error = ""
    try:
        selected = load_valid_result(native_result_path, manifest)
        selected_name = "native"
        fallback_used = False
    except ValidationError as exc:
        native_error = str(exc)
        if fallback_result_path is None:
            raise ValidationError(f"native RecognitionResult invalid and no fallback provided: {native_error}") from exc
        selected = load_valid_result(fallback_result_path, manifest)
        selected_name = "fallback"
        fallback_used = True
        selected = dict(selected)
        selected["model"] = dict(selected["model"])
        selected["model"]["fallback_used"] = True

    path = write_canonical_result(data_dir, selected)
    return {
        "paper_id": selected["paper_id"],
        "selected": selected_name,
        "fallback_used": fallback_used,
        "native_error": native_error,
        "canonical_result_path": str(path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build recognition prompts and select canonical results.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    prompt = subparsers.add_parser("build-prompt", help="write a native-vision recognition prompt")
    prompt.add_argument("--source-manifest", required=True, type=Path)
    prompt.add_argument("--output", required=True, type=Path)
    prompt.add_argument("--json", action="store_true")

    select = subparsers.add_parser("select-result", help="select one canonical RecognitionResult")
    select.add_argument("--data-dir", required=True, type=Path)
    select.add_argument("--source-manifest", required=True, type=Path)
    select.add_argument("--native-result", required=True, type=Path)
    select.add_argument("--fallback-result", type=Path)
    select.add_argument("--json", action="store_true")

    doubao = subparsers.add_parser("doubao-fallback", help="call Ark Doubao fallback using runtime env credentials")
    doubao.add_argument("--source-manifest", required=True, type=Path)
    doubao.add_argument("--output", required=True, type=Path)
    doubao.add_argument("--json", action="store_true")

    args = parser.parse_args()

    try:
        if args.command == "build-prompt":
            manifest = load_manifest(args.source_manifest)
            prompt_text = build_prompt(manifest)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(prompt_text, encoding="utf-8")
            summary = {"prompt_path": str(args.output), "page_count": len(manifest["pages"])}
        elif args.command == "select-result":
            summary = select_result(
                args.data_dir,
                args.source_manifest,
                args.native_result,
                args.fallback_result,
            )
        elif args.command == "doubao-fallback":
            summary = doubao_fallback(args.source_manifest, args.output)
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"recognize-manifest: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
