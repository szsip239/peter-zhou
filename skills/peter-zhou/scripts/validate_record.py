#!/usr/bin/env python3
"""Validate Peter Zhou JSON records before durable persistence."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


SOURCE_STATUSES = {"new", "processing", "processed", "confirmed", "failed"}
SOURCE_STATUS_TRANSITIONS = {
    "new": {"new", "processing", "failed"},
    "processing": {"processing", "processed", "failed"},
    "processed": {"processed", "confirmed"},
    "confirmed": {"confirmed"},
    "failed": {"failed", "processing"},
}
SUBJECTS = {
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
}
ATTEMPT_PARENT_KINDS = {"practice-question", "wrong-question"}
CORRECTION_PAPER_STATUSES = {"generated", "answered", "reviewed"}
EXPLANATION_SECTIONS = {
    "common_traps",
    "follow_up_practice_plan",
    "method_card",
    "question_restatement",
    "root_cause",
    "step_by_step_solution",
    "student_mistake",
    "visual_explanation",
    "wrong_vs_right_comparison",
}
TEACHING_ILLUSTRATION_PURPOSES = {
    "concept_anchor",
    "root_cause_portrait",
    "solution_path",
    "trap_guardrail",
}
DEFAULT_EXPLANATION_ILLUSTRATIONS = {"root_cause_portrait"}
GENERATED_ASSET_KINDS = {
    "dynamic_visual",
    "html_page",
    "subject_diagram",
    "teaching_illustration",
}
GENERATED_ASSET_STATUSES = {"generated", "planned", "failed"}
OPTIONAL_GENERATION_TASK_KINDS = {
    "dynamic_visual",
    "knowledge_page",
    "subject_diagram",
    "video_search",
}
OPTIONAL_GENERATION_TASK_STATUSES = {"suggested", "confirmed", "generated", "skipped", "failed"}
INTERACTIVE_CHECK_KINDS = {"multiple_choice", "reflection", "short_answer", "true_false"}
DYNAMIC_VISUAL_STATUSES = {"generated", "planned", "skipped"}
GENERIC_EXPLANATION_PHRASES = {
    "认真审题",
    "多练习",
    "避免粗心",
    "注意细节",
    "下次小心",
    "待补充",
    "todo",
}
STUDENT_FACING_ASSET_TYPES = {
    "chart",
    "circuit",
    "diagram",
    "figure",
    "geometry",
    "graph",
    "map",
    "other",
    "table",
}
QUESTION_KINDS = {"text", "visual"}
CROP_POLICIES = {"auto_expand", "exact_bbox"}
TEXT_MARK_FIELDS = {"context_text", "original_question"}
TEXT_MARK_STYLES = {"dot", "underline", "wavy_underline"}
ANSWER_SUBMISSION_SCHEMA_VERSION = "answer_submission_bundle.v1"
ANSWER_SUBMISSION_SOURCES = {
    "agent_chat_review",
    "correction_paper_html",
    "correction_paper_scan",
    "explanation_practice_html",
    "knowledge_module_html",
}
ANSWER_SUBMISSION_CLIENT_STATUSES = {"draft", "submitted"}
ANSWER_FORMATS = {"text"}
ANSWER_SUBMISSION_TARGET_KINDS = {
    "inline_agent_chat_practice",
    "inline_explanation_practice",
    "inline_knowledge_practice",
    "original_wrong_question",
    "stored_practice_question",
}
INLINE_PRACTICE_FORBIDDEN_KEYS = {"expected_answer", "grading_basis", "solution_notes"}
KNOWLEDGE_MODULE_SCHEMA_VERSION = "knowledge_module_context.v1"
KNOWLEDGE_MODULE_ILLUSTRATION_PURPOSES = {"concept_anchor", "solution_path", "trap_guardrail"}
KNOWLEDGE_MODULE_LINKED_SECTIONS = {"first_principles", "scaffolded_example", "trap_guardrail"}
KNOWLEDGE_MODULE_FIVE_LENS = {"see", "decompose", "explain", "compare", "transfer"}


class ValidationError(ValueError):
    pass


def require_object(record: Any) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValidationError("record must be a JSON object")
    return record


def require_string(record: dict[str, Any], field: str, *, allow_empty: bool = False) -> str:
    value = record.get(field)
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ValidationError(f"{field} must be a non-empty string")
    return value


def require_nullable_string(record: dict[str, Any], field: str) -> None:
    value = record.get(field)
    if value is not None and not isinstance(value, str):
        raise ValidationError(f"{field} must be a string or null")


def require_optional_string(record: dict[str, Any], field: str, *, allow_empty: bool = True) -> None:
    if field in record:
        require_string(record, field, allow_empty=allow_empty)


def require_non_negative_int(record: dict[str, Any], field: str) -> None:
    value = record.get(field)
    if not isinstance(value, int) or value < 0:
        raise ValidationError(f"{field} must be a non-negative integer")


def require_bool(record: dict[str, Any], field: str) -> None:
    if field not in record or not isinstance(record[field], bool):
        raise ValidationError(f"{field} must be a boolean")


def require_confidence(record: dict[str, Any], field: str) -> None:
    value = record.get(field)
    if not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise ValidationError(f"{field} must be a number between 0 and 1")


def validate_paper_id(paper_id: str) -> None:
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", paper_id):
        raise ValidationError("paper_id must be lowercase kebab-case")


def validate_subject(subject: str) -> None:
    if subject not in SUBJECTS:
        raise ValidationError(f"subject must be one of {sorted(SUBJECTS)}")


def validate_source_document(raw: Any) -> None:
    record = require_object(raw)
    require_string(record, "file_name")
    paper_id = require_string(record, "paper_id")
    validate_paper_id(paper_id)

    status = require_string(record, "status")
    if status not in SOURCE_STATUSES:
        raise ValidationError(f"status must be one of {sorted(SOURCE_STATUSES)}")

    require_string(record, "paper_name", allow_empty=True)
    paper_date = require_string(record, "paper_date", allow_empty=True)
    if paper_date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", paper_date):
        raise ValidationError("paper_date must be YYYY-MM-DD or empty")

    subject = require_string(record, "subject")
    validate_subject(subject)

    require_nullable_string(record, "processed_at")
    require_nullable_string(record, "confirmed_at")
    require_non_negative_int(record, "retry_count")


def validate_source_status_transition(previous_status: str, next_status: str) -> None:
    if next_status not in SOURCE_STATUS_TRANSITIONS[previous_status]:
        raise ValidationError(f"invalid status transition from {previous_status} to {next_status}")


def validate_wrong_question_id(value: str, subject: str) -> None:
    if not re.fullmatch(r"[a-z]+-\d{4}", value):
        raise ValidationError("wrong_question_id must look like subject-0001")
    prefix = value.rsplit("-", 1)[0]
    if prefix != subject:
        raise ValidationError("wrong_question_id prefix must match subject")


def parse_subject_prefixed_id(value: str, field: str) -> str:
    if not re.fullmatch(r"[a-z]+-\d{4}", value):
        raise ValidationError(f"{field} must look like subject-0001")
    subject = value.rsplit("-", 1)[0]
    validate_subject(subject)
    return subject


def validate_knowledge_tags(raw: Any, subject: str) -> None:
    if not isinstance(raw, list):
        raise ValidationError("knowledge_tags must be a list")
    for index, tag in enumerate(raw):
        if not isinstance(tag, dict):
            raise ValidationError(f"knowledge_tags[{index}] must be an object")
        require_string(tag, "tag")
        tag_subject = require_string(tag, "subject")
        if tag_subject != subject:
            raise ValidationError(f"knowledge_tags[{index}].subject must match record subject")
        require_confidence(tag, "confidence")


def validate_knowledge_refs(raw: Any) -> None:
    if raw is None:
        return
    if not isinstance(raw, list) or not raw:
        raise ValidationError("knowledge_refs must be a non-empty list when provided")
    seen: set[tuple[str, str]] = set()
    for index, ref in enumerate(raw):
        if not isinstance(ref, dict):
            raise ValidationError(f"knowledge_refs[{index}] must be an object")
        node_id = require_string(ref, "node_id")
        role = require_string(ref, "role")
        if role not in {"primary", "secondary", "prerequisite"}:
            raise ValidationError(
                f"knowledge_refs[{index}].role must be primary, secondary, or prerequisite"
            )
        require_string(ref, "rationale")
        require_string(ref, "topic_id")
        require_string(ref, "graph_version")
        identity = (node_id, role)
        if identity in seen:
            raise ValidationError(f"knowledge_refs[{index}] duplicates node_id and role")
        seen.add(identity)


def validate_correction(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("correction must be an object")
    for field in [
        "original_attempt_count",
        "original_correct_count",
        "similar_practice_count",
        "similar_correct_count",
    ]:
        require_non_negative_int(raw, field)
    require_nullable_string(raw, "last_attempt_at")
    if "similar_practice_evidence_refs" in raw:
        refs = raw["similar_practice_evidence_refs"]
        if not isinstance(refs, list) or any(
            not isinstance(value, str) or not value for value in refs
        ):
            raise ValidationError("similar_practice_evidence_refs must be a list of strings")
        if len(refs) != len(set(refs)):
            raise ValidationError("similar_practice_evidence_refs must be unique")


def validate_print_review(raw: Any) -> None:
    if raw is None:
        return
    if not isinstance(raw, dict):
        raise ValidationError("print_review must be an object")
    status = require_string(raw, "status")
    if status not in {"approved", "rejected"}:
        raise ValidationError("print_review.status must be approved or rejected")
    require_string(raw, "reviewed_by")
    require_string(raw, "reviewed_at")
    payload_sha256 = require_string(raw, "payload_sha256")
    if not re.fullmatch(r"[0-9a-f]{64}", payload_sha256):
        raise ValidationError("print_review.payload_sha256 must be a lowercase SHA-256")
    issue_types = raw.get("issue_types")
    if not isinstance(issue_types, list) or any(
        not isinstance(value, str) or not value.strip() for value in issue_types
    ):
        raise ValidationError("print_review.issue_types must be a list of non-empty strings")
    if len(issue_types) != len(set(issue_types)):
        raise ValidationError("print_review.issue_types must be unique")
    require_string(raw, "review_notes", allow_empty=True)
    if status == "approved" and issue_types:
        raise ValidationError("approved print_review must not contain issue_types")
    if status == "rejected" and not issue_types:
        raise ValidationError("rejected print_review requires issue_types")


def validate_paper_metadata(record: dict[str, Any]) -> str:
    subject = require_string(record, "subject")
    validate_subject(subject)
    validate_paper_id(require_string(record, "paper_id"))
    require_string(record, "paper_name", allow_empty=True)
    paper_date = require_string(record, "paper_date", allow_empty=True)
    if paper_date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", paper_date):
        raise ValidationError("paper_date must be YYYY-MM-DD or empty")
    return subject


def validate_text_marks(raw: Any, record: dict[str, Any]) -> None:
    if raw is None:
        return
    if not isinstance(raw, list):
        raise ValidationError("text_marks must be a list")
    occupied: dict[str, list[tuple[int, int]]] = {field: [] for field in TEXT_MARK_FIELDS}
    for index, mark in enumerate(raw):
        field_name = f"text_marks[{index}]"
        if not isinstance(mark, dict):
            raise ValidationError(f"{field_name} must be an object")
        if set(mark) != {"field", "text", "occurrence", "style"}:
            raise ValidationError(
                f"{field_name} must contain exactly field, text, occurrence, style"
            )
        field = mark.get("field")
        if field not in TEXT_MARK_FIELDS:
            raise ValidationError(
                f"{field_name}.field must be context_text or original_question"
            )
        text = mark.get("text")
        if not isinstance(text, str) or not text:
            raise ValidationError(f"{field_name}.text must be a non-empty string")
        occurrence = mark.get("occurrence")
        if not isinstance(occurrence, int) or isinstance(occurrence, bool) or occurrence < 1:
            raise ValidationError(f"{field_name}.occurrence must be a positive integer")
        if mark.get("style") not in TEXT_MARK_STYLES:
            raise ValidationError(
                f"{field_name}.style must be dot, underline, or wavy_underline"
            )
        source = record.get(field)
        if not isinstance(source, str):
            raise ValidationError(f"{field_name}.field references a missing string")
        start = -1
        search_from = 0
        for _ in range(occurrence):
            start = source.find(text, search_from)
            if start < 0:
                raise ValidationError(
                    f"{field_name} does not match occurrence {occurrence} in {field}"
                )
            search_from = start + len(text)
        end = start + len(text)
        if any(start < prior_end and prior_start < end for prior_start, prior_end in occupied[field]):
            raise ValidationError(f"{field_name} overlaps another text mark")
        occupied[field].append((start, end))


def validate_raw_mistake(raw: Any) -> None:
    record = require_object(raw)
    subject = validate_paper_metadata(record)
    validate_wrong_question_id(require_string(record, "wrong_question_id"), subject)

    require_string(record, "source_file_name")
    require_string(record, "question_number", allow_empty=True)
    require_non_negative_int(record, "page_number")
    validate_question_kind(record.get("question_kind", "text"))
    require_bool(record, "is_wrong")
    crop_image_ref = require_string(record, "crop_image_ref")
    require_optional_string(record, "context_text", allow_empty=True)
    require_string(record, "original_question", allow_empty=True)
    validate_text_marks(record.get("text_marks"), record)
    validate_formula_latex(record.get("formula_latex"))
    validate_student_facing_assets(
        record.get("student_facing_assets"),
        allow_asset_ref=True,
        crop_image_ref=crop_image_ref,
    )
    require_string(record, "student_answer", allow_empty=True)
    require_string(record, "correct_answer", allow_empty=True)
    require_string(record, "simple_mistake_analysis", allow_empty=True)
    require_string(record, "solution_outline", allow_empty=True)
    validate_knowledge_tags(record.get("knowledge_tags"), subject)
    validate_knowledge_refs(record.get("knowledge_refs"))
    require_confidence(record, "confidence")
    validate_correction(record.get("correction"))
    validate_print_review(record.get("print_review"))
    if not isinstance(record.get("original_attempts"), list):
        raise ValidationError("original_attempts must be a list")


def validate_model_metadata(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("model must be an object")
    require_string(raw, "provider")
    require_string(raw, "model")
    require_bool(raw, "fallback_used")


def validate_crop_regions(raw: Any) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("crop_regions must be a non-empty list")
    for index, crop in enumerate(raw):
        if not isinstance(crop, dict):
            raise ValidationError(f"crop_regions[{index}] must be an object")
        require_non_negative_int(crop, "page_number")
        image_ref = require_string(crop, "image_ref")
        if image_ref not in {"document", "page"}:
            raise ValidationError(f"crop_regions[{index}].image_ref must be document or page")
        if "crop_policy" in crop:
            crop_policy = require_string(crop, "crop_policy")
            if crop_policy not in CROP_POLICIES:
                raise ValidationError(
                    f"crop_regions[{index}].crop_policy must be one of {sorted(CROP_POLICIES)}"
                )
        validate_bbox(crop.get("bbox"), f"crop_regions[{index}].bbox")
        require_string(crop, "description")


def validate_question_kind(value: Any) -> None:
    if not isinstance(value, str) or value not in QUESTION_KINDS:
        raise ValidationError(f"question_kind must be one of {sorted(QUESTION_KINDS)}")


def validate_formula_latex(raw: Any, field: str = "formula_latex") -> None:
    if raw is None:
        return
    if not isinstance(raw, list):
        raise ValidationError(f"{field} must be a list when provided")
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValidationError(f"{field}[{index}] must be an object")
        require_string(item, "text")
        require_string(item, "latex")


def validate_asset_ref(asset_ref: Any, field: str, crop_image_ref: str | None) -> None:
    if not isinstance(asset_ref, str) or not asset_ref.strip():
        raise ValidationError(f"{field} must be a non-empty string")
    if asset_ref == crop_image_ref or asset_ref.startswith("mistake-crops/") or "/mistake-crops/" in asset_ref:
        raise ValidationError(f"{field} must not point to the raw wrong-question crop")
    if not asset_ref.startswith("student-assets/"):
        raise ValidationError(f"{field} must point inside student-assets/")


def validate_student_facing_assets(
    raw: Any,
    field: str = "student_facing_assets",
    *,
    allow_asset_regions: bool = False,
    allow_asset_ref: bool = False,
    crop_image_ref: str | None = None,
) -> None:
    if raw is None:
        return
    if not isinstance(raw, list):
        raise ValidationError(f"{field} must be a list when provided")
    for index, asset in enumerate(raw):
        if not isinstance(asset, dict):
            raise ValidationError(f"{field}[{index}] must be an object")
        asset_type = require_string(asset, "asset_type")
        if asset_type not in STUDENT_FACING_ASSET_TYPES:
            raise ValidationError(
                f"{field}[{index}].asset_type must be one of {sorted(STUDENT_FACING_ASSET_TYPES)}"
            )
        require_string(asset, "title", allow_empty=True)
        require_string(asset, "content")
        if "latex" in asset:
            require_string(asset, "latex", allow_empty=True)
        if "asset_regions" in asset:
            if not allow_asset_regions:
                raise ValidationError(f"{field}[{index}].asset_regions is only allowed before ingestion")
            asset_regions = asset["asset_regions"]
            if not isinstance(asset_regions, list):
                raise ValidationError(f"{field}[{index}].asset_regions must be an array")
            if asset_regions:
                validate_crop_regions(asset_regions)
        if "asset_ref" in asset:
            if not allow_asset_ref:
                raise ValidationError(f"{field}[{index}].asset_ref is only allowed after ingestion")
            validate_asset_ref(asset["asset_ref"], f"{field}[{index}].asset_ref", crop_image_ref)


def validate_bbox(raw: Any, field: str) -> None:
    if not isinstance(raw, dict):
        raise ValidationError(f"{field} must be an object")
    for key in ["x", "y", "width", "height"]:
        if not isinstance(raw.get(key), int):
            raise ValidationError(f"{field}.{key} must be an integer")
    if not 0 <= raw["x"] <= 1000 or not 0 <= raw["y"] <= 1000:
        raise ValidationError(f"{field}.x and {field}.y must be between 0 and 1000")
    if not 1 <= raw["width"] <= 1000 or not 1 <= raw["height"] <= 1000:
        raise ValidationError(f"{field}.width and {field}.height must be between 1 and 1000")
    if raw["x"] + raw["width"] > 1000 or raw["y"] + raw["height"] > 1000:
        raise ValidationError(f"{field} must stay within the 0-1000 image coordinate space")


def validate_recognized_wrong_question(raw: Any, subject: str) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("wrong_questions entries must be objects")
    require_string(raw, "question_number", allow_empty=True)
    require_non_negative_int(raw, "page_number")
    validate_question_kind(raw.get("question_kind", "text"))
    require_bool(raw, "is_wrong")
    validate_crop_regions(raw.get("crop_regions"))
    require_optional_string(raw, "context_text", allow_empty=True)
    require_string(raw, "original_question", allow_empty=True)
    validate_text_marks(raw.get("text_marks"), raw)
    validate_formula_latex(raw.get("formula_latex"))
    validate_student_facing_assets(raw.get("student_facing_assets"), allow_asset_regions=True)
    require_string(raw, "student_answer", allow_empty=True)
    require_string(raw, "correct_answer", allow_empty=True)
    require_string(raw, "simple_mistake_analysis", allow_empty=True)
    require_string(raw, "solution_outline", allow_empty=True)
    validate_knowledge_tags(raw.get("knowledge_tags"), subject)
    require_confidence(raw, "confidence")


def validate_recognition_result(raw: Any) -> None:
    record = require_object(raw)
    subject = validate_paper_metadata(record)
    require_string(record, "source_file_name")
    validate_model_metadata(record.get("model"))

    wrong_questions = record.get("wrong_questions")
    if not isinstance(wrong_questions, list):
        raise ValidationError("wrong_questions must be a list")
    for wrong_question in wrong_questions:
        validate_recognized_wrong_question(wrong_question, subject)


def validate_practice_question_id(value: str, subject: str) -> None:
    expected = f"practice-{subject}-"
    if not value.startswith(expected) or not re.fullmatch(r"practice-[a-z]+-\d{4}", value):
        raise ValidationError("practice_question_id must look like practice-<subject>-0001")


def validate_any_practice_question_id(value: str) -> None:
    match = re.fullmatch(r"practice-([a-z]+)-\d{4}", value)
    if not match:
        raise ValidationError("practice_question_id must look like practice-<subject>-0001")
    validate_subject(match.group(1))


def validate_attempt_id(value: str) -> None:
    if not re.fullmatch(r"attempt-\d{4}", value):
        raise ValidationError("attempt_id must look like attempt-0001")


def validate_answer_attempt(raw: Any) -> None:
    record = require_object(raw)
    validate_attempt_id(require_string(record, "attempt_id"))
    subject = require_string(record, "subject")
    validate_subject(subject)

    parent_kind = require_string(record, "parent_kind")
    if parent_kind not in ATTEMPT_PARENT_KINDS:
        raise ValidationError(f"parent_kind must be one of {sorted(ATTEMPT_PARENT_KINDS)}")

    parent_id = require_string(record, "parent_id")
    if parent_kind == "practice-question":
        validate_practice_question_id(parent_id, subject)
    else:
        validate_wrong_question_id(parent_id, subject)

    require_string(record, "answered_at")
    require_string(record, "student_answer", allow_empty=True)
    require_bool(record, "is_correct")
    require_nullable_string(record, "evidence_ref")


def validate_any_wrong_question_ids(raw: Any) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("source_wrong_question_ids must be a non-empty list")
    for index, wrong_id in enumerate(raw):
        if not isinstance(wrong_id, str):
            raise ValidationError(f"source_wrong_question_ids[{index}] must be a string")
        try:
            parse_subject_prefixed_id(wrong_id, "source_wrong_question_ids")
        except ValidationError as exc:
            raise ValidationError(f"source_wrong_question_ids[{index}]: {exc}") from exc


def validate_practice_question_ids(raw: Any) -> None:
    if not isinstance(raw, list):
        raise ValidationError("practice_question_ids must be a list")
    for index, practice_id in enumerate(raw):
        if not isinstance(practice_id, str):
            raise ValidationError(f"practice_question_ids[{index}] must be a string")
        try:
            validate_any_practice_question_id(practice_id)
        except ValidationError as exc:
            raise ValidationError(f"practice_question_ids[{index}]: {exc}") from exc


def validate_correction_paper_id(value: str) -> None:
    if not re.fullmatch(r"correction-paper-\d{4}", value):
        raise ValidationError("correction_paper_id must look like correction-paper-0001")


def validate_correction_paper(raw: Any) -> None:
    record = require_object(raw)
    validate_correction_paper_id(require_string(record, "correction_paper_id"))
    require_string(record, "generated_at")

    status = require_string(record, "status")
    if status not in CORRECTION_PAPER_STATUSES:
        raise ValidationError(f"status must be one of {sorted(CORRECTION_PAPER_STATUSES)}")

    validate_any_wrong_question_ids(record.get("source_wrong_question_ids"))
    validate_practice_question_ids(record.get("practice_question_ids"))
    require_string(record, "output_pdf_ref")
    require_bool(record, "contains_answers")
    if record["contains_answers"]:
        raise ValidationError("contains_answers must be false")
    if not isinstance(record.get("answer_attempts"), list):
        raise ValidationError("answer_attempts must be a list")


def validate_explanation_id(value: str, subject: str) -> None:
    expected = f"explanation-{subject}-"
    if not value.startswith(expected) or not re.fullmatch(r"explanation-[a-z]+-\d{4}", value):
        raise ValidationError("explanation_id must look like explanation-<subject>-0001")


def validate_video_recommendations(raw: Any) -> None:
    if not isinstance(raw, list):
        raise ValidationError("video_recommendations must be a list")
    for index, video in enumerate(raw):
        if not isinstance(video, dict):
            raise ValidationError(f"video_recommendations[{index}] must be an object")
        require_string(video, "title")
        require_string(video, "url")
        try:
            require_string(video, "source")
            require_string(video, "reason")
            require_string(video, "retrieved_at")
            require_string(video, "verification_note")
        except ValidationError as exc:
            raise ValidationError(f"verified video recommendation required: {exc}") from exc


def validate_teaching_illustrations(raw: Any) -> None:
    if not isinstance(raw, list):
        raise ValidationError("teaching_illustrations must be a list")
    purposes = set()
    for index, illustration in enumerate(raw):
        if not isinstance(illustration, dict):
            raise ValidationError(f"teaching_illustrations[{index}] must be an object")
        purpose = require_string(illustration, "purpose")
        if purpose not in TEACHING_ILLUSTRATION_PURPOSES:
            raise ValidationError(
                f"teaching_illustrations[{index}].purpose must be one of {sorted(TEACHING_ILLUSTRATION_PURPOSES)}"
            )
        purposes.add(purpose)
        linked_section = require_string(illustration, "linked_section")
        if linked_section not in EXPLANATION_SECTIONS:
            raise ValidationError(f"teaching_illustrations[{index}].linked_section must reference an explanation section")
        style = require_string(illustration, "style")
        if style != "xiaohei":
            raise ValidationError(f"teaching_illustrations[{index}].style must be xiaohei")
        require_string(illustration, "structure_type")
        require_string(illustration, "core_idea")
        require_string(illustration, "prompt")
        require_string(illustration, "alt_text")
        require_nullable_string(illustration, "image_ref")
        require_bool(illustration, "needs_review")
    missing = sorted(DEFAULT_EXPLANATION_ILLUSTRATIONS - purposes)
    if missing:
        raise ValidationError(f"teaching_illustrations missing default purposes: {missing}")


def validate_generated_assets(raw: Any) -> None:
    if not isinstance(raw, list):
        raise ValidationError("generated_assets must be a list")
    for index, asset in enumerate(raw):
        if not isinstance(asset, dict):
            raise ValidationError(f"generated_assets[{index}] must be an object")
        asset_kind = require_string(asset, "asset_kind")
        if asset_kind not in GENERATED_ASSET_KINDS:
            raise ValidationError(f"generated_assets[{index}].asset_kind must be one of {sorted(GENERATED_ASSET_KINDS)}")
        require_string(asset, "asset_ref")
        status = require_string(asset, "status")
        if status not in GENERATED_ASSET_STATUSES:
            raise ValidationError(f"generated_assets[{index}].status must be one of {sorted(GENERATED_ASSET_STATUSES)}")


def validate_optional_generation_tasks(raw: Any) -> None:
    if not isinstance(raw, list):
        raise ValidationError("optional_generation_tasks must be a list")
    for index, task in enumerate(raw):
        if not isinstance(task, dict):
            raise ValidationError(f"optional_generation_tasks[{index}] must be an object")
        task_kind = require_string(task, "task_kind")
        if task_kind not in OPTIONAL_GENERATION_TASK_KINDS:
            raise ValidationError(
                f"optional_generation_tasks[{index}].task_kind must be one of {sorted(OPTIONAL_GENERATION_TASK_KINDS)}"
            )
        asset_kind = require_string(task, "asset_kind")
        if asset_kind not in GENERATED_ASSET_KINDS:
            raise ValidationError(
                f"optional_generation_tasks[{index}].asset_kind must be one of {sorted(GENERATED_ASSET_KINDS)}"
            )
        require_string(task, "label")
        require_string(task, "reason")
        status = require_string(task, "status")
        if status not in OPTIONAL_GENERATION_TASK_STATUSES:
            raise ValidationError(
                f"optional_generation_tasks[{index}].status must be one of {sorted(OPTIONAL_GENERATION_TASK_STATUSES)}"
            )
        require_bool(task, "confirmation_required")
        if not task["confirmation_required"]:
            raise ValidationError("optional_generation_tasks are high-cost actions and require confirmation")


def validate_explanation_sections(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("sections must be an object")
    missing = sorted(EXPLANATION_SECTIONS - set(raw))
    if missing:
        raise ValidationError(f"sections missing required keys: {missing}")
    for section in sorted(EXPLANATION_SECTIONS):
        require_string(raw, section)


def validate_teaching_sequence(raw: Any) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("teaching_sequence must be a non-empty list")
    for index, step in enumerate(raw):
        if not isinstance(step, dict):
            raise ValidationError(f"teaching_sequence[{index}] must be an object")
        require_string(step, "step_id")
        require_string(step, "title")
        require_string(step, "goal")
        require_string(step, "teacher_explanation")
        require_string(step, "student_action")
        require_string(step, "reveal")


def validate_interactive_checks(raw: Any) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("interactive_checks must be a non-empty list")
    for index, check in enumerate(raw):
        if not isinstance(check, dict):
            raise ValidationError(f"interactive_checks[{index}] must be an object")
        require_string(check, "check_id")
        check_kind = require_string(check, "check_kind")
        if check_kind not in INTERACTIVE_CHECK_KINDS:
            raise ValidationError(f"interactive_checks[{index}].check_kind must be one of {sorted(INTERACTIVE_CHECK_KINDS)}")
        require_string(check, "question")
        require_string(check, "expected_answer")
        require_string(check, "feedback")


def validate_transfer_practice_questions(raw: Any) -> None:
    if raw is None:
        return
    if not isinstance(raw, list) or not 2 <= len(raw) <= 3:
        raise ValidationError("transfer_practice_questions must contain 2-3 concrete questions when provided")
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValidationError(f"transfer_practice_questions[{index}] must be an object")
        require_string(item, "question")
        require_string(item, "expected_answer")
        require_string(item, "solution_notes")
        require_string(item, "difficulty_tier")


def validate_dynamic_visual_plan(raw: Any) -> None:
    if raw is None:
        return
    if not isinstance(raw, dict):
        raise ValidationError("dynamic_visual_plan must be an object or null")
    require_string(raw, "visual_kind")
    require_string(raw, "summary")
    steps = raw.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ValidationError("dynamic_visual_plan.steps must be a non-empty list")
    for index, step in enumerate(steps):
        if not isinstance(step, str) or not step.strip():
            raise ValidationError(f"dynamic_visual_plan.steps[{index}] must be a non-empty string")
    status = require_string(raw, "status")
    if status not in DYNAMIC_VISUAL_STATUSES:
        raise ValidationError(f"dynamic_visual_plan.status must be one of {sorted(DYNAMIC_VISUAL_STATUSES)}")
    require_bool(raw, "confirmation_required")
    if not raw["confirmation_required"]:
        raise ValidationError("dynamic_visual_plan requires confirmation before generating a dynamic asset")


def validate_student_reasoning_reconstruction(raw: Any) -> None:
    if raw is None:
        return
    if not isinstance(raw, dict):
        raise ValidationError("student_reasoning_reconstruction must be an object when provided")
    likely_steps = raw.get("likely_steps")
    if not isinstance(likely_steps, list) or not likely_steps:
        raise ValidationError("student_reasoning_reconstruction.likely_steps must be a non-empty list")
    for index, step in enumerate(likely_steps):
        if not isinstance(step, str) or not step.strip():
            raise ValidationError(f"student_reasoning_reconstruction.likely_steps[{index}] must be a non-empty string")
    require_string(raw, "misapplied_rule")
    require_string(raw, "why_it_looked_reasonable")
    require_string(raw, "missing_check")


def validate_core_concept_analysis(raw: Any) -> None:
    if raw is None:
        return
    if not isinstance(raw, dict):
        raise ValidationError("core_concept_analysis must be an object")
    for field in [
        "core_knowledge_point",
        "first_principle",
        "examiner_intent",
        "why_this_question_tests_it",
        "invariant_across_variants",
        "extension_to_this_question",
    ]:
        try:
            require_string(raw, field)
        except ValidationError as exc:
            raise ValidationError(f"core_concept_analysis.{field}: {exc}") from exc


def validate_explanation_quality(record: dict[str, Any]) -> None:
    summary = require_string(record, "summary")
    systematic = require_string(record, "systematic_explanation")
    texts = [summary, systematic]
    sections = record.get("sections")
    if isinstance(sections, dict):
        texts.extend(str(sections.get(section, "")) for section in sorted(EXPLANATION_SECTIONS))

    placeholder_hits = 0
    for text in texts:
        normalized = text.strip().lower()
        if not normalized:
            raise ValidationError("explanation quality: explanation text must not be empty")
        if any(phrase in normalized for phrase in GENERIC_EXPLANATION_PHRASES):
            placeholder_hits += 1

    if placeholder_hits >= max(2, len(texts) // 2):
        raise ValidationError("explanation quality: explanation is too generic")


def validate_explanation_artifact(raw: Any) -> None:
    record = require_object(raw)
    subject = require_string(record, "subject")
    validate_subject(subject)
    validate_explanation_id(require_string(record, "explanation_id"), subject)
    validate_wrong_question_id(require_string(record, "wrong_question_id"), subject)
    require_string(record, "generated_at")
    require_string(record, "summary")
    require_string(record, "systematic_explanation")
    validate_explanation_sections(record.get("sections"))
    validate_teaching_sequence(record.get("teaching_sequence"))
    validate_interactive_checks(record.get("interactive_checks"))
    validate_transfer_practice_questions(record.get("transfer_practice_questions"))
    validate_dynamic_visual_plan(record.get("dynamic_visual_plan"))
    validate_core_concept_analysis(record.get("core_concept_analysis"))
    validate_student_reasoning_reconstruction(record.get("student_reasoning_reconstruction"))
    validate_explanation_quality(record)
    validate_teaching_illustrations(record.get("teaching_illustrations"))
    validate_generated_assets(record.get("generated_assets"))
    validate_optional_generation_tasks(record.get("optional_generation_tasks"))
    validate_video_recommendations(record.get("video_recommendations"))
    require_nullable_string(record, "html_ref")
    validate_model_metadata(record.get("model"))


def validate_subject_list(raw: Any, field: str) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError(f"{field} must be a non-empty list")
    for index, subject in enumerate(raw):
        if not isinstance(subject, str):
            raise ValidationError(f"{field}[{index}] must be a string")
        validate_subject(subject)


def validate_learning_preferences(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("learning_preferences must be an object")
    require_string(raw, "explanation_style")
    require_bool(raw, "video_recommendations")


def validate_learning_profile(raw: Any) -> None:
    record = require_object(raw)
    if "student_id" in record:
        raise ValidationError("student_id is not used in the single-user local profile")
    profile_id = require_string(record, "profile_id")
    if profile_id != "local-learning-profile":
        raise ValidationError("profile_id must be local-learning-profile")
    require_string(record, "grade_level")
    require_string(record, "exam_region", allow_empty=True)
    validate_subject_list(record.get("subjects"), "subjects")
    validate_learning_preferences(record.get("learning_preferences"))
    require_string(record, "updated_at")


def validate_linked_wrong_questions(raw: Any, subject: str) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("linked_wrong_question_ids must be a non-empty list")
    for index, wrong_id in enumerate(raw):
        if not isinstance(wrong_id, str):
            raise ValidationError(f"linked_wrong_question_ids[{index}] must be a string")
        try:
            validate_wrong_question_id(wrong_id, subject)
        except ValidationError as exc:
            raise ValidationError(f"linked_wrong_question_ids[{index}]: {exc}") from exc


def validate_practice_question(raw: Any) -> None:
    record = require_object(raw)
    subject = require_string(record, "subject")
    validate_subject(subject)
    validate_practice_question_id(require_string(record, "practice_question_id"), subject)
    validate_linked_wrong_questions(record.get("linked_wrong_question_ids"), subject)
    require_string(record, "question")
    require_string(record, "expected_answer")
    require_string(record, "solution_notes", allow_empty=True)
    require_string(record, "difficulty_tier")
    validate_knowledge_tags(record.get("knowledge_tags"), subject)
    if not isinstance(record.get("answer_attempts"), list):
        raise ValidationError("answer_attempts must be a list")


def validate_submission_id(value: str) -> None:
    if not re.fullmatch(r"submission-[a-z0-9]+(?:-[a-z0-9]+)*", value):
        raise ValidationError("submission_id must look like submission-...")


def validate_submission_item_id(value: str) -> None:
    if not re.fullmatch(r"item-\d{4}", value):
        raise ValidationError("submission_item_id must look like item-0001")


def reject_forbidden_inline_keys(raw: Any, path: str = "item") -> None:
    if isinstance(raw, dict):
        for key, value in raw.items():
            if key in INLINE_PRACTICE_FORBIDDEN_KEYS:
                raise ValidationError(f"{path}.{key} must not be included in student-facing submissions")
            reject_forbidden_inline_keys(value, f"{path}.{key}")
    elif isinstance(raw, list):
        for index, value in enumerate(raw):
            reject_forbidden_inline_keys(value, f"{path}[{index}]")


def validate_source_artifact(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("source_artifact must be an object")
    artifact_kind = require_string(raw, "artifact_kind")
    if artifact_kind not in {
        "agent_chat_review",
        "correction_paper",
        "explanation_page",
        "knowledge_module",
    }:
        raise ValidationError(
            "source_artifact.artifact_kind is unsupported"
        )
    if artifact_kind == "agent_chat_review":
        workflow_id = require_string(raw, "workflow_id")
        if not re.fullmatch(r"workflow-agent-chat-review-[a-f0-9]{12}(?:-\d{2})?", workflow_id):
            raise ValidationError("source_artifact.workflow_id must identify an agent-chat-review workflow")
    if "explanation_id" in raw:
        explanation_id = require_string(raw, "explanation_id")
        match = re.fullmatch(r"explanation-([a-z]+)-\d{4}", explanation_id)
        if not match:
            raise ValidationError("source_artifact.explanation_id must look like explanation-<subject>-0001")
        validate_subject(match.group(1))
    if "wrong_question_id" in raw:
        parse_subject_prefixed_id(require_string(raw, "wrong_question_id"), "source_artifact.wrong_question_id")
    if "correction_paper_id" in raw:
        validate_correction_paper_id(require_string(raw, "correction_paper_id"))
    if artifact_kind == "knowledge_module":
        module_id = require_string(raw, "module_id")
        if not re.fullmatch(r"knowledge-module-[a-z]+-topic-[a-f0-9]{12}", module_id):
            raise ValidationError(
                "source_artifact.module_id must look like knowledge-module-<subject>-topic-<12 hex>"
            )
        context_ref = require_string(raw, "context_ref")
        if not re.fullmatch(r"knowledge-modules/[a-z]+/topic-[a-f0-9]{12}/context\.json", context_ref):
            raise ValidationError("source_artifact.context_ref must point to a knowledge module context")
    require_optional_string(raw, "html_ref", allow_empty=False)
    require_optional_string(raw, "returned_file_ref", allow_empty=False)


def validate_grading_ref(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("grading_ref must be an object")
    artifact_kind = require_string(raw, "artifact_kind")
    if artifact_kind == "agent_chat_review":
        workflow_id = require_string(raw, "workflow_id")
        if not re.fullmatch(r"workflow-agent-chat-review-[a-f0-9]{12}(?:-\d{2})?", workflow_id):
            raise ValidationError("grading_ref.workflow_id must identify an agent-chat-review workflow")
        require_string(raw, "task_id")
        context_ref = require_string(raw, "context_ref")
        expected = rf"workflows/{re.escape(workflow_id)}/agent-chat-grading\.json"
        if not re.fullmatch(expected, context_ref):
            raise ValidationError("grading_ref.context_ref must point to the workflow grading context")
        return
    if artifact_kind == "explanation_artifact":
        explanation_id = require_string(raw, "explanation_id")
        match = re.fullmatch(r"explanation-([a-z]+)-\d{4}", explanation_id)
        if not match:
            raise ValidationError("grading_ref.explanation_id must look like explanation-<subject>-0001")
        validate_subject(match.group(1))
        require_string(raw, "inline_practice_key")
        return
    if artifact_kind == "knowledge_module":
        module_id = require_string(raw, "module_id")
        if not re.fullmatch(r"knowledge-module-[a-z]+-topic-[a-f0-9]{12}", module_id):
            raise ValidationError(
                "grading_ref.module_id must look like knowledge-module-<subject>-topic-<12 hex>"
            )
        context_ref = require_string(raw, "context_ref")
        if not re.fullmatch(r"knowledge-modules/[a-z]+/topic-[a-f0-9]{12}/context\.json", context_ref):
            raise ValidationError("grading_ref.context_ref must point to a knowledge module context")
        require_string(raw, "inline_practice_key")
        require_string(raw, "source_exercise_ref")
        return
    raise ValidationError(
        "grading_ref.artifact_kind must be explanation_artifact or knowledge_module"
    )


def validate_answer_submission_item(raw: Any) -> None:
    item = require_object(raw)
    validate_submission_item_id(require_string(item, "submission_item_id"))
    target_kind = require_string(item, "target_kind")
    if target_kind not in ANSWER_SUBMISSION_TARGET_KINDS:
        raise ValidationError(f"target_kind must be one of {sorted(ANSWER_SUBMISSION_TARGET_KINDS)}")
    subject = require_string(item, "subject")
    validate_subject(subject)
    answer_format = require_string(item, "answer_format")
    if answer_format not in ANSWER_FORMATS:
        raise ValidationError(f"answer_format must be one of {sorted(ANSWER_FORMATS)}")
    require_string(item, "student_answer", allow_empty=True)
    require_string(item, "answered_at")
    if "extraction_confidence" in item:
        require_confidence(item, "extraction_confidence")
    if "needs_review" in item:
        require_bool(item, "needs_review")

    if target_kind == "original_wrong_question":
        validate_wrong_question_id(require_string(item, "wrong_question_id"), subject)
    elif target_kind == "stored_practice_question":
        validate_practice_question_id(require_string(item, "practice_question_id"), subject)
    else:
        reject_forbidden_inline_keys(item)
        validate_linked_wrong_questions(item.get("linked_wrong_question_ids"), subject)
        require_string(item, "question_snapshot")
        validate_grading_ref(item.get("grading_ref"))


def validate_answer_submission_bundle(raw: Any) -> None:
    record = require_object(raw)
    schema_version = require_string(record, "schema_version")
    if schema_version != ANSWER_SUBMISSION_SCHEMA_VERSION:
        raise ValidationError(f"schema_version must be {ANSWER_SUBMISSION_SCHEMA_VERSION}")
    validate_submission_id(require_string(record, "submission_id"))
    submission_source = require_string(record, "submission_source")
    if submission_source not in ANSWER_SUBMISSION_SOURCES:
        raise ValidationError(f"submission_source must be one of {sorted(ANSWER_SUBMISSION_SOURCES)}")
    client_status = require_string(record, "client_status")
    if client_status not in ANSWER_SUBMISSION_CLIENT_STATUSES:
        raise ValidationError(f"client_status must be one of {sorted(ANSWER_SUBMISSION_CLIENT_STATUSES)}")
    require_string(record, "created_at")
    require_string(record, "submitted_at", allow_empty=client_status != "submitted")
    validate_source_artifact(record.get("source_artifact"))
    items = record.get("items")
    if not isinstance(items, list) or not items:
        raise ValidationError("items must be a non-empty list")
    seen_item_ids = set()
    for item in items:
        validate_answer_submission_item(item)
        item_id = item["submission_item_id"]
        if item_id in seen_item_ids:
            raise ValidationError(f"duplicate submission_item_id: {item_id}")
        seen_item_ids.add(item_id)


def reject_placeholder_text(raw: Any, path: str = "record") -> None:
    placeholder_phrases = {"todo", "待补充", "tbd", "placeholder", "lorem ipsum"}
    if isinstance(raw, str):
        normalized = raw.strip().lower()
        if any(phrase in normalized for phrase in placeholder_phrases):
            raise ValidationError(f"{path} contains placeholder text")
    elif isinstance(raw, dict):
        for key, value in raw.items():
            reject_placeholder_text(value, f"{path}.{key}")
    elif isinstance(raw, list):
        for index, value in enumerate(raw):
            reject_placeholder_text(value, f"{path}[{index}]")


def validate_module_id(value: str, subject: str) -> None:
    if not re.fullmatch(r"knowledge-module-[a-z]+-[a-z0-9]+(?:-[a-z0-9]+)*", value):
        raise ValidationError("module_id must look like knowledge-module-<subject>-<topic>")
    if not value.startswith(f"knowledge-module-{subject}-"):
        raise ValidationError("module_id subject must match subject")


def validate_string_list(raw: Any, field: str, *, non_empty: bool = True) -> list[str]:
    if not isinstance(raw, list) or (non_empty and not raw):
        raise ValidationError(f"{field} must be a non-empty list")
    values = []
    for index, item in enumerate(raw):
        if not isinstance(item, str) or not item.strip():
            raise ValidationError(f"{field}[{index}] must be a non-empty string")
        values.append(item)
    return values


def validate_knowledge_module_wrong_ids(raw: Any, subject: str, field: str) -> list[str]:
    if not isinstance(raw, list) or not raw:
        raise ValidationError(f"{field} must be a non-empty list")
    ids = []
    for index, wrong_id in enumerate(raw):
        if not isinstance(wrong_id, str):
            raise ValidationError(f"{field}[{index}] must be a string")
        try:
            validate_wrong_question_id(wrong_id, subject)
        except ValidationError as exc:
            raise ValidationError(f"{field}[{index}]: {exc}") from exc
        ids.append(wrong_id)
    return ids


def validate_knowledge_atoms(raw: Any, subject: str, linked_wrong_ids: set[str]) -> None:
    if not isinstance(raw, list) or len(raw) < 3:
        raise ValidationError("knowledge_atoms must contain at least 3 system-level atoms")
    first_principles = []
    for index, atom in enumerate(raw):
        if not isinstance(atom, dict):
            raise ValidationError(f"knowledge_atoms[{index}] must be an object")
        require_string(atom, "atom_id")
        require_string(atom, "title")
        first_principles.append(require_string(atom, "first_principle"))
        validate_string_list(atom.get("prerequisites"), f"knowledge_atoms[{index}].prerequisites")
        validate_string_list(atom.get("common_misconceptions"), f"knowledge_atoms[{index}].common_misconceptions")
        evidence = validate_knowledge_module_wrong_ids(
            atom.get("evidence_wrong_question_ids"),
            subject,
            f"knowledge_atoms[{index}].evidence_wrong_question_ids",
        )
        if not set(evidence).issubset(linked_wrong_ids):
            raise ValidationError(f"knowledge_atoms[{index}].evidence_wrong_question_ids must be linked records")
    normalized = {re.sub(r"\s+", "", item) for item in first_principles}
    if len(normalized) != len(first_principles):
        raise ValidationError("knowledge_atoms first_principle values must be distinct")


def validate_source_excerpts(raw: Any) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("knowledge_context_pack.source_excerpts must be a non-empty list")
    for index, excerpt in enumerate(raw):
        if not isinstance(excerpt, dict):
            raise ValidationError(f"knowledge_context_pack.source_excerpts[{index}] must be an object")
        require_string(excerpt, "id")
        require_string(excerpt, "text")
        require_string(excerpt, "source")


def validate_common_errors(raw: Any) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("knowledge_context_pack.common_errors must be a non-empty list")
    for index, error in enumerate(raw):
        if not isinstance(error, dict):
            raise ValidationError(f"knowledge_context_pack.common_errors[{index}] must be an object")
        require_string(error, "id")
        require_string(error, "text")
        require_string(error, "source")


def validate_canonical_examples(raw: Any) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("knowledge_context_pack.canonical_examples must be a non-empty list")
    non_wrong_source_count = 0
    for index, example in enumerate(raw):
        if not isinstance(example, dict):
            raise ValidationError(f"knowledge_context_pack.canonical_examples[{index}] must be an object")
        require_string(example, "id")
        require_string(example, "stem")
        require_string(example, "answer")
        source = require_string(example, "source")
        require_string(example, "teaching_purpose")
        if source != "wrong_question":
            non_wrong_source_count += 1
    if non_wrong_source_count < 1:
        raise ValidationError("knowledge_context_pack.canonical_examples must include a non-wrong-question example")


def validate_variant_taxonomy(raw: Any) -> None:
    if not isinstance(raw, list) or len(raw) < 3:
        raise ValidationError("knowledge_context_pack.variant_taxonomy must contain at least 3 variants")
    for index, variant in enumerate(raw):
        if not isinstance(variant, dict):
            raise ValidationError(f"knowledge_context_pack.variant_taxonomy[{index}] must be an object")
        require_string(variant, "variant_id")
        require_string(variant, "title")
        require_string(variant, "recognition_cue")
        require_string(variant, "student_risk")


def validate_knowledge_context_pack(raw: Any, subject: str, linked_wrong_ids: set[str]) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("knowledge_context_pack must be an object")
    require_string(raw, "topic")
    kcp_subject = require_string(raw, "subject")
    if kcp_subject != subject:
        raise ValidationError("knowledge_context_pack.subject must match subject")
    validate_string_list(raw.get("source_tags"), "knowledge_context_pack.source_tags")
    validate_source_excerpts(raw.get("source_excerpts"))
    validate_string_list(raw.get("prerequisites"), "knowledge_context_pack.prerequisites")
    if not isinstance(raw.get("extends"), list) or any(not isinstance(item, str) for item in raw.get("extends", [])):
        raise ValidationError("knowledge_context_pack.extends must be a list of strings")
    validate_common_errors(raw.get("common_errors"))
    validate_canonical_examples(raw.get("canonical_examples"))
    validate_variant_taxonomy(raw.get("variant_taxonomy"))
    evidence = validate_knowledge_module_wrong_ids(
        raw.get("linked_wrong_question_ids"),
        subject,
        "knowledge_context_pack.linked_wrong_question_ids",
    )
    if not set(evidence).issubset(linked_wrong_ids):
        raise ValidationError("knowledge_context_pack.linked_wrong_question_ids must be linked records")
    require_bool(raw, "fallback_used")
    if not isinstance(raw.get("gaps"), list):
        raise ValidationError("knowledge_context_pack.gaps must be a list")


def validate_phase1_contract(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("phase1_contract must be an object")
    lesson_type = require_string(raw, "lesson_type")
    if lesson_type not in {"new-concept", "review", "experiment", "special-topic", "inquiry-project"}:
        raise ValidationError("phase1_contract.lesson_type is unsupported")
    learner = raw.get("learner_context")
    if not isinstance(learner, dict):
        raise ValidationError("phase1_contract.learner_context must be an object")
    source = require_string(learner, "source")
    if source not in {"learning_profile", "inferred"}:
        raise ValidationError("phase1_contract.learner_context.source must be learning_profile or inferred")
    require_string(learner, "grade_level")
    require_string(learner, "current_term", allow_empty=True)
    require_string(learner, "explanation_style")
    require_string(learner, "difficulty_preference")
    if not isinstance(learner.get("goals"), list) or any(not isinstance(item, str) for item in learner.get("goals", [])):
        raise ValidationError("phase1_contract.learner_context.goals must be a list of strings")
    if not isinstance(learner.get("weak_subjects"), list) or any(
        not isinstance(item, str) for item in learner.get("weak_subjects", [])
    ):
        raise ValidationError("phase1_contract.learner_context.weak_subjects must be a list of strings")
    require_string(raw, "big_question")
    require_string(raw, "student_gap")
    require_string(raw, "target_mastery")
    require_string(raw, "main_interaction")
    require_string(raw, "assessment_strategy")
    bloom = validate_string_list(raw.get("bloom_coverage"), "phase1_contract.bloom_coverage")
    if len(set(bloom)) < 3:
        raise ValidationError("phase1_contract.bloom_coverage must cover at least 3 levels")
    branches = raw.get("adaptive_branches")
    if not isinstance(branches, dict):
        raise ValidationError("phase1_contract.adaptive_branches must be an object")
    for field in ["review_prereq", "scaffold", "normal", "challenge"]:
        require_string(branches, field)
    validate_string_list(raw.get("source_tag_candidates"), "phase1_contract.source_tag_candidates")
    require_string(raw, "kcp_topic")
    require_string(raw, "assumption_note", allow_empty=True)


def validate_five_lens(raw: Any) -> None:
    if not isinstance(raw, list) or len(raw) != 5:
        raise ValidationError("five_lens must contain exactly 5 learning lenses")
    seen = set()
    for index, lens in enumerate(raw):
        if not isinstance(lens, dict):
            raise ValidationError(f"five_lens[{index}] must be an object")
        lens_key = require_string(lens, "lens_key")
        if lens_key not in KNOWLEDGE_MODULE_FIVE_LENS:
            raise ValidationError(f"five_lens[{index}].lens_key is unsupported")
        seen.add(lens_key)
        require_string(lens, "label")
        require_string(lens, "student_task")
        require_string(lens, "teacher_move")
        require_string(lens, "evidence_of_learning")
    if seen != KNOWLEDGE_MODULE_FIVE_LENS:
        raise ValidationError("five_lens must cover see/decompose/explain/compare/transfer")


def validate_main_interaction(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("main_interaction must be an object")
    require_string(raw, "interaction_type")
    require_string(raw, "title")
    require_string(raw, "student_action")
    require_string(raw, "system_feedback")
    require_string(raw, "learning_goal")
    require_string(raw, "visual_tool_hint")


def validate_research_pack(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("research_pack must be an object")
    require_string(raw, "research_status")
    require_string(raw, "topic")
    require_string(raw, "subject")
    sources = raw.get("sources")
    if not isinstance(sources, list) or len(sources) < 3:
        raise ValidationError("research_pack.sources must contain at least 3 sources")
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            raise ValidationError(f"research_pack.sources[{index}] must be an object")
        require_string(source, "source_id")
        require_string(source, "title")
        require_string(source, "url")
        require_string(source, "source_type")
        require_string(source, "usable_idea")
    validate_string_list(raw.get("teaching_distillation"), "research_pack.teaching_distillation")
    validate_string_list(raw.get("misconception_signals"), "research_pack.misconception_signals")
    validate_string_list(raw.get("animation_game_affordances"), "research_pack.animation_game_affordances")


def validate_core_teaching_cards(raw: Any) -> set[str]:
    if not isinstance(raw, list) or len(raw) < 3:
        raise ValidationError("core_teaching_cards must contain at least 3 cards")
    card_ids = set()
    for index, card in enumerate(raw):
        if not isinstance(card, dict):
            raise ValidationError(f"core_teaching_cards[{index}] must be an object")
        card_id = require_string(card, "card_id")
        if card_id in card_ids:
            raise ValidationError(f"core_teaching_cards[{index}].card_id must be unique")
        card_ids.add(card_id)
        require_string(card, "mechanism_id")
        require_string(card, "title")
        require_string(card, "first_principle")
        require_string(card, "metaphor")
        require_string(card, "minimal_example")
        require_string(card, "variant_example")
        require_string(card, "misconception")
        require_string(card, "animation_idea")
        validate_string_list(card.get("correct_targets"), f"core_teaching_cards[{index}].correct_targets")
        validate_string_list(card.get("decoy_targets"), f"core_teaching_cards[{index}].decoy_targets")
    return card_ids


def validate_review_game_targets(raw: Any, field: str) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError(f"{field} must be a non-empty list")
    for index, target in enumerate(raw):
        if not isinstance(target, dict):
            raise ValidationError(f"{field}[{index}] must be an object")
        require_string(target, "label")
        require_string(target, "text")
        require_string(target, "feedback")


def validate_review_game_spec(raw: Any, card_ids: set[str]) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("review_game_spec must be an object")
    if require_string(raw, "game_type") != "minecraft_xfps_target_range":
        raise ValidationError("review_game_spec.game_type must be minecraft_xfps_target_range")
    require_string(raw, "scene_theme")
    require_string(raw, "title")
    require_string(raw, "goal")
    require_string(raw, "control_hint")
    require_string(raw, "pass_condition")
    waves = raw.get("waves")
    if not isinstance(waves, list) or len(waves) < 3:
        raise ValidationError("review_game_spec.waves must contain at least 3 waves")
    referenced_cards = set()
    for index, wave in enumerate(waves):
        if not isinstance(wave, dict):
            raise ValidationError(f"review_game_spec.waves[{index}] must be an object")
        require_string(wave, "wave_id")
        source_card_id = require_string(wave, "source_card_id")
        if source_card_id not in card_ids:
            raise ValidationError(f"review_game_spec.waves[{index}].source_card_id must reference core_teaching_cards")
        referenced_cards.add(source_card_id)
        require_string(wave, "title")
        require_string(wave, "mission")
        validate_review_game_targets(wave.get("correct_targets"), f"review_game_spec.waves[{index}].correct_targets")
        validate_review_game_targets(wave.get("decoy_targets"), f"review_game_spec.waves[{index}].decoy_targets")
    if not card_ids.issubset(referenced_cards):
        raise ValidationError("review_game_spec.waves must cover all core_teaching_cards")


def validate_student_lesson_pack(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("student_lesson_pack must be an object")
    if require_string(raw, "pack_id") != "student-lesson-pack-v1":
        raise ValidationError("student_lesson_pack.pack_id must be student-lesson-pack-v1")
    minutes = raw.get("estimated_minutes")
    if not isinstance(minutes, int) or not 3 <= minutes <= 12:
        raise ValidationError("student_lesson_pack.estimated_minutes must be an integer between 3 and 12")
    reference = raw.get("reference")
    if not isinstance(reference, dict):
        raise ValidationError("student_lesson_pack.reference must be an object")
    for field in ["source", "canonical_name", "subject", "grade_band"]:
        require_string(reference, field)
    require_optional_string(reference, "id")
    require_optional_string(reference, "title")
    require_optional_string(reference, "curriculum_system")
    confidence = reference.get("confidence")
    if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        raise ValidationError("student_lesson_pack.reference.confidence must be a number between 0 and 1")
    validate_string_list(reference.get("aliases"), "student_lesson_pack.reference.aliases", non_empty=False)
    validate_string_list(
        reference.get("learning_objectives"),
        "student_lesson_pack.reference.learning_objectives",
        non_empty=False,
    )
    validate_string_list(reference.get("prerequisites"), "student_lesson_pack.reference.prerequisites", non_empty=False)
    validate_string_list(reference.get("misconceptions"), "student_lesson_pack.reference.misconceptions", non_empty=False)
    require_string(raw, "core_move")
    require_string(raw, "core_insight")
    require_string(raw, "student_slogan")
    analogy = raw.get("life_analogy")
    if not isinstance(analogy, dict):
        raise ValidationError("student_lesson_pack.life_analogy must be an object")
    for field in ["scene", "one_sentence", "why_it_helps"]:
        require_string(analogy, field)
    validate_string_list(analogy.get("mapping"), "student_lesson_pack.life_analogy.mapping")
    wrong_vs_right = raw.get("wrong_vs_right")
    if not isinstance(wrong_vs_right, dict):
        raise ValidationError("student_lesson_pack.wrong_vs_right must be an object")
    for field in ["wrong_label", "wrong", "right_label", "right", "missing_check"]:
        require_string(wrong_vs_right, field)
    micro_steps = validate_string_list(raw.get("micro_steps"), "student_lesson_pack.micro_steps")
    if not 4 <= len(micro_steps) <= 6:
        raise ValidationError("student_lesson_pack.micro_steps must contain 4 to 6 steps")
    method_card = raw.get("method_card")
    if not isinstance(method_card, dict):
        raise ValidationError("student_lesson_pack.method_card must be an object")
    require_string(method_card, "title")
    require_string(method_card, "mnemonic")
    validate_string_list(method_card.get("exam_checklist"), "student_lesson_pack.method_card.exam_checklist")
    quick_checks = raw.get("quick_checks")
    if not isinstance(quick_checks, list) or len(quick_checks) < 3:
        raise ValidationError("student_lesson_pack.quick_checks must contain at least 3 checks")
    for index, item in enumerate(quick_checks):
        if not isinstance(item, dict):
            raise ValidationError(f"student_lesson_pack.quick_checks[{index}] must be an object")
        require_string(item, "question")
        require_string(item, "expected_answer")
        require_string(item, "feedback")
    validate_string_list(raw.get("source_tags"), "student_lesson_pack.source_tags")


def validate_section_hints(raw: Any) -> None:
    if not isinstance(raw, dict) or len(raw) < 6:
        raise ValidationError("section_hints must be a dictionary with at least 6 hints")
    for key, value in raw.items():
        if not isinstance(key, str) or not key.strip():
            raise ValidationError("section_hints keys must be non-empty strings")
        if not isinstance(value, str) or not value.strip():
            raise ValidationError(f"section_hints.{key} must be a non-empty string")


def validate_problem_anchors(raw: Any, subject: str, linked_wrong_ids: set[str]) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("problem_anchors must be a non-empty list")
    for index, anchor in enumerate(raw):
        if not isinstance(anchor, dict):
            raise ValidationError(f"problem_anchors[{index}] must be an object")
        wrong_id = require_string(anchor, "wrong_question_id")
        validate_wrong_question_id(wrong_id, subject)
        if wrong_id not in linked_wrong_ids:
            raise ValidationError(f"problem_anchors[{index}].wrong_question_id must be linked")
        require_string(anchor, "question", allow_empty=True)
        require_string(anchor, "student_answer", allow_empty=True)
        require_string(anchor, "correct_answer", allow_empty=True)
        require_string(anchor, "mistake_analysis", allow_empty=True)


def validate_excluded_wrong_question_evidence(
    raw: Any,
    subject: str,
    linked_wrong_ids: set[str],
) -> None:
    if raw is None:
        return
    if not isinstance(raw, list):
        raise ValidationError("excluded_wrong_question_evidence must be a list")
    seen: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValidationError(
                f"excluded_wrong_question_evidence[{index}] must be an object"
            )
        wrong_id = require_string(item, "wrong_question_id")
        validate_wrong_question_id(wrong_id, subject)
        if wrong_id in linked_wrong_ids:
            raise ValidationError(
                f"excluded_wrong_question_evidence[{index}] must not be linked"
            )
        if wrong_id in seen:
            raise ValidationError(f"duplicate excluded wrong-question evidence: {wrong_id}")
        seen.add(wrong_id)
        validate_string_list(item.get("reasons"), f"excluded_wrong_question_evidence[{index}].reasons")


def validate_abt(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("abt must be an object")
    for field in ["and", "but", "therefore"]:
        require_string(raw, field)


def validate_question_items(raw: Any, field: str, minimum: int) -> None:
    if not isinstance(raw, list) or len(raw) < minimum:
        raise ValidationError(f"{field} must contain at least {minimum} items")
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValidationError(f"{field}[{index}] must be an object")
        require_string(item, "question")
        if "expected_answer" in item:
            require_string(item, "expected_answer")


def validate_module_conceptest(raw: Any) -> None:
    if not isinstance(raw, dict):
        raise ValidationError("conceptest must be an object")
    require_string(raw, "question")
    choices = raw.get("choices")
    if not isinstance(choices, list) or len(choices) < 4:
        raise ValidationError("conceptest.choices must contain at least 4 choices")
    correct_count = 0
    wrong_diagnoses = 0
    for index, choice in enumerate(choices):
        if not isinstance(choice, dict):
            raise ValidationError(f"conceptest.choices[{index}] must be an object")
        require_string(choice, "label")
        require_string(choice, "text")
        require_bool(choice, "is_correct")
        require_string(choice, "diagnosis")
        if choice["is_correct"]:
            correct_count += 1
        else:
            wrong_diagnoses += 1
    if correct_count != 1:
        raise ValidationError("conceptest must have exactly one correct choice")
    if wrong_diagnoses < 3:
        raise ValidationError("conceptest must diagnose at least 3 distractors")


def validate_scaffolded_examples(raw: Any, subject: str, linked_wrong_ids: set[str]) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("scaffolded_examples must be a non-empty list")
    for index, example in enumerate(raw):
        if not isinstance(example, dict):
            raise ValidationError(f"scaffolded_examples[{index}] must be an object")
        wrong_id = require_string(example, "anchor_wrong_question_id")
        validate_wrong_question_id(wrong_id, subject)
        if wrong_id not in linked_wrong_ids:
            raise ValidationError(f"scaffolded_examples[{index}].anchor_wrong_question_id must be linked")
        require_string(example, "teaching_goal")
        validate_string_list(example.get("visible_steps"), f"scaffolded_examples[{index}].visible_steps")
        require_string(example, "fade_out_plan")


def validate_module_transfer_tasks(raw: Any) -> None:
    if not isinstance(raw, list) or len(raw) < 3:
        raise ValidationError("transfer_tasks must contain at least 3 tasks")
    bloom_levels = set()
    for index, task in enumerate(raw):
        if not isinstance(task, dict):
            raise ValidationError(f"transfer_tasks[{index}] must be an object")
        require_string(task, "task_id")
        bloom_levels.add(require_string(task, "bloom_level"))
        require_string(task, "question")
        require_string(task, "success_criteria")
    if len(bloom_levels) < 3:
        raise ValidationError("transfer_tasks must cover at least 3 Bloom levels")


def validate_levelled_practice(raw: Any) -> None:
    if not isinstance(raw, list) or len(raw) != 3:
        raise ValidationError("levelled_practice must contain exactly 3 levels")
    levels = []
    bloom_levels = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValidationError(f"levelled_practice[{index}] must be an object")
        level = item.get("level")
        if level not in {1, 2, 3}:
            raise ValidationError(f"levelled_practice[{index}].level must be 1, 2, or 3")
        levels.append(level)
        require_string(item, "title")
        bloom_levels.add(require_string(item, "bloom_level"))
        require_string(item, "question")
        require_string(item, "success_criteria")
        require_string(item, "feedback_hint")
    if sorted(levels) != [1, 2, 3]:
        raise ValidationError("levelled_practice must include levels 1, 2, and 3")
    if len(bloom_levels) < 3:
        raise ValidationError("levelled_practice must cover at least 3 Bloom levels")


def validate_module_illustrations(raw: Any) -> None:
    if not isinstance(raw, list):
        raise ValidationError("teaching_illustrations must be a list")
    purposes = []
    for index, illustration in enumerate(raw):
        if not isinstance(illustration, dict):
            raise ValidationError(f"teaching_illustrations[{index}] must be an object")
        purpose = require_string(illustration, "purpose")
        if purpose not in KNOWLEDGE_MODULE_ILLUSTRATION_PURPOSES:
            raise ValidationError(
                f"teaching_illustrations[{index}].purpose must be one of {sorted(KNOWLEDGE_MODULE_ILLUSTRATION_PURPOSES)}"
            )
        purposes.append(purpose)
        linked_section = require_string(illustration, "linked_section")
        if linked_section not in KNOWLEDGE_MODULE_LINKED_SECTIONS:
            raise ValidationError(
                f"teaching_illustrations[{index}].linked_section must be one of {sorted(KNOWLEDGE_MODULE_LINKED_SECTIONS)}"
            )
        if require_string(illustration, "style") != "xiaohei":
            raise ValidationError(f"teaching_illustrations[{index}].style must be xiaohei")
        require_string(illustration, "structure_type")
        require_string(illustration, "core_idea")
        require_string(illustration, "prompt")
        require_nullable_string(illustration, "image_ref")
        require_string(illustration, "alt_text")
        require_bool(illustration, "needs_review")
    missing = sorted(KNOWLEDGE_MODULE_ILLUSTRATION_PURPOSES - set(purposes))
    if missing:
        raise ValidationError(f"teaching_illustrations missing default purposes: {missing}")


def validate_module_misconception_clusters(raw: Any, subject: str, linked_wrong_ids: set[str]) -> None:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("misconception_clusters must be a non-empty list")
    for index, cluster in enumerate(raw):
        if not isinstance(cluster, dict):
            raise ValidationError(f"misconception_clusters[{index}] must be an object")
        require_string(cluster, "cluster_id")
        require_string(cluster, "title")
        require_string(cluster, "root_cause")
        require_string(cluster, "repair_check")
        evidence = validate_knowledge_module_wrong_ids(
            cluster.get("evidence_wrong_question_ids"),
            subject,
            f"misconception_clusters[{index}].evidence_wrong_question_ids",
        )
        if not set(evidence).issubset(linked_wrong_ids):
            raise ValidationError(f"misconception_clusters[{index}].evidence_wrong_question_ids must be linked records")


def validate_knowledge_module_context(raw: Any) -> None:
    record = require_object(raw)
    schema_version = require_string(record, "schema_version")
    if schema_version != KNOWLEDGE_MODULE_SCHEMA_VERSION:
        raise ValidationError(f"schema_version must be {KNOWLEDGE_MODULE_SCHEMA_VERSION}")
    subject = require_string(record, "subject")
    validate_subject(subject)
    validate_module_id(require_string(record, "module_id"), subject)
    require_string(record, "system_topic")
    require_string(record, "normalized_topic")
    require_string(record, "generated_at")
    validate_string_list(record.get("source_tag_candidates"), "source_tag_candidates")
    linked_wrong_ids = set(validate_knowledge_module_wrong_ids(record.get("linked_wrong_question_ids"), subject, "linked_wrong_question_ids"))
    anchor_ids = set(validate_knowledge_module_wrong_ids(record.get("anchor_wrong_question_ids"), subject, "anchor_wrong_question_ids"))
    if not anchor_ids.issubset(linked_wrong_ids):
        raise ValidationError("anchor_wrong_question_ids must be a subset of linked_wrong_question_ids")
    validate_excluded_wrong_question_evidence(
        record.get("excluded_wrong_question_evidence"),
        subject,
        linked_wrong_ids,
    )
    require_nullable_string(record, "learner_profile_ref")
    validate_knowledge_context_pack(record.get("knowledge_context_pack"), subject, linked_wrong_ids)
    validate_phase1_contract(record.get("phase1_contract"))
    validate_student_lesson_pack(record.get("student_lesson_pack"))
    validate_research_pack(record.get("research_pack"))
    core_card_ids = validate_core_teaching_cards(record.get("core_teaching_cards"))
    validate_review_game_spec(record.get("review_game_spec"), core_card_ids)
    validate_five_lens(record.get("five_lens"))
    validate_main_interaction(record.get("main_interaction"))
    validate_section_hints(record.get("section_hints"))
    validate_problem_anchors(record.get("problem_anchors"), subject, linked_wrong_ids)
    validate_knowledge_atoms(record.get("knowledge_atoms"), subject, linked_wrong_ids)
    validate_module_misconception_clusters(record.get("misconception_clusters"), subject, linked_wrong_ids)
    validate_abt(record.get("abt"))
    validate_question_items(record.get("pretest"), "pretest", 2)
    validate_module_conceptest(record.get("conceptest"))
    validate_scaffolded_examples(record.get("scaffolded_examples"), subject, linked_wrong_ids)
    validate_module_transfer_tasks(record.get("transfer_tasks"))
    validate_levelled_practice(record.get("levelled_practice"))
    validate_question_items(record.get("posttest"), "posttest", 2)
    validate_module_illustrations(record.get("teaching_illustrations"))
    validate_dynamic_visual_plan(record.get("dynamic_visual_plan"))
    if require_string(record, "html_style") != "peter-zhou-pixel-world":
        raise ValidationError("html_style must be peter-zhou-pixel-world")
    if not isinstance(record.get("gaps"), list):
        raise ValidationError("gaps must be a list")
    reject_placeholder_text(record)


VALIDATORS = {
    "answer-attempt": validate_answer_attempt,
    "answer-submission-bundle": validate_answer_submission_bundle,
    "correction-paper": validate_correction_paper,
    "explanation-artifact": validate_explanation_artifact,
    "knowledge-module-context": validate_knowledge_module_context,
    "learning-profile": validate_learning_profile,
    "practice-question": validate_practice_question,
    "raw-mistake": validate_raw_mistake,
    "recognition-result": validate_recognition_result,
    "source-document": validate_source_document,
}


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid JSON: {exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Peter Zhou JSON record.")
    parser.add_argument("--kind", required=True, choices=sorted(VALIDATORS))
    parser.add_argument("--previous-status", choices=sorted(SOURCE_STATUSES))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()

    try:
        record = load_json(args.path)
        VALIDATORS[args.kind](record)
        if args.previous_status:
            if args.kind != "source-document":
                raise ValidationError("--previous-status only applies to source-document")
            validate_source_status_transition(args.previous_status, record["status"])
    except ValidationError as exc:
        print(f"{args.kind}: {exc}", file=sys.stderr)
        return 1

    print(json.dumps({"kind": args.kind, "valid": True}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
