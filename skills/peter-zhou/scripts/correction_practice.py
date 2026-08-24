#!/usr/bin/env python3
"""Generate correction practice and record answer attempts."""

from __future__ import annotations

import argparse
import html as html_lib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from allocate_id import allocate_id
from asset_publisher import publish_directory
from json_store import atomic_write_json, atomic_write_text, load_store
from math_rendering import normalize_math_source, render_html_math
from mastery import (
    find_practice_record as shared_find_practice_record,
    is_currently_mastered,
    mastery_score as shared_mastery_score,
    needs_repeat_correction,
    record_original_attempt as shared_record_original_attempt,
    record_practice_attempt as shared_record_practice_attempt,
    update_linked_mistake_practice_counters as shared_update_linked_mistake_practice_counters,
)
from mistake_repository import (
    load_all_mistakes as repository_load_all_mistakes,
    mistake_store_paths as repository_mistake_store_paths,
)
from validate_record import (
    ValidationError,
    load_json,
    validate_answer_attempt,
    validate_correction_paper,
    validate_practice_question,
    validate_raw_mistake,
)
from visual_asset_repair import print_review_state


EXPLICIT_VISUAL_REFERENCE_RE = re.compile(
    r"(?:如图|见图|下图|图中|示意图|坐标图|统计图|电路图|diagram|figure|chart|graph)",
    re.IGNORECASE,
)
GEOMETRY_CONSTRUCTION_RE = re.compile(
    r"(?:△|∠|⊥|∥|延长|连接|交于|垂足|中点|作[A-Z]|作直线|作垂线)"
)


def parse_bool(value: str) -> bool:
    lowered = value.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    raise ValidationError("boolean arguments must be true or false")


def ensure_reportlab() -> None:
    global A4, TA_CENTER, Flowable, KeepTogether, Paragraph, ParagraphStyle
    global PdfImage, SimpleDocTemplate, Spacer, TTFont, UnicodeCIDFont
    global colors, mm, pdfmetrics
    if "pdfmetrics" in globals():
        return
    try:
        from reportlab.lib import colors as reportlab_colors
        from reportlab.lib.enums import TA_CENTER as reportlab_ta_center
        from reportlab.lib.pagesizes import A4 as reportlab_a4
        from reportlab.lib.styles import ParagraphStyle as ReportLabParagraphStyle
        from reportlab.lib.units import mm as reportlab_mm
        from reportlab.pdfbase import pdfmetrics as reportlab_pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont as ReportLabUnicodeCIDFont
        from reportlab.pdfbase.ttfonts import TTFont as ReportLabTTFont
        from reportlab.platypus import (
            Flowable as ReportLabFlowable,
            Image as ReportLabImage,
            KeepTogether as ReportLabKeepTogether,
            Paragraph as ReportLabParagraph,
            SimpleDocTemplate as ReportLabSimpleDocTemplate,
            Spacer as ReportLabSpacer,
        )
    except ImportError as exc:
        raise ValidationError("ReportLab is required to generate correction-paper PDFs") from exc
    colors = reportlab_colors
    TA_CENTER = reportlab_ta_center
    A4 = reportlab_a4
    ParagraphStyle = ReportLabParagraphStyle
    mm = reportlab_mm
    pdfmetrics = reportlab_pdfmetrics
    UnicodeCIDFont = ReportLabUnicodeCIDFont
    TTFont = ReportLabTTFont
    Flowable = ReportLabFlowable
    PdfImage = ReportLabImage
    KeepTogether = ReportLabKeepTogether
    Paragraph = ReportLabParagraph
    SimpleDocTemplate = ReportLabSimpleDocTemplate
    Spacer = ReportLabSpacer


def mistake_store_paths(data_dir: Path) -> list[Path]:
    return repository_mistake_store_paths(data_dir)


def mastery_score(record: dict[str, Any]) -> float:
    return shared_mastery_score(record)


def load_all_mistakes(data_dir: Path) -> list[dict[str, Any]]:
    return repository_load_all_mistakes(data_dir)


def selected_wrong_questions(data_dir: Path, max_wrong: int) -> list[dict[str, Any]]:
    candidates = [
        record
        for record in load_all_mistakes(data_dir)
        if record["is_wrong"]
        and not is_currently_mastered(record)
        and print_review_state(record, data_dir)["status"] != "rejected"
    ]
    return sorted(
        candidates,
        key=lambda record: (
            0 if needs_repeat_correction(record) else 1,
            mastery_score(record),
            record["wrong_question_id"],
        ),
    )[:max_wrong]


def pending_printability_reviews(
    data_dir: Path,
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    pending: list[dict[str, Any]] = []
    for record in records:
        state = print_review_state(record, data_dir)
        if state["status"] == "approved":
            continue
        review_input_paths: list[str] = []
        crop_ref = record.get("crop_image_ref")
        if isinstance(crop_ref, str) and crop_ref and (data_dir / crop_ref).is_file():
            review_input_paths.append(str(data_dir / crop_ref))
        for asset in record.get("student_facing_assets") or []:
            asset_ref = asset.get("asset_ref") if isinstance(asset, dict) else None
            if isinstance(asset_ref, str) and asset_ref and (data_dir / asset_ref).is_file():
                review_input_paths.append(str(data_dir / asset_ref))
        pending.append(
            {
                "wrong_question_id": record["wrong_question_id"],
                "subject": record["subject"],
                "question_kind": record.get("question_kind", "text"),
                "context_text": record.get("context_text", ""),
                "original_question": record.get("original_question", ""),
                "text_marks": record.get("text_marks") or [],
                "correct_answer": record.get("correct_answer", ""),
                "solution_outline": record.get("solution_outline", ""),
                "student_facing_assets": record.get("student_facing_assets") or [],
                "crop_image_ref": record.get("crop_image_ref", ""),
                "review_input_paths": review_input_paths,
                "review_state": state,
            }
        )
    return pending


def write_printability_review_prompt(
    data_dir: Path,
    output: Path,
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    pending = pending_printability_reviews(data_dir, records)
    if not pending:
        raise ValidationError("printability review prompt requires pending questions")
    input_refs: list[str] = []
    for item in pending:
        input_refs.extend(item["review_input_paths"])
    prompt = f"""# Peter Zhou 订正卷出卷前校验

请逐题检查题干、选项、上下文和配图是否完整、一致、可解。视觉题必须使用模型原生视觉能力，
同时对照原始错题截图和干净学生配图；原始截图只用于校验，绝不能作为订正卷配图。

重点检查：

- 题干、选项、必要的阅读原文或实验条件是否缺失；
- 题目提到“加点、画线、横线、波浪线”时，text_marks 是否逐一指出了学生实际需要看的字、词或句；
- 正确答案和解题概要能否由当前学生可见信息推出；
- 图中的点、线、角、方向、数值、单位和标签位置是否与题干一致；
- 配图是否截断、污染、错配，或泄露学生答案/教师批改；
- 题目是否存在歧义、条件冲突或无法作答。

每道题都必须返回一项。发现任何会影响学生作答的问题就设为 rejected；不要猜测修复。
输出 JSON schema：

```json
{{
  "schema_version": "correction_printability_review.v1",
  "items": [
    {{
      "wrong_question_id": "math-0001",
      "status": "approved | rejected",
      "issue_types": [],
      "review_notes": "中文、具体说明"
    }}
  ]
}}
```

待校验记录：

```json
{json.dumps(pending, ensure_ascii=False, indent=2)}
```
"""
    atomic_write_text(output, prompt)
    return {
        "pending_wrong_question_ids": [item["wrong_question_id"] for item in pending],
        "input_refs": list(dict.fromkeys(input_refs)),
        "prompt_path": str(output),
    }


def load_candidate(path: Path) -> dict[str, Any]:
    raw = load_json(path)
    if not isinstance(raw, dict) or not isinstance(raw.get("practice_questions"), list):
        raise ValidationError("candidate must contain practice_questions list")
    for index, practice in enumerate(raw["practice_questions"], start=1):
        if not isinstance(practice, dict):
            continue
        question = str(practice.get("question") or "")
        explicit_visual_reference = EXPLICIT_VISUAL_REFERENCE_RE.search(question)
        construction_markers = GEOMETRY_CONSTRUCTION_RE.findall(question)
        point_labels = set(re.findall(r"[A-Z]", question))
        if explicit_visual_reference or (
            len(construction_markers) >= 3 and len(point_labels) >= 4
        ):
            raise ValidationError(
                "visual-dependent practice requires an asset, but generated practice "
                f"assets are not supported; regenerate item {index} as a self-contained "
                "text-only question"
            )
    return raw


def require_repeat_transfer_coverage(
    candidate: dict[str, Any], repeat_wrong_question_ids: list[str]
) -> None:
    covered = {
        wrong_question_id
        for item in candidate["practice_questions"]
        if isinstance(item, dict)
        for wrong_question_id in item.get("linked_wrong_question_ids", [])
        if isinstance(wrong_question_id, str)
    }
    missing = sorted(set(repeat_wrong_question_ids) - covered)
    if missing:
        raise ValidationError(
            "each repeated original correction requires at least one linked transfer practice: "
            + ", ".join(missing)
        )


def practice_generation_record(record: dict[str, Any]) -> dict[str, Any]:
    visual_context = []
    for asset in record.get("student_facing_assets") or []:
        if not isinstance(asset, dict):
            continue
        visual_context.append(
            {
                "asset_type": asset.get("asset_type", ""),
                "title": asset.get("title", ""),
                "content": asset.get("content", ""),
            }
        )
    return {
        "wrong_question_id": record["wrong_question_id"],
        "subject": record["subject"],
        "question_kind": record.get("question_kind", "text"),
        "context_text": record.get("context_text", ""),
        "original_question": record.get("original_question", ""),
        "student_answer": record.get("student_answer", ""),
        "correct_answer": record.get("correct_answer", ""),
        "solution_outline": record.get("solution_outline", ""),
        "simple_mistake_analysis": record.get("simple_mistake_analysis", ""),
        "knowledge_tags": [
            {
                "tag": tag.get("tag", ""),
                "subject": tag.get("subject", record["subject"]),
            }
            for tag in record.get("knowledge_tags") or []
            if isinstance(tag, dict)
        ],
        "visual_context": visual_context,
        "needs_repeat_correction": needs_repeat_correction(record),
    }


def practice_seed_records(
    selected: list[dict[str, Any]],
    minimum_seed_count: int = 3,
) -> list[dict[str, Any]]:
    repeated = [
        record for record in selected if needs_repeat_correction(record)
    ]
    if len(repeated) >= minimum_seed_count:
        return repeated
    repeated_ids = {record["wrong_question_id"] for record in repeated}
    supplemental = [
        record
        for record in selected
        if record["wrong_question_id"] not in repeated_ids
    ][: minimum_seed_count - len(repeated)]
    return [*repeated, *supplemental]


def write_practice_candidate_prompt(
    output: Path,
    selected: list[dict[str, Any]],
) -> dict[str, Any]:
    repeat_ids = [
        record["wrong_question_id"]
        for record in selected
        if needs_repeat_correction(record)
    ]
    seed_records = practice_seed_records(selected)
    generation_records = [
        practice_generation_record(record) for record in seed_records
    ]
    prompt = f"""# Peter Zhou Correction Practice Candidate

请根据脚本选出的错题生成订正卷中的举一反三题。只返回结构化 JSON，不直接修改任何数据文件。

出题种子（脚本已保留所有必须补题的错题，并按低掌握度补足最多 3 个基础种子）：

```json
{json.dumps(generation_records, ensure_ascii=False, indent=2)}
```

必须再次订正并补充举一反三题的错题编号：

```json
{json.dumps(repeat_ids, ensure_ascii=False)}
```

返回格式：

```json
{{
  "schema_version": "correction_practice_candidate.v1",
  "practice_questions": [
    {{
      "subject": "math",
      "linked_wrong_question_ids": ["math-0001"],
      "question": "可独立作答的新题，包含必要上下文和选项",
      "expected_answer": "标准答案",
      "solution_notes": "中文解题依据",
      "difficulty_tier": "basic",
      "knowledge_tags": [
        {{"tag": "知识点", "subject": "math", "confidence": 0.9}}
      ]
    }}
  ]
}}
```

规则：

- 生成真正的举一反三题，不要改写或重复原题。
- 每道题只能属于一个学科，且只能关联同学科错题。
- 题目必须可独立作答，保留必要材料、条件、单位和选择题选项。
- 当前举一反三题不支持附图。不要生成“如图/见图”题、依赖坐标图/统计图/电路图的题，
  也不要生成需要学生凭空还原多个点线关系的复杂几何构造题；改成不依赖图片的同知识点题目。
- 不要把答案或解题提示写入 `question`。
- `expected_answer` 与 `solution_notes` 必须经过核算，讲解使用中文。
- 上述必须再次订正的每个错题编号，都至少出现在一道新题的 `linked_wrong_question_ids` 中。
"""
    atomic_write_text(output, prompt)
    return {
        "prompt_path": str(output),
        "selected_wrong_question_ids": [
            record["wrong_question_id"] for record in selected
        ],
        "practice_seed_wrong_question_ids": [
            record["wrong_question_id"] for record in seed_records
        ],
        "repeat_correction_wrong_question_ids": repeat_ids,
    }


def practice_store_path(data_dir: Path, subject: str) -> Path:
    return data_dir / "practice-questions" / f"{subject}.json"


def persist_practice_questions(data_dir: Path, candidate: dict[str, Any]) -> list[dict[str, Any]]:
    persisted: list[dict[str, Any]] = []
    by_subject: dict[str, list[dict[str, Any]]] = {}
    for item in candidate["practice_questions"]:
        if not isinstance(item, dict):
            raise ValidationError("practice question candidates must be objects")
        subject = item.get("subject")
        if not isinstance(subject, str):
            raise ValidationError("practice question candidate subject must be a string")
        records = by_subject.setdefault(subject, load_store(practice_store_path(data_dir, subject)))
        practice_id = allocate_id("practice-question", records, subject)
        record = {
            "practice_question_id": practice_id,
            "subject": subject,
            "linked_wrong_question_ids": item.get("linked_wrong_question_ids"),
            "question": item.get("question", ""),
            "expected_answer": item.get("expected_answer", ""),
            "solution_notes": item.get("solution_notes", ""),
            "difficulty_tier": item.get("difficulty_tier", "basic"),
            "knowledge_tags": item.get("knowledge_tags"),
            "answer_attempts": [],
        }
        validate_practice_question(record)
        records.append(record)
        persisted.append(record)

    for subject, records in by_subject.items():
        atomic_write_json(practice_store_path(data_dir, subject), records)
    return persisted


EMBEDDED_FONT_NAME = "PeterZhouSans"
EMBEDDED_FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/local/share/fonts/DejaVuSans.ttf",
    "/opt/homebrew/share/fonts/dejavu/DejaVuSans.ttf",
]


def embedded_font_path() -> Path | None:
    configured = os.environ.get("PETER_ZHOU_PDF_FONT")
    candidates = [configured] if configured else []
    candidates.extend(EMBEDDED_FONT_CANDIDATES)
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return Path(candidate)
    return None


def register_pdf_fonts() -> str:
    ensure_reportlab()
    if EMBEDDED_FONT_NAME in pdfmetrics.getRegisteredFontNames():
        return EMBEDDED_FONT_NAME
    font_path = embedded_font_path()
    if font_path is not None:
        pdfmetrics.registerFont(TTFont(EMBEDDED_FONT_NAME, str(font_path)))
        return EMBEDDED_FONT_NAME

    font_name = "STSong-Light"
    if font_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(font_name))
    return font_name


def pdf_styles() -> dict[str, ParagraphStyle]:
    ensure_reportlab()
    font_name = register_pdf_fonts()
    return {
        "title": ParagraphStyle(
            "PeterZhouTitle",
            fontName=font_name,
            fontSize=18,
            leading=22,
            alignment=TA_CENTER,
            spaceAfter=8,
        ),
        "meta": ParagraphStyle(
            "PeterZhouMeta",
            fontName=font_name,
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#4a4a4a"),
            spaceAfter=8,
        ),
        "section": ParagraphStyle(
            "PeterZhouSection",
            fontName=font_name,
            fontSize=13,
            leading=16,
            textColor=colors.black,
            spaceBefore=10,
            spaceAfter=6,
        ),
        "item_title": ParagraphStyle(
            "PeterZhouItemTitle",
            fontName=font_name,
            fontSize=11,
            leading=14,
            textColor=colors.black,
            spaceBefore=6,
            spaceAfter=4,
        ),
        "body": ParagraphStyle(
            "PeterZhouBody",
            fontName=font_name,
            fontSize=10,
            leading=14,
            textColor=colors.black,
            spaceAfter=5,
        ),
        "small": ParagraphStyle(
            "PeterZhouSmall",
            fontName=font_name,
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#555555"),
            spaceAfter=3,
        ),
    }


def math_markup_text(text: Any) -> str:
    escaped = escape(normalize_math_source(text))
    escaped = escaped.replace(r"\le", "≤").replace(r"\ge", "≥")

    escaped = re.sub(r"\\sqrt\{([^{}]+)\}", r"√(\1)", escaped)
    escaped = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", escaped)
    escaped = re.sub(r"\^\{([^{}]+)\}", r"<super>\1</super>", escaped)
    escaped = re.sub(r"_\{([^{}]+)\}", r"<sub>\1</sub>", escaped)
    escaped = re.sub(r"\^([A-Za-z0-9+\-]+)", r"<super>\1</super>", escaped)
    escaped = re.sub(r"_([A-Za-z0-9+\-]+)", r"<sub>\1</sub>", escaped)
    return escaped


def text_mark_ranges(
    text: str,
    record: dict[str, Any],
    field: str,
) -> list[tuple[int, int, str]]:
    ranges: list[tuple[int, int, str]] = []
    for mark in record.get("text_marks") or []:
        if not isinstance(mark, dict) or mark.get("field") != field:
            continue
        target = str(mark.get("text") or "")
        occurrence = mark.get("occurrence")
        if not target or not isinstance(occurrence, int) or occurrence < 1:
            continue
        start = -1
        search_from = 0
        for _ in range(occurrence):
            start = text.find(target, search_from)
            if start < 0:
                break
            search_from = start + len(target)
        if start >= 0:
            ranges.append((start, start + len(target), str(mark.get("style") or "")))
    return sorted(ranges)


def marked_pdf_text(text: Any, record: dict[str, Any], field: str) -> str:
    source = str(text)
    ranges = text_mark_ranges(source, record, field)
    if not ranges:
        return math_markup_text(source)
    output: list[str] = []
    cursor = 0
    for start, end, style in ranges:
        if start < cursor:
            continue
        output.append(math_markup_text(source[cursor:start]))
        raw_marked = source[start:end]
        if style == "dot":
            marked = "".join(
                char
                if char.isspace()
                else f'{math_markup_text(char)}<sub><font size="7">●</font></sub>'
                for char in raw_marked
            )
        else:
            marked = f"<u>{math_markup_text(raw_marked)}</u>"
        output.append(marked)
        cursor = end
    output.append(math_markup_text(source[cursor:]))
    return "".join(output)


def marked_html_text(text: Any, record: dict[str, Any], field: str) -> str:
    source = str(text)
    ranges = text_mark_ranges(source, record, field)
    if not ranges:
        return html_math_text(source)
    output: list[str] = []
    cursor = 0
    for start, end, style in ranges:
        if start < cursor:
            continue
        output.append(html_math_text(source[cursor:start]))
        marked = html_math_text(source[start:end])
        output.append(f'<span class="text-mark text-mark-{style}">{marked}</span>')
        cursor = end
    output.append(html_math_text(source[cursor:]))
    return "".join(output)


def paragraph(text: Any, style: ParagraphStyle) -> Paragraph:
    ensure_reportlab()
    escaped = math_markup_text(text).replace("\n", "<br/>")
    return Paragraph(escaped, style)


def marked_paragraph(
    text: Any,
    record: dict[str, Any],
    field: str,
    style: ParagraphStyle,
) -> Paragraph:
    ensure_reportlab()
    markup = marked_pdf_text(text, record, field).replace("\n", "<br/>")
    return Paragraph(markup, style)


OPTION_MARKER = re.compile(r"(?:^|\s)([A-H])([\.\)．、])\s*")
INLINE_OPTION_WIDTH_LIMIT = 92


def display_width(text: str) -> int:
    width = 0
    for char in text:
        if char.isspace():
            width += 1
        elif ord(char) < 128:
            width += 1
        else:
            width += 2
    return width


def parsed_choice_question(text: str) -> tuple[str, list[str]]:
    matches = list(OPTION_MARKER.finditer(text))
    if len(matches) < 2:
        return text.strip(), []
    stem = text[: matches[0].start()].strip()
    options: list[str] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        option_body = text[match.end() : end].strip()
        options.append(f"{match.group(1)}{match.group(2)} {option_body}".strip())
    return stem, options


def choice_options_layout(text: str) -> str:
    stem, options = parsed_choice_question(text)
    if not options:
        return stem
    inline_options = "    ".join(options)
    inline = f"{stem} {inline_options}".strip()
    if display_width(inline_options) <= INLINE_OPTION_WIDTH_LIMIT:
        if stem and display_width(inline) > INLINE_OPTION_WIDTH_LIMIT:
            return f"{stem}\n{inline_options}"
        return inline
    multiline_options = "\n".join(options)
    if stem:
        return f"{stem}\n{multiline_options}"
    return multiline_options


def strip_source_question_label(text: str) -> str:
    return re.sub(
        r"^\s*(?:\d+[\.．、)]\s*|（\d+）\s*|\(\d+\)\s*)",
        "",
        text,
        count=1,
    ).strip()


def strip_reference_info(text: str) -> str:
    return re.sub(r"\s*参考信息\s*[:：].*$", "", text, flags=re.DOTALL).strip()


def student_question_text(text: str) -> str:
    return choice_options_layout(strip_source_question_label(strip_reference_info(text)))


def answer_space(
    label: str,
    font_name: str,
    font_size: int = 10,
    height: float | None = None,
) -> Any:
    """Create a blank ReportLab answer area without importing ReportLab at module load."""

    ensure_reportlab()
    resolved_height = height if height is not None else 8 * mm

    class AnswerSpaceFlowable(Flowable):
        def __init__(self) -> None:
            super().__init__()
            self.height = resolved_height
            self.width = 0

        def wrap(self, avail_width: float, avail_height: float) -> tuple[float, float]:
            self.width = avail_width
            return avail_width, self.height

        def draw(self) -> None:
            baseline = self.height - 4 * mm
            self.canv.setFont(font_name, font_size)
            self.canv.setFillColor(colors.black)
            if label:
                self.canv.drawString(0, baseline, label)

    return AnswerSpaceFlowable()


def tags_text(record: dict[str, Any]) -> str:
    tags = record.get("knowledge_tags") or []
    labels = [str(tag.get("tag", "")).strip() for tag in tags if isinstance(tag, dict)]
    return ", ".join(label for label in labels if label)


def option_count(text: str) -> int:
    return len(re.findall(r"(?:^|\s)[A-H][\.\)]\s+", text))


def answer_space_kind(record: dict[str, Any], text: str) -> str:
    explicit = record.get("answer_space_kind")
    if explicit in {"choice", "short", "work", "extended"}:
        return explicit
    if option_count(text) >= 2:
        return "choice"
    if record.get("student_facing_assets"):
        return "work"
    lowered = text.lower()
    work_markers = [
        "explain",
        "why",
        "prove",
        "show your work",
        "area",
        "calculate",
        "求",
        "证明",
        "说明",
        "为什么",
        "面积",
        "过程",
    ]
    if len(text) > 140 or any(marker in lowered or marker in text for marker in work_markers):
        return "work"
    return "short"


def answer_lines(kind: str) -> list[Any]:
    font_name = register_pdf_fonts()
    if kind in {"choice", "short"}:
        return [answer_space("答：", font_name, height=10 * mm)]
    if kind == "extended":
        return [answer_space("答：", font_name, height=40 * mm)]
    return [answer_space("答：", font_name, height=24 * mm)]


def student_facing_asset_flowables(
    record: dict[str, Any],
    styles: dict[str, ParagraphStyle],
    data_dir: Path,
) -> list[Any]:
    assets = record.get("student_facing_assets") or []
    if not assets:
        return []
    flowables: list[Any] = [
        Spacer(1, 1 * mm),
        paragraph("题目附图/数据：", styles["small"]),
    ]
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        title = asset.get("title", "")
        content = asset.get("content", "")
        label = f"{title}：" if title else ""
        flowables.append(paragraph(f"{label}{content}", styles["body"]))
        asset_ref = asset.get("asset_ref")
        if isinstance(asset_ref, str) and asset_ref:
            asset_path = data_dir / asset_ref
            if asset_path.exists():
                image = PdfImage(str(asset_path))
                max_width = 95 * mm
                max_height = 55 * mm
                scale = min(max_width / image.imageWidth, max_height / image.imageHeight, 1)
                image.drawWidth = image.imageWidth * scale
                image.drawHeight = image.imageHeight * scale
                flowables.append(image)
                flowables.append(Spacer(1, 2 * mm))
    return flowables


def build_original_item(
    index: int,
    record: dict[str, Any],
    styles: dict[str, ParagraphStyle],
    data_dir: Path,
) -> list[Any]:
    context_text = str(record.get("context_text") or "").strip()
    question_text = student_question_text(
        record.get("original_question") or "Original question text is unavailable."
    )
    body: list[Any] = []
    if context_text:
        body.append(
            Paragraph(
                f"{index}. {marked_pdf_text(context_text, record, 'context_text').replace(chr(10), '<br/>')}",
                styles["body"],
            )
        )
        body.append(marked_paragraph(question_text, record, "original_question", styles["body"]))
    else:
        body.append(
            Paragraph(
                f"{index}. {marked_pdf_text(question_text, record, 'original_question').replace(chr(10), '<br/>')}",
                styles["body"],
            )
        )
    body.extend(student_facing_asset_flowables(record, styles, data_dir))
    body.extend([Spacer(1, 2 * mm), *answer_lines(answer_space_kind(record, question_text))])
    return body


def build_practice_item(
    index: int,
    record: dict[str, Any],
    styles: dict[str, ParagraphStyle],
) -> list[Any]:
    question_text = student_question_text(record["question"])
    body = [
        paragraph(f"{index}. {question_text}", styles["body"]),
        Spacer(1, 2 * mm),
        *answer_lines(answer_space_kind(record, question_text)),
    ]
    return body


def practice_tier(record: dict[str, Any]) -> str:
    tier = str(record.get("difficulty_tier", "basic")).strip().lower()
    if tier in {"challenge", "transfer", "hard", "拓展挑战", "挑战"}:
        return "challenge"
    if tier in {"improve", "improvement", "ability", "medium", "能力提高", "提高"}:
        return "improve"
    return "basic"


def grouped_practice_records(practice_records: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    sections = [
        ("二、基础巩固", "basic"),
        ("三、能力提高", "improve"),
        ("四、拓展挑战", "challenge"),
    ]
    grouped = {key: [] for _, key in sections}
    for record in practice_records:
        grouped[practice_tier(record)].append(record)
    return [(title, grouped[key]) for title, key in sections if grouped[key]]


def write_student_pdf(
    data_dir: Path,
    path: Path,
    correction_paper_id: str,
    selected: list[dict[str, Any]],
    practice_records: list[dict[str, Any]],
    now: str,
) -> None:
    ensure_reportlab()
    path.parent.mkdir(parents=True, exist_ok=True)
    styles = pdf_styles()
    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    story: list[Any] = [
        paragraph("Peter Zhou 订正练习卷", styles["title"]),
        paragraph(f"试卷编号：{correction_paper_id}　生成时间：{now}", styles["meta"]),
        paragraph("姓名：__________　日期：__________　用时：__________", styles["body"]),
        paragraph("说明：本卷不含答案和解析，请在题目下方空白处作答。", styles["small"]),
        paragraph("一、原题重做", styles["section"]),
    ]
    for index, record in enumerate(selected, start=1):
        if index > 1:
            story.append(Spacer(1, 5 * mm))
        story.append(KeepTogether(build_original_item(index, record, styles, data_dir)))

    for title, records in grouped_practice_records(practice_records):
        story.append(paragraph(title, styles["section"]))
        for index, record in enumerate(records, start=1):
            if index > 1:
                story.append(Spacer(1, 5 * mm))
            story.append(KeepTogether(build_practice_item(index, record, styles)))

    def add_footer(canvas: Any, doc_obj: Any) -> None:
        canvas.saveState()
        canvas.setFont(register_pdf_fonts(), 8)
        canvas.setFillColor(colors.HexColor("#555555"))
        canvas.drawString(18 * mm, 9 * mm, correction_paper_id)
        canvas.drawRightString(A4[0] - 18 * mm, 9 * mm, f"Page {doc_obj.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=add_footer, onLaterPages=add_footer)


def html_math_text(text: Any) -> str:
    return render_html_math(text)


def page_relative_ref(page_path: Path, target_path: Path) -> str:
    return Path(os.path.relpath(target_path, page_path.parent)).as_posix()


def render_html_assets(record: dict[str, Any], data_dir: Path, page_path: Path) -> str:
    assets = record.get("student_facing_assets") or []
    if not assets:
        return ""
    cards: list[str] = []
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        title = html_lib.escape(str(asset.get("title", "")).strip() or "题目附图/数据")
        content = html_math_text(asset.get("content", ""))
        image_markup = ""
        asset_ref = asset.get("asset_ref")
        if isinstance(asset_ref, str) and asset_ref:
            asset_path = data_dir / asset_ref
            if asset_path.exists():
                src = html_lib.escape(page_relative_ref(page_path, asset_path), quote=True)
                original_ref = html_lib.escape(asset_ref, quote=True)
                image_markup = (
                    f'<img class="student-asset-image" src="{src}" '
                    f'data-asset-ref="{original_ref}" alt="{title}">'
                )
        cards.append(
            '<figure class="student-asset-card">'
            f"<figcaption>{title}</figcaption>"
            f"<p>{content}</p>"
            f"{image_markup}"
            "</figure>"
        )
    if not cards:
        return ""
    return '<div class="student-assets">' + "".join(cards) + "</div>"


def render_original_html_item(
    index: int,
    record: dict[str, Any],
    data_dir: Path,
    page_path: Path,
) -> tuple[str, dict[str, Any]]:
    answer_id = f"pz-correction-answer-original-{index:04d}"
    context_text = str(record.get("context_text") or "").strip()
    question_text = student_question_text(record.get("original_question") or "Original question text is unavailable.")
    if context_text:
        body = (
            f'<p class="question-context">{index}. {marked_html_text(context_text, record, "context_text")}</p>'
            f'<p class="question-stem">{marked_html_text(question_text, record, "original_question")}</p>'
        )
    else:
        body = f'<p class="question-stem">{index}. {marked_html_text(question_text, record, "original_question")}</p>'
    markup = (
        '<article class="question-card" data-target-kind="original_wrong_question">'
        '<div class="question-badge">原题重做</div>'
        f"{body}"
        f"{render_html_assets(record, data_dir, page_path)}"
        f'<label class="answer-label" for="{answer_id}">答：</label>'
        f'<textarea id="{answer_id}" class="answer-box" data-answer-id="{answer_id}"></textarea>'
        "</article>"
    )
    config = {
        "target_kind": "original_wrong_question",
        "subject": record["subject"],
        "wrong_question_id": record["wrong_question_id"],
        "answer_element_id": answer_id,
    }
    return markup, config


def render_practice_html_item(index: int, record: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    answer_id = f"pz-correction-answer-practice-{index:04d}"
    question_text = student_question_text(record["question"])
    markup = (
        '<article class="question-card" data-target-kind="stored_practice_question">'
        '<div class="question-badge">举一反三</div>'
        f'<p class="question-stem">{index}. {html_math_text(question_text)}</p>'
        f'<label class="answer-label" for="{answer_id}">答：</label>'
        f'<textarea id="{answer_id}" class="answer-box" data-answer-id="{answer_id}"></textarea>'
        "</article>"
    )
    config = {
        "target_kind": "stored_practice_question",
        "subject": record["subject"],
        "practice_question_id": record["practice_question_id"],
        "answer_element_id": answer_id,
    }
    return markup, config


def electronic_correction_html(
    data_dir: Path,
    page_path: Path,
    paper: dict[str, Any],
    original_records: list[dict[str, Any]],
    practice_records: list[dict[str, Any]],
    html_ref: str,
) -> str:
    question_markup: list[str] = []
    submission_items: list[dict[str, Any]] = []
    display_index = 1
    for record in original_records:
        markup, config = render_original_html_item(display_index, record, data_dir, page_path)
        question_markup.append(markup)
        submission_items.append(config)
        display_index += 1
    for record in practice_records:
        markup, config = render_practice_html_item(display_index, record)
        question_markup.append(markup)
        submission_items.append(config)
        display_index += 1

    config = {
        "schema_version": "answer_submission_bundle.v1",
        "submission_source": "correction_paper_html",
        "source_artifact": {
            "artifact_kind": "correction_paper",
            "correction_paper_id": paper["correction_paper_id"],
            "html_ref": html_ref,
        },
        "items": submission_items,
    }
    config_json = json.dumps(config, ensure_ascii=False).replace("</", "<\\/")
    title = f"Peter Zhou 电子订正卷 {paper['correction_paper_id']}"
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html_lib.escape(title)}</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
      color: #182018;
      background: #f4f7ef;
    }}
    main {{
      width: min(1180px, calc(100% - 28px));
      margin: 0 auto;
      padding: 20px 0 44px;
    }}
    header, .question-card, .submit-panel {{
      background: #fffdf6;
      border: 3px solid #182018;
      box-shadow: 4px 4px 0 #182018;
    }}
    header {{
      padding: 18px;
      margin-bottom: 16px;
    }}
    h1 {{
      margin: 0 0 8px;
      font-size: 1.7rem;
      line-height: 1.2;
    }}
    .meta {{
      margin: 0;
      color: #475347;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.9rem;
    }}
    .paper-grid {{
      display: grid;
      gap: 16px;
    }}
    .question-card {{
      padding: 18px;
    }}
    .question-badge {{
      display: inline-block;
      margin-bottom: 10px;
      padding: 4px 9px;
      border: 2px solid #182018;
      background: #d9f0cb;
      font-weight: 800;
    }}
    .question-context, .question-stem {{
      margin: 0 0 10px;
      font-size: 1.05rem;
      line-height: 1.7;
    }}
    .text-mark-dot {{
      text-emphasis: filled dot;
      text-emphasis-position: under;
      -webkit-text-emphasis: filled dot;
      -webkit-text-emphasis-position: under;
    }}
    .text-mark-underline {{
      text-decoration: underline;
      text-decoration-thickness: 2px;
      text-underline-offset: 0.18em;
    }}
    .text-mark-wavy_underline {{
      text-decoration-line: underline;
      text-decoration-style: wavy;
      text-decoration-thickness: 1.5px;
      text-underline-offset: 0.18em;
    }}
    .student-assets {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
      gap: 12px;
      margin: 12px 0;
    }}
    .student-asset-card {{
      margin: 0;
      padding: 12px;
      border: 2px solid #587057;
      background: #f7fbf5;
    }}
    .student-asset-card figcaption {{
      font-weight: 800;
      margin-bottom: 6px;
    }}
    .student-asset-card p {{
      margin: 0 0 8px;
      line-height: 1.55;
    }}
    .student-asset-image {{
      display: block;
      max-width: 100%;
      max-height: 320px;
      object-fit: contain;
      border: 2px solid #182018;
      background: white;
    }}
    .answer-label {{
      display: block;
      margin: 12px 0 6px;
      font-weight: 800;
    }}
    .answer-box {{
      width: 100%;
      min-height: 92px;
      resize: vertical;
      border: 2px solid #182018;
      padding: 10px;
      font: inherit;
      line-height: 1.5;
      background: white;
    }}
    .submit-panel {{
      position: sticky;
      bottom: 0;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-top: 18px;
      padding: 14px;
    }}
    .submit-panel button {{
      border: 3px solid #182018;
      background: #f1c85b;
      box-shadow: 3px 3px 0 #182018;
      padding: 10px 14px;
      font-weight: 900;
      cursor: pointer;
    }}
    .submit-status {{
      color: #475347;
      font-size: 0.92rem;
    }}
    @media (max-width: 720px) {{
      main {{ width: min(100% - 18px, 1180px); }}
      .submit-panel {{
        position: static;
        display: grid;
      }}
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <h1>Peter Zhou 电子订正卷</h1>
      <p class="meta">试卷编号：{html_lib.escape(paper["correction_paper_id"])}　生成时间：{html_lib.escape(paper["generated_at"])}</p>
    </header>
    <section class="paper-grid">
      {"".join(question_markup)}
    </section>
    <section class="submit-panel">
      <button type="button" data-correction-download>下载提交 JSON</button>
      <span class="submit-status" data-correction-status>草稿自动保存在当前浏览器。</span>
    </section>
    <script type="application/json" data-correction-config>{config_json}</script>
  </main>
  <script>
(function () {{
  var configNode = document.querySelector("[data-correction-config]");
  var config = JSON.parse(configNode.textContent);
  var draftKey = "peter-zhou:correction-paper-draft:" + config.source_artifact.correction_paper_id;
  function nowIso() {{ return new Date().toISOString(); }}
  function submissionId() {{
    return "submission-" + new Date().toISOString().replace(/[-:.TZ]/g, "").slice(0, 14);
  }}
  function fieldValue(id) {{
    var field = document.getElementById(id);
    return field ? field.value : "";
  }}
  function saveDraft() {{
    try {{
      var answers = {{}};
      config.items.forEach(function (item) {{
        answers[item.answer_element_id] = fieldValue(item.answer_element_id);
      }});
      localStorage.setItem(draftKey, JSON.stringify({{ saved_at: nowIso(), answers: answers }}));
    }} catch (error) {{}}
  }}
  function restoreDraft() {{
    try {{
      var raw = localStorage.getItem(draftKey);
      if (!raw) return;
      var draft = JSON.parse(raw);
      config.items.forEach(function (item) {{
        var field = document.getElementById(item.answer_element_id);
        if (field && draft.answers && draft.answers[item.answer_element_id]) {{
          field.value = draft.answers[item.answer_element_id];
        }}
      }});
    }} catch (error) {{}}
  }}
  function bundle() {{
    var now = nowIso();
    return {{
      schema_version: config.schema_version,
      submission_id: submissionId(),
      submission_source: config.submission_source,
      client_status: "submitted",
      created_at: now,
      submitted_at: now,
      source_artifact: config.source_artifact,
      items: config.items.map(function (item, index) {{
        var submitted = {{
          submission_item_id: "item-" + String(index + 1).padStart(4, "0"),
          target_kind: item.target_kind,
          subject: item.subject,
          answer_format: "text",
          student_answer: fieldValue(item.answer_element_id),
          answered_at: now
        }};
        if (item.target_kind === "original_wrong_question") {{
          submitted.wrong_question_id = item.wrong_question_id;
        }}
        if (item.target_kind === "stored_practice_question") {{
          submitted.practice_question_id = item.practice_question_id;
        }}
        return submitted;
      }})
    }};
  }}
  function downloadSubmission() {{
    var payload = bundle();
    var blob = new Blob([JSON.stringify(payload, null, 2)], {{ type: "application/json" }});
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = payload.submission_id + ".json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    var status = document.querySelector("[data-correction-status]");
    if (status) status.textContent = "已下载提交 JSON。";
  }}
  document.querySelectorAll(".answer-box").forEach(function (field) {{
    field.addEventListener("input", saveDraft);
  }});
  var button = document.querySelector("[data-correction-download]");
  if (button) button.addEventListener("click", downloadSubmission);
  restoreDraft();
}})();
  </script>
</body>
</html>
"""


def find_wrong_question(data_dir: Path, wrong_question_id: str) -> dict[str, Any]:
    for record in load_all_mistakes(data_dir):
        if record.get("wrong_question_id") == wrong_question_id:
            return record
    raise ValidationError(f"wrong question not found: {wrong_question_id}")


def render_correction_html(data_dir: Path, correction_paper_id: str) -> dict[str, Any]:
    index_path = data_dir / "correction-papers" / "index.json"
    papers = load_store(index_path)
    paper_index = None
    paper = None
    for index, candidate in enumerate(papers):
        if candidate.get("correction_paper_id") == correction_paper_id:
            validate_correction_paper(candidate)
            paper_index = index
            paper = candidate
            break
    if paper is None or paper_index is None:
        raise ValidationError(f"correction paper not found: {correction_paper_id}")

    html_ref = f"correction-papers/html/{correction_paper_id}/index.html"
    page_path = data_dir / html_ref
    original_records = [
        find_wrong_question(data_dir, wrong_question_id)
        for wrong_question_id in paper["source_wrong_question_ids"]
    ]
    practice_records = [
        find_practice_record(data_dir, practice_question_id)[3]
        for practice_question_id in paper["practice_question_ids"]
    ]
    markup = electronic_correction_html(data_dir, page_path, paper, original_records, practice_records, html_ref)
    if "{{" in markup or "}}" in markup:
        raise ValidationError("rendered HTML contains template placeholders")
    for forbidden in ["expected_answer", "solution_notes", "mistake-crops/"]:
        if forbidden in markup:
            raise ValidationError(f"rendered HTML must not leak {forbidden}")

    publish_directory(page_path.parent, {"index.html": markup}, validate_staged_correction_html)

    updated_paper = dict(paper)
    updated_paper["output_html_ref"] = html_ref
    papers[paper_index] = updated_paper
    atomic_write_json(index_path, papers)
    return {
        "correction_paper_id": correction_paper_id,
        "html_ref": html_ref,
        "item_count": len(original_records) + len(practice_records),
    }


def validate_staged_correction_html(stage: Path) -> None:
    staged = stage / "index.html"
    if not staged.is_file():
        raise ValidationError("staged correction HTML is missing")
    markup = staged.read_text(encoding="utf-8")
    for forbidden in ["expected_answer", "solution_notes", "mistake-crops/"]:
        if forbidden in markup:
            raise ValidationError(f"staged correction HTML leaks {forbidden}")


def generate_correction_paper(
    data_dir: Path,
    candidate_path: Path,
    now: str,
    max_wrong: int,
) -> dict[str, Any]:
    selected = selected_wrong_questions(data_dir, max_wrong)
    missing_answer_ids = [
        record["wrong_question_id"]
        for record in selected
        if not isinstance(record.get("correct_answer"), str)
        or not record["correct_answer"].strip()
    ]
    if missing_answer_ids:
        raise ValidationError(
            "correction-paper originals require an archived canonical correct_answer: "
            + ", ".join(missing_answer_ids)
        )
    pending_reviews = pending_printability_reviews(data_dir, selected)
    if pending_reviews:
        pending_ids = ", ".join(item["wrong_question_id"] for item in pending_reviews)
        raise ValidationError(
            "correction-paper printability review required before rendering: " + pending_ids
        )
    selected_ids = [record["wrong_question_id"] for record in selected]
    repeat_ids = [
        record["wrong_question_id"]
        for record in selected
        if needs_repeat_correction(record)
    ]
    candidate = load_candidate(candidate_path)
    require_repeat_transfer_coverage(candidate, repeat_ids)
    practice_records = persist_practice_questions(data_dir, candidate)
    practice_ids = [record["practice_question_id"] for record in practice_records]

    index_path = data_dir / "correction-papers" / "index.json"
    existing_papers = load_store(index_path)
    correction_paper_id = allocate_id("correction-paper", existing_papers)
    output_pdf_ref = f"correction-papers/files/{correction_paper_id}.pdf"
    write_student_pdf(data_dir, data_dir / output_pdf_ref, correction_paper_id, selected, practice_records, now)

    paper = {
        "correction_paper_id": correction_paper_id,
        "generated_at": now,
        "status": "generated",
        "source_wrong_question_ids": selected_ids,
        "practice_question_ids": practice_ids,
        "output_pdf_ref": output_pdf_ref,
        "contains_answers": False,
        "answer_attempts": [],
    }
    validate_correction_paper(paper)
    atomic_write_json(index_path, existing_papers + [paper])
    return {
        "correction_paper_id": correction_paper_id,
        "selected_wrong_question_ids": selected_ids,
        "repeat_correction_wrong_question_ids": repeat_ids,
        "practice_question_ids": practice_ids,
        "output_pdf_ref": output_pdf_ref,
    }


def load_correction_paper(data_dir: Path, correction_paper_id: str) -> dict[str, Any]:
    for record in load_store(data_dir / "correction-papers" / "index.json"):
        if record.get("correction_paper_id") == correction_paper_id:
            validate_correction_paper(record)
            return record
    raise ValidationError(f"correction paper not found: {correction_paper_id}")


def build_returned_prompt(
    data_dir: Path,
    correction_paper_id: str,
    returned_file: Path,
    output: Path,
) -> dict[str, Any]:
    if not returned_file.exists():
        raise ValidationError(f"returned file not found: {returned_file}")
    paper = load_correction_paper(data_dir, correction_paper_id)
    prompt = f"""# Peter Zhou Returned Correction Paper Prompt

Use model-native vision to read the returned answer sheet image/PDF. Do not use OCR as the primary path.

correction_paper_id: {correction_paper_id}
returned_file: {returned_file}

Saved CorrectionPaper metadata:

```json
{json.dumps(paper, ensure_ascii=False, indent=2)}
```

Recognition task:

- Read handwritten answers from the returned file.
- Match each answer back to saved original redo items and generated practice items.
- Original redo ids: {', '.join(paper['source_wrong_question_ids'])}
- Practice question ids: {', '.join(paper['practice_question_ids'])}
- Return structured answer attempts only; do not update durable JSON directly.
- If an answer or item match is ambiguous, mark it for user review instead of guessing.
"""
    atomic_write_text(output, prompt)
    return {"prompt_path": str(output), "correction_paper_id": correction_paper_id}


def next_attempt_id(attempts: list[dict[str, Any]]) -> str:
    return f"attempt-{len(attempts) + 1:04d}"


def record_original_attempt(
    data_dir: Path,
    wrong_question_id: str,
    student_answer: str,
    is_correct: bool,
    answered_at: str,
) -> dict[str, Any]:
    return shared_record_original_attempt(
        data_dir,
        wrong_question_id,
        student_answer,
        is_correct,
        answered_at,
    )


def find_practice_record(data_dir: Path, practice_question_id: str) -> tuple[Path, list[dict[str, Any]], int, dict[str, Any]]:
    return shared_find_practice_record(data_dir, practice_question_id)


def update_linked_mistake_practice_counters(
    data_dir: Path,
    linked_wrong_question_ids: list[str],
    is_correct: bool,
    answered_at: str,
) -> None:
    shared_update_linked_mistake_practice_counters(
        data_dir,
        linked_wrong_question_ids,
        is_correct,
        answered_at,
    )


def record_practice_attempt(
    data_dir: Path,
    practice_question_id: str,
    student_answer: str,
    is_correct: bool,
    answered_at: str,
) -> dict[str, Any]:
    return shared_record_practice_attempt(
        data_dir,
        practice_question_id,
        student_answer,
        is_correct,
        answered_at,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate and grade Peter Zhou correction practice.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate", help="generate correction paper metadata and practice records")
    generate.add_argument("--data-dir", required=True, type=Path)
    generate.add_argument("--candidate", required=True, type=Path)
    generate.add_argument("--now", required=True)
    generate.add_argument("--max-wrong", type=int, default=10)
    generate.add_argument("--json", action="store_true")

    original = subparsers.add_parser("record-original-attempt", help="record an original wrong-question redo")
    original.add_argument("--data-dir", required=True, type=Path)
    original.add_argument("--wrong-question-id", required=True)
    original.add_argument("--student-answer", required=True)
    original.add_argument("--is-correct", required=True)
    original.add_argument("--answered-at", required=True)
    original.add_argument("--json", action="store_true")

    practice = subparsers.add_parser("record-practice-attempt", help="record a generated practice answer")
    practice.add_argument("--data-dir", required=True, type=Path)
    practice.add_argument("--practice-question-id", required=True)
    practice.add_argument("--student-answer", required=True)
    practice.add_argument("--is-correct", required=True)
    practice.add_argument("--answered-at", required=True)
    practice.add_argument("--json", action="store_true")

    returned = subparsers.add_parser("build-returned-prompt", help="build returned answer-sheet recognition prompt")
    returned.add_argument("--data-dir", required=True, type=Path)
    returned.add_argument("--correction-paper-id", required=True)
    returned.add_argument("--returned-file", required=True, type=Path)
    returned.add_argument("--output", required=True, type=Path)
    returned.add_argument("--json", action="store_true")

    render_html = subparsers.add_parser("render-html", help="render an electronic correction-paper HTML page")
    render_html.add_argument("--data-dir", required=True, type=Path)
    render_html.add_argument("--correction-paper-id", required=True)
    render_html.add_argument("--json", action="store_true")

    args = parser.parse_args()

    try:
        if args.command == "generate":
            summary = generate_correction_paper(args.data_dir, args.candidate, args.now, args.max_wrong)
        elif args.command == "record-original-attempt":
            summary = record_original_attempt(
                args.data_dir,
                args.wrong_question_id,
                args.student_answer,
                parse_bool(args.is_correct),
                args.answered_at,
            )
        elif args.command == "record-practice-attempt":
            summary = record_practice_attempt(
                args.data_dir,
                args.practice_question_id,
                args.student_answer,
                parse_bool(args.is_correct),
                args.answered_at,
            )
        elif args.command == "build-returned-prompt":
            summary = build_returned_prompt(
                args.data_dir,
                args.correction_paper_id,
                args.returned_file,
                args.output,
            )
        elif args.command == "render-html":
            summary = render_correction_html(args.data_dir, args.correction_paper_id)
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"correction-practice: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
