#!/usr/bin/env python3
"""Persist validated RecognitionResult data into the Peter Zhou mistake bank."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from allocate_id import allocate_id
from json_store import atomic_write_json, load_store
from validate_record import (
    ValidationError,
    load_json,
    validate_crop_regions,
    validate_raw_mistake,
    validate_recognition_result,
    validate_source_document,
    validate_source_status_transition,
)


REVIEW_UPDATE_FIELDS = {
    "correct_answer",
    "confidence",
    "is_wrong",
    "context_text",
    "knowledge_tags",
    "original_question",
    "page_number",
    "question_number",
    "simple_mistake_analysis",
    "solution_outline",
    "student_answer",
    "text_marks",
}

PLACEHOLDER_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c020000000b4944415478da63fcff1f0003030200efbfa7db0000000049454e44ae426082"
)
LOW_RECOGNITION_CONFIDENCE = 0.8
AUTO_EXPAND_SEARCH_SCALE = 2.25
AUTO_EXPAND_MIN_VERTICAL_MARGIN = 120
AUTO_EXPAND_MIN_HORIZONTAL_MARGIN = 80
AUTO_EXPAND_CONTENT_PADDING = 12
AUTO_EXPAND_MAX_WIDTH_SCALE = 3.0
AUTO_EXPAND_MAX_HEIGHT_SCALE = 3.0
AUTO_EXPAND_MAX_IMAGE_WIDTH_FRACTION = 0.95
AUTO_EXPAND_MAX_IMAGE_HEIGHT_FRACTION = 0.65
AUTO_EXPAND_UNRELIABLE_CONTENT_FRACTION = 0.78
AUTO_EXPAND_FALLBACK_PADDING_SCALE = 0.18
AMBIGUOUS_RECOGNITION_HINTS = [
    "需复核",
    "需要复核",
    "待复核",
    "不确定",
    "不清楚",
    "看不清",
    "疑似",
    "可能",
    "字迹",
    "遮挡",
    "模糊",
    "unclear",
    "ambiguous",
    "uncertain",
]
REQUIRED_TEXT_MARK_RE = re.compile(
    r"(?:加点|着重号|(?:画|划)(?:横线|波浪线|线)(?:的)?(?:字|词|句|语句|部分))"
)
READING_CONTEXT_HINTS = [
    "according to the passage",
    "article",
    "passage",
    "poem",
    "reading",
    "story",
    "text",
    "人物形象",
    "文中",
    "文章",
    "文言",
    "现代文",
    "短文",
    "诗中",
    "诗歌",
    "赏析",
    "阅读",
    "选文",
]
READING_CONTEXT_PLACEHOLDERS = [
    "full text",
    "original passage",
    "see paper",
    "见试卷",
    "全文",
    "原文见",
    "需结合全文",
]
FULL_READING_CONTEXT_REQUIRED_HINTS = [
    "according to the passage",
    "based on the passage",
    "结合本文",
    "结合文章",
    "结合文本",
    "结合短文",
    "结合全文",
    "结合选文",
]
NO_STANDALONE_READING_CONTEXT_HINTS = [
    "无单独阅读原文",
    "题面自含作答信息",
]


def strip_source_question_label(text: str) -> str:
    return re.sub(
        r"^\s*(?:\d+[\.．、)]\s*|（\d+）\s*|\(\d+\)\s*)",
        "",
        text,
        count=1,
    ).strip()


def strip_reference_info(text: str) -> str:
    return re.sub(r"\s*参考信息\s*[:：].*$", "", text, flags=re.DOTALL).strip()


def clean_original_question(text: Any) -> str:
    return strip_source_question_label(strip_reference_info(str(text or "")))


def load_object(path: Path, field_name: str) -> dict[str, Any]:
    raw = load_json(path)
    if not isinstance(raw, dict):
        raise ValidationError(f"{field_name} must be a JSON object")
    return raw


def page_image_by_number(manifest: dict[str, Any]) -> dict[int, Path]:
    pages = manifest.get("pages")
    if not isinstance(pages, list):
        raise ValidationError("source manifest pages must be a list")
    indexed: dict[int, Path] = {}
    for page in pages:
        if not isinstance(page, dict):
            raise ValidationError("source manifest page entries must be objects")
        page_number = page.get("page_number")
        image_path = page.get("image_path")
        if not isinstance(page_number, int) or not isinstance(image_path, str):
            raise ValidationError("source manifest pages require page_number and image_path")
        indexed[page_number] = Path(image_path)
    return indexed


def document_image_path(manifest: dict[str, Any]) -> Path | None:
    value = manifest.get("document_image_path")
    if isinstance(value, str) and value:
        return Path(value)
    return None


def source_image_for_region(
    crop_region: dict[str, Any],
    manifest: dict[str, Any],
    indexed_pages: dict[int, Path],
) -> Path | None:
    if crop_region.get("image_ref") == "document":
        return document_image_path(manifest)
    return indexed_pages.get(crop_region["page_number"])


def pixel_box_from_normalized_bbox(image_size: tuple[int, int], bbox: dict[str, int]) -> tuple[int, int, int, int]:
    image_width, image_height = image_size
    left = int(image_width * bbox["x"] / 1000)
    top = int(image_height * bbox["y"] / 1000)
    right = int(image_width * (bbox["x"] + bbox["width"]) / 1000)
    bottom = int(image_height * (bbox["y"] + bbox["height"]) / 1000)
    left = min(max(left, 0), image_width - 1)
    top = min(max(top, 0), image_height - 1)
    right = min(max(right, left + 1), image_width)
    bottom = min(max(bottom, top + 1), image_height)
    return left, top, right, bottom


def expanded_search_box(
    image_size: tuple[int, int],
    pixel_box: tuple[int, int, int, int],
) -> tuple[int, int, int, int]:
    image_width, image_height = image_size
    left, top, right, bottom = pixel_box
    width = right - left
    height = bottom - top
    horizontal_margin = max(AUTO_EXPAND_MIN_HORIZONTAL_MARGIN, int(width * AUTO_EXPAND_SEARCH_SCALE))
    vertical_margin = max(AUTO_EXPAND_MIN_VERTICAL_MARGIN, int(height * AUTO_EXPAND_SEARCH_SCALE))
    return (
        max(0, left - horizontal_margin),
        max(0, top - vertical_margin),
        min(image_width, right + horizontal_margin),
        min(image_height, bottom + vertical_margin),
    )


def content_box_in_image(image: Any) -> tuple[int, int, int, int] | None:
    from PIL import ImageChops, ImageFilter

    grayscale = image.convert("L")
    blurred = grayscale.filter(ImageFilter.GaussianBlur(radius=5))
    edge_mask = ImageChops.difference(grayscale, blurred).point(lambda value: 255 if value > 10 else 0)
    dark_mask = grayscale.point(lambda value: 255 if value < 165 else 0)
    content_mask = ImageChops.lighter(edge_mask, dark_mask)
    return content_mask.getbbox()


def auto_expand_pixel_box(image: Any, pixel_box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    search_box = expanded_search_box(image.size, pixel_box)
    search_crop = image.crop(search_box)
    content_box = content_box_in_image(search_crop)
    if content_box is None:
        return pixel_box
    if content_box_is_unreliable(content_box, search_crop.size):
        return padded_pixel_box(image.size, pixel_box)

    search_left, search_top, _search_right, _search_bottom = search_box
    left = search_left + content_box[0] - AUTO_EXPAND_CONTENT_PADDING
    top = search_top + content_box[1] - AUTO_EXPAND_CONTENT_PADDING
    right = search_left + content_box[2] + AUTO_EXPAND_CONTENT_PADDING
    bottom = search_top + content_box[3] + AUTO_EXPAND_CONTENT_PADDING

    original_left, original_top, original_right, original_bottom = pixel_box
    left = min(left, original_left)
    top = min(top, original_top)
    right = max(right, original_right)
    bottom = max(bottom, original_bottom)

    image_width, image_height = image.size
    expanded_box = (
        min(max(left, 0), image_width - 1),
        min(max(top, 0), image_height - 1),
        min(max(right, left + 1), image_width),
        min(max(bottom, top + 1), image_height),
    )
    return clamp_auto_expanded_box(image.size, pixel_box, expanded_box)


def content_box_is_unreliable(
    content_box: tuple[int, int, int, int],
    search_size: tuple[int, int],
) -> bool:
    search_width, search_height = search_size
    content_width = content_box[2] - content_box[0]
    content_height = content_box[3] - content_box[1]
    return (
        content_width >= search_width * AUTO_EXPAND_UNRELIABLE_CONTENT_FRACTION
        or content_height >= search_height * AUTO_EXPAND_UNRELIABLE_CONTENT_FRACTION
    )


def padded_pixel_box(
    image_size: tuple[int, int],
    pixel_box: tuple[int, int, int, int],
) -> tuple[int, int, int, int]:
    image_width, image_height = image_size
    left, top, right, bottom = pixel_box
    width = right - left
    height = bottom - top
    horizontal_padding = max(AUTO_EXPAND_CONTENT_PADDING, int(width * AUTO_EXPAND_FALLBACK_PADDING_SCALE))
    vertical_padding = max(AUTO_EXPAND_CONTENT_PADDING, int(height * AUTO_EXPAND_FALLBACK_PADDING_SCALE))
    return (
        max(0, left - horizontal_padding),
        max(0, top - vertical_padding),
        min(image_width, right + horizontal_padding),
        min(image_height, bottom + vertical_padding),
    )


def clamp_auto_expanded_box(
    image_size: tuple[int, int],
    original_box: tuple[int, int, int, int],
    expanded_box: tuple[int, int, int, int],
) -> tuple[int, int, int, int]:
    image_width, image_height = image_size
    original_left, original_top, original_right, original_bottom = original_box
    original_width = original_right - original_left
    original_height = original_bottom - original_top
    max_width = max(
        original_width,
        min(
            int(image_width * AUTO_EXPAND_MAX_IMAGE_WIDTH_FRACTION),
            int(original_width * AUTO_EXPAND_MAX_WIDTH_SCALE),
        ),
    )
    max_height = max(
        original_height,
        min(
            int(image_height * AUTO_EXPAND_MAX_IMAGE_HEIGHT_FRACTION),
            int(original_height * AUTO_EXPAND_MAX_HEIGHT_SCALE),
        ),
    )
    left, top, right, bottom = expanded_box
    if right - left > max_width:
        center_x = (original_left + original_right) // 2
        left = center_x - max_width // 2
        right = left + max_width
    if bottom - top > max_height:
        center_y = (original_top + original_bottom) // 2
        top = center_y - max_height // 2
        bottom = top + max_height

    if left > original_left:
        left = original_left
        right = min(image_width, left + max_width)
    if right < original_right:
        right = original_right
        left = max(0, right - max_width)
    if top > original_top:
        top = original_top
        bottom = min(image_height, top + max_height)
    if bottom < original_bottom:
        bottom = original_bottom
        top = max(0, bottom - max_height)

    if left < 0:
        right = min(image_width, right - left)
        left = 0
    if top < 0:
        bottom = min(image_height, bottom - top)
        top = 0
    if right > image_width:
        left = max(0, left - (right - image_width))
        right = image_width
    if bottom > image_height:
        top = max(0, top - (bottom - image_height))
        bottom = image_height

    return (
        min(max(left, 0), image_width - 1),
        min(max(top, 0), image_height - 1),
        min(max(right, left + 1), image_width),
        min(max(bottom, top + 1), image_height),
    )


def crop_region_images(
    manifest: dict[str, Any],
    indexed_pages: dict[int, Path],
    crop_regions: list[dict[str, Any]],
) -> list[Any]:
    source_images = [
        source_image_for_region(region, manifest, indexed_pages)
        for region in crop_regions
    ]
    if any(not source_image or not source_image.exists() for source_image in source_images):
        return []
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValidationError("Pillow is required to crop wrong-question regions") from exc

    crops = []
    for region, source_image in zip(crop_regions, source_images):
        with Image.open(source_image) as image:
            rgb_image = image.convert("RGB")
            pixel_box = pixel_box_from_normalized_bbox(rgb_image.size, region["bbox"])
            if region.get("crop_policy") == "auto_expand":
                pixel_box = auto_expand_pixel_box(rgb_image, pixel_box)
            crop = rgb_image.crop(pixel_box)
            crops.append(crop)
    return crops


def save_crop_images(crops: list[Any], crop_path: Path) -> None:
    if not crops:
        crop_path.write_bytes(PLACEHOLDER_PNG)
        return
    if len(crops) == 1:
        crops[0].save(crop_path)
        return

    from PIL import Image

    width = max(crop.width for crop in crops)
    height = sum(crop.height for crop in crops)
    stitched = Image.new("RGB", (width, height), "white")
    y_offset = 0
    for crop in crops:
        stitched.paste(crop, (0, y_offset))
        y_offset += crop.height
    stitched.save(crop_path)


def write_crop_sidecar(
    crop_path: Path,
    recognition_result: dict[str, Any],
    wrong_question_id: str,
    crop_regions: list[dict[str, Any]],
) -> None:
    sidecar = crop_path.with_suffix(".crop.json")
    if len(crop_regions) <= 1:
        if sidecar.exists():
            sidecar.unlink()
        return

    atomic_write_json(
        sidecar,
        {
            "contract": "stitched-normalized-bbox-crop",
            "source_file_name": recognition_result["source_file_name"],
            "wrong_question_id": wrong_question_id,
            "crop_regions": crop_regions,
        },
    )


def persist_crop_artifact(
    data_dir: Path,
    recognition_result: dict[str, Any],
    wrong_question: dict[str, Any],
    wrong_question_id: str,
    manifest: dict[str, Any],
) -> str:
    crop_dir = data_dir / "mistake-crops"
    crop_dir.mkdir(parents=True, exist_ok=True)
    crop_ref = f"mistake-crops/{recognition_result['paper_id']}__{wrong_question_id}.png"
    crop_path = data_dir / crop_ref

    indexed_pages = page_image_by_number(manifest)
    crop_regions = wrong_question["crop_regions"]
    crops = crop_region_images(manifest, indexed_pages, crop_regions)
    save_crop_images(crops, crop_path)
    write_crop_sidecar(crop_path, recognition_result, wrong_question_id, crop_regions)
    return crop_ref


def persist_student_facing_assets(
    data_dir: Path,
    recognition_result: dict[str, Any],
    wrong_question: dict[str, Any],
    wrong_question_id: str,
    manifest: dict[str, Any],
) -> list[dict[str, Any]]:
    assets: list[dict[str, Any]] = []
    indexed_pages = page_image_by_number(manifest)
    asset_dir = data_dir / "student-assets"

    for index, asset in enumerate(wrong_question.get("student_facing_assets", []), start=1):
        if not isinstance(asset, dict):
            assets.append(asset)
            continue
        persisted = dict(asset)
        asset_regions = persisted.pop("asset_regions", None)
        if asset_regions:
            asset_dir.mkdir(parents=True, exist_ok=True)
            asset_ref = (
                f"student-assets/{recognition_result['paper_id']}__"
                f"{wrong_question_id}__asset-{index:03d}.png"
            )
            crops = crop_region_images(manifest, indexed_pages, asset_regions)
            save_crop_images(crops, data_dir / asset_ref)
            persisted["asset_ref"] = asset_ref
        assets.append(persisted)
    return assets


def raw_mistake_from_recognition(
    recognition_result: dict[str, Any],
    wrong_question: dict[str, Any],
    wrong_question_id: str,
    crop_image_ref: str,
    student_facing_assets: list[dict[str, Any]],
) -> dict[str, Any]:
    record = {
        "wrong_question_id": wrong_question_id,
        "paper_id": recognition_result["paper_id"],
        "paper_name": recognition_result["paper_name"],
        "paper_date": recognition_result["paper_date"],
        "source_file_name": recognition_result["source_file_name"],
        "subject": recognition_result["subject"],
        "question_number": wrong_question["question_number"],
        "page_number": wrong_question["page_number"],
        "question_kind": wrong_question.get("question_kind", "visual" if student_facing_assets else "text"),
        "is_wrong": wrong_question["is_wrong"],
        "crop_image_ref": crop_image_ref,
        "context_text": wrong_question.get("context_text", ""),
        "original_question": clean_original_question(wrong_question["original_question"]),
        "text_marks": wrong_question.get("text_marks", []),
        "formula_latex": wrong_question.get("formula_latex", []),
        "student_facing_assets": student_facing_assets,
        "student_answer": wrong_question["student_answer"],
        "correct_answer": wrong_question["correct_answer"],
        "simple_mistake_analysis": wrong_question["simple_mistake_analysis"],
        "solution_outline": wrong_question["solution_outline"],
        "knowledge_tags": wrong_question["knowledge_tags"],
        "confidence": wrong_question["confidence"],
        "correction": {
            "original_attempt_count": 0,
            "original_correct_count": 0,
            "similar_practice_count": 0,
            "similar_correct_count": 0,
            "last_attempt_at": None,
        },
        "original_attempts": [],
    }
    validate_raw_mistake(record)
    return record


def transition_source_to_processed(
    data_dir: Path,
    recognition_result: dict[str, Any],
    now: str,
) -> dict[str, Any]:
    source_path = data_dir / "source-documents.json"
    sources = load_store(source_path)
    for index, source in enumerate(sources):
        if source.get("file_name") != recognition_result["source_file_name"]:
            continue

        validate_source_document(source)
        previous_status = source["status"]
        if previous_status != "processing":
            validate_source_status_transition(previous_status, "processing")
        validate_source_status_transition("processing", "processed")

        updated = dict(source)
        updated["status"] = "processed"
        updated["paper_name"] = recognition_result["paper_name"]
        updated["paper_date"] = recognition_result["paper_date"]
        updated["subject"] = recognition_result["subject"]
        updated["processed_at"] = now
        validate_source_document(updated)
        sources[index] = updated
        atomic_write_json(source_path, sources)
        return updated

    raise ValidationError(f"source document not found: {recognition_result['source_file_name']}")


def source_file_name_from_inputs(recognition_result_path: Path, source_manifest_path: Path) -> str:
    for path in [recognition_result_path, source_manifest_path]:
        try:
            raw = load_json(path)
        except ValidationError:
            continue
        if isinstance(raw, dict) and isinstance(raw.get("source_file_name"), str):
            return raw["source_file_name"]
    return ""


def mark_source_failed(data_dir: Path, source_file_name: str, now: str, error_message: str) -> None:
    if not source_file_name:
        return
    source_path = data_dir / "source-documents.json"
    sources = load_store(source_path)
    for index, source in enumerate(sources):
        if source.get("file_name") != source_file_name:
            continue

        validate_source_document(source)
        if source["status"] != "failed":
            validate_source_status_transition(source["status"], "failed")
        updated = dict(source)
        updated["status"] = "failed"
        updated["error_message"] = error_message
        updated["failed_at"] = now
        validate_source_document(updated)
        sources[index] = updated
        atomic_write_json(source_path, sources)
        return


def natural_question_sort_key(value: Any) -> tuple[Any, ...]:
    parts = re.findall(r"\d+|\D+", str(value or ""))
    key: list[tuple[Any, ...]] = []
    for part in parts:
        if part.strip() == "":
            continue
        if part.isdigit():
            try:
                key.append((0, int(part), len(part)))
            except ValueError:
                key.append((1, part))
        else:
            key.append((1, part))
    return tuple(key)


def review_reasons_for_record(record: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    if record.get("confidence", 1) < LOW_RECOGNITION_CONFIDENCE:
        reasons.append("low_confidence")
    if not str(record.get("student_answer", "")).strip():
        reasons.append("missing_student_answer")
    if record.get("is_wrong") and not str(record.get("correct_answer", "")).strip():
        reasons.append("missing_correct_answer")

    review_text = "\n".join(
        str(record.get(field, ""))
        for field in [
            "student_answer",
            "correct_answer",
            "simple_mistake_analysis",
            "solution_outline",
            "original_question",
        ]
    ).lower()
    if any(hint.lower() in review_text for hint in AMBIGUOUS_RECOGNITION_HINTS):
        reasons.append("ambiguous_recognition")
    mark_source = "\n".join(
        str(record.get(field) or "") for field in ("context_text", "original_question")
    )
    if REQUIRED_TEXT_MARK_RE.search(mark_source) and not record.get("text_marks"):
        reasons.append("missing_text_marks")
    if is_reading_context_record(record):
        context_text = str(record.get("context_text", "")).strip()
        if not context_text:
            reasons.append("missing_reading_context")
        elif is_placeholder_reading_context(context_text):
            reasons.append("placeholder_reading_context")
        elif requires_full_reading_context(record) and is_insufficient_reading_context(context_text):
            reasons.append("insufficient_reading_context")
    return reasons


def is_reading_context_record(record: dict[str, Any]) -> bool:
    search_text = "\n".join(
        [
            str(record.get("subject", "")),
            str(record.get("original_question", "")),
            str(record.get("context_text", "")),
            " ".join(str(tag.get("tag", "")) for tag in record.get("knowledge_tags", []) if isinstance(tag, dict)),
        ]
    ).lower()
    return any(hint.lower() in search_text for hint in READING_CONTEXT_HINTS)


def is_placeholder_reading_context(context_text: str) -> bool:
    normalized = context_text.strip().lower()
    if len(normalized) >= 240:
        return False
    return any(placeholder.lower() in normalized for placeholder in READING_CONTEXT_PLACEHOLDERS)


def requires_full_reading_context(record: dict[str, Any]) -> bool:
    text = str(record.get("original_question", "")).lower()
    return any(hint.lower() in text for hint in FULL_READING_CONTEXT_REQUIRED_HINTS)


def is_insufficient_reading_context(context_text: str) -> bool:
    normalized = context_text.strip().lower()
    if any(hint.lower() in normalized for hint in NO_STANDALONE_READING_CONTEXT_HINTS):
        return False
    return len(normalized) < 120


def generate_review_report(
    source_document: dict[str, Any],
    mistakes: list[dict[str, Any]],
) -> dict[str, Any]:
    ordered_mistakes = sorted(
        mistakes,
        key=lambda record: (
            record["page_number"],
            natural_question_sort_key(record["question_number"]),
            record["wrong_question_id"],
        ),
    )
    visible = [record for record in ordered_mistakes if record["is_wrong"]]
    items = []
    for record in ordered_mistakes:
        review_reasons = review_reasons_for_record(record)
        items.append(
            {
                "wrong_question_id": record["wrong_question_id"],
                "subject": record["subject"],
                "page_number": record["page_number"],
                "question_number": record["question_number"],
                "context_text": record.get("context_text", ""),
                "original_question": record["original_question"],
                "text_marks": record.get("text_marks") or [],
                "student_answer": record["student_answer"],
                "correct_answer": record["correct_answer"],
                "simple_mistake_analysis": record["simple_mistake_analysis"],
                "solution_outline": record["solution_outline"],
                "knowledge_tags": record["knowledge_tags"],
                "confidence": record["confidence"],
                "needs_review": bool(review_reasons),
                "review_reasons": review_reasons,
                "is_wrong": record["is_wrong"],
                "crop_image_ref": record["crop_image_ref"],
            }
        )
    return {
        "paper_id": source_document["paper_id"],
        "paper_name": source_document["paper_name"],
        "source_file_name": source_document["file_name"],
        "status": source_document["status"],
        "wrong_question_count": len(visible),
        "needs_review_count": sum(1 for item in items if item["needs_review"]),
        "next_step": {
            "action": "user_review",
            "instruction": "入库已完成。请把本报告提供给用户审核，重点确认 needs_review=true 的条目、阅读题原文 context_text、题目截图、学生答案、正确答案和 is_wrong 判断；用户修改后用 apply-review 写回，用户不审核则保持 processed。",
        },
        "items": items,
    }


def source_document_by_paper_id(data_dir: Path, paper_id: str) -> dict[str, Any]:
    for source in load_store(data_dir / "source-documents.json"):
        if source.get("paper_id") == paper_id:
            validate_source_document(source)
            return source
    raise ValidationError(f"source document not found for paper_id: {paper_id}")


def mistake_store_paths(data_dir: Path) -> list[Path]:
    mistake_dir = data_dir / "mistake-bank"
    if not mistake_dir.exists():
        return []
    return sorted(mistake_dir.glob("*.json"))


def load_mistakes_for_paper(data_dir: Path, paper_id: str) -> list[dict[str, Any]]:
    mistakes: list[dict[str, Any]] = []
    for path in mistake_store_paths(data_dir):
        for record in load_store(path):
            if record.get("paper_id") == paper_id:
                validate_raw_mistake(record)
                mistakes.append(record)
    return sorted(
        mistakes,
        key=lambda record: (
            record["page_number"],
            natural_question_sort_key(record["question_number"]),
            record["wrong_question_id"],
        ),
    )


def review_report_from_store(data_dir: Path, paper_id: str) -> dict[str, Any]:
    source_document = source_document_by_paper_id(data_dir, paper_id)
    return generate_review_report(source_document, load_mistakes_for_paper(data_dir, paper_id))


def load_review_updates(path: Path) -> list[dict[str, Any]]:
    raw = load_json(path)
    if not isinstance(raw, dict) or not isinstance(raw.get("updates"), list):
        raise ValidationError("review updates must contain an updates list")
    updates = raw["updates"]
    for index, update in enumerate(updates):
        if not isinstance(update, dict):
            raise ValidationError(f"updates[{index}] must be an object")
        if not isinstance(update.get("wrong_question_id"), str):
            raise ValidationError(f"updates[{index}].wrong_question_id must be a string")
        for field in update:
            if field != "wrong_question_id" and field not in REVIEW_UPDATE_FIELDS:
                raise ValidationError(f"updates[{index}].{field} is not review-editable")
    return updates


def load_crop_updates(path: Path) -> list[dict[str, Any]]:
    raw = load_json(path)
    if not isinstance(raw, dict) or not isinstance(raw.get("updates"), list):
        raise ValidationError("crop updates must contain an updates list")
    updates = raw["updates"]
    for index, update in enumerate(updates):
        if not isinstance(update, dict):
            raise ValidationError(f"updates[{index}] must be an object")
        if not isinstance(update.get("wrong_question_id"), str):
            raise ValidationError(f"updates[{index}].wrong_question_id must be a string")
        allowed = {"wrong_question_id", "crop_regions"}
        for field in update:
            if field not in allowed:
                raise ValidationError(f"updates[{index}].{field} is not crop-editable")
        validate_crop_regions(update.get("crop_regions"))
    return updates


def confirm_source_document(data_dir: Path, paper_id: str, now: str) -> dict[str, Any]:
    source_path = data_dir / "source-documents.json"
    sources = load_store(source_path)
    for index, source in enumerate(sources):
        if source.get("paper_id") != paper_id:
            continue
        validate_source_document(source)
        validate_source_status_transition(source["status"], "confirmed")
        updated = dict(source)
        updated["status"] = "confirmed"
        updated["confirmed_at"] = now
        validate_source_document(updated)
        sources[index] = updated
        atomic_write_json(source_path, sources)
        return updated
    raise ValidationError(f"source document not found for paper_id: {paper_id}")


def apply_review_updates(
    data_dir: Path,
    paper_id: str,
    updates_path: Path,
    *,
    confirm: bool,
    now: str,
) -> dict[str, Any]:
    updates = {update["wrong_question_id"]: update for update in load_review_updates(updates_path)}
    updated_count = 0

    for store_path in mistake_store_paths(data_dir):
        records = load_store(store_path)
        changed = False
        for index, record in enumerate(records):
            if record.get("paper_id") != paper_id:
                continue
            update = updates.get(record.get("wrong_question_id"))
            if not update:
                continue
            updated = dict(record)
            for field, value in update.items():
                if field != "wrong_question_id":
                    updated[field] = value
            validate_raw_mistake(updated)
            records[index] = updated
            updated_count += 1
            changed = True
        if changed:
            atomic_write_json(store_path, records)

    if updates and updated_count != len(updates):
        raise ValidationError("one or more review updates did not match paper mistakes")

    if confirm:
        confirm_source_document(data_dir, paper_id, now)

    return {
        "updated": updated_count,
        "confirmed": confirm,
        "review_report": review_report_from_store(data_dir, paper_id),
    }


def update_canonical_recognition_crop_regions(
    data_dir: Path,
    paper_id: str,
    record: dict[str, Any],
    crop_regions: list[dict[str, Any]],
) -> bool:
    path = data_dir / "recognition-runs" / paper_id / "recognition-result.json"
    if not path.exists():
        return False
    raw = load_object(path, "recognition_result")
    validate_recognition_result(raw)
    matches = [
        index
        for index, wrong_question in enumerate(raw["wrong_questions"])
        if wrong_question.get("question_number") == record["question_number"]
        and wrong_question.get("page_number") == record["page_number"]
    ]
    if len(matches) != 1:
        return False
    raw["wrong_questions"][matches[0]] = dict(raw["wrong_questions"][matches[0]])
    raw["wrong_questions"][matches[0]]["crop_regions"] = crop_regions
    validate_recognition_result(raw)
    atomic_write_json(path, raw)
    return True


def repair_crop_artifacts(
    data_dir: Path,
    paper_id: str,
    updates_path: Path,
    source_manifest_path: Path | None = None,
) -> dict[str, Any]:
    updates = load_crop_updates(updates_path)
    manifest_path = source_manifest_path or data_dir / "source-manifests" / f"{paper_id}.json"
    manifest = load_object(manifest_path, "source_manifest")
    if manifest.get("paper_id") != paper_id:
        raise ValidationError("source manifest paper_id must match --paper-id")
    indexed_pages = page_image_by_number(manifest)
    records = {record["wrong_question_id"]: record for record in load_mistakes_for_paper(data_dir, paper_id)}
    source_document = source_document_by_paper_id(data_dir, paper_id)
    result_metadata = {
        "paper_id": paper_id,
        "source_file_name": source_document["file_name"],
    }

    updated_ids: list[str] = []
    updated_crop_refs: list[str] = []
    canonical_updates = 0
    for update in updates:
        wrong_question_id = update["wrong_question_id"]
        record = records.get(wrong_question_id)
        if not record:
            raise ValidationError(f"crop update did not match a paper mistake: {wrong_question_id}")
        crop_regions = update["crop_regions"]
        crop_ref = record["crop_image_ref"]
        crop_path = data_dir / crop_ref
        crop_path.parent.mkdir(parents=True, exist_ok=True)
        crops = crop_region_images(manifest, indexed_pages, crop_regions)
        save_crop_images(crops, crop_path)
        write_crop_sidecar(crop_path, result_metadata, wrong_question_id, crop_regions)
        if update_canonical_recognition_crop_regions(data_dir, paper_id, record, crop_regions):
            canonical_updates += 1
        updated_ids.append(wrong_question_id)
        updated_crop_refs.append(crop_ref)

    return {
        "paper_id": paper_id,
        "updated": len(updated_ids),
        "updated_wrong_question_ids": updated_ids,
        "updated_crop_refs": updated_crop_refs,
        "canonical_recognition_updates": canonical_updates,
    }


def ingest_recognition_result(
    data_dir: Path,
    recognition_result_path: Path,
    source_manifest_path: Path,
    now: str,
) -> dict[str, Any]:
    recognition_result = load_object(recognition_result_path, "recognition_result")
    validate_recognition_result(recognition_result)
    manifest = load_object(source_manifest_path, "source_manifest")
    if manifest.get("paper_id") != recognition_result["paper_id"]:
        raise ValidationError("source manifest paper_id must match RecognitionResult")
    if manifest.get("source_file_name") != recognition_result["source_file_name"]:
        raise ValidationError("source manifest source_file_name must match RecognitionResult")

    subject = recognition_result["subject"]
    store_path = data_dir / "mistake-bank" / f"{subject}.json"
    existing_records = load_store(store_path)
    new_records: list[dict[str, Any]] = []
    for wrong_question in recognition_result["wrong_questions"]:
        wrong_question_id = allocate_id("wrong-question", existing_records + new_records, subject)
        crop_ref = persist_crop_artifact(
            data_dir,
            recognition_result,
            wrong_question,
            wrong_question_id,
            manifest,
        )
        student_facing_assets = persist_student_facing_assets(
            data_dir,
            recognition_result,
            wrong_question,
            wrong_question_id,
            manifest,
        )
        new_records.append(
            raw_mistake_from_recognition(
                recognition_result,
                wrong_question,
                wrong_question_id,
                crop_ref,
                student_facing_assets,
            )
        )

    atomic_write_json(store_path, existing_records + new_records)
    source_document = transition_source_to_processed(data_dir, recognition_result, now)
    review_report = generate_review_report(source_document, new_records)
    return {
        "paper_id": recognition_result["paper_id"],
        "subject": subject,
        "persisted": len(new_records),
        "mistake_bank_ref": str(store_path),
        "review_report": review_report,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest a Peter Zhou RecognitionResult.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest = subparsers.add_parser("ingest", help="persist RecognitionResult into the mistake bank")
    ingest.add_argument("--data-dir", required=True, type=Path)
    ingest.add_argument("--recognition-result", required=True, type=Path)
    ingest.add_argument("--source-manifest", required=True, type=Path)
    ingest.add_argument("--now", required=True)
    ingest.add_argument("--json", action="store_true")

    report = subparsers.add_parser("review-report", help="derive a review report for one paper")
    report.add_argument("--data-dir", required=True, type=Path)
    report.add_argument("--paper-id", required=True)
    report.add_argument("--json", action="store_true")

    apply_review = subparsers.add_parser("apply-review", help="apply user review updates")
    apply_review.add_argument("--data-dir", required=True, type=Path)
    apply_review.add_argument("--paper-id", required=True)
    apply_review.add_argument("--updates", required=True, type=Path)
    apply_review.add_argument("--confirm", action="store_true")
    apply_review.add_argument("--now", required=True)
    apply_review.add_argument("--json", action="store_true")

    repair_crops = subparsers.add_parser("repair-crops", help="recrop stored wrong-question screenshots")
    repair_crops.add_argument("--data-dir", required=True, type=Path)
    repair_crops.add_argument("--paper-id", required=True)
    repair_crops.add_argument("--updates", required=True, type=Path)
    repair_crops.add_argument("--source-manifest", type=Path)
    repair_crops.add_argument("--json", action="store_true")

    args = parser.parse_args()

    try:
        if args.command == "ingest":
            summary = ingest_recognition_result(
                args.data_dir,
                args.recognition_result,
                args.source_manifest,
                args.now,
            )
        elif args.command == "review-report":
            summary = review_report_from_store(args.data_dir, args.paper_id)
        elif args.command == "apply-review":
            summary = apply_review_updates(
                args.data_dir,
                args.paper_id,
                args.updates,
                confirm=args.confirm,
                now=args.now,
            )
        elif args.command == "repair-crops":
            summary = repair_crop_artifacts(
                args.data_dir,
                args.paper_id,
                args.updates,
                args.source_manifest,
            )
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        if args.command == "ingest":
            try:
                source_file_name = source_file_name_from_inputs(
                    args.recognition_result,
                    args.source_manifest,
                )
                mark_source_failed(args.data_dir, source_file_name, args.now, str(exc))
            except ValidationError:
                pass
        print(f"intake-recognition: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
