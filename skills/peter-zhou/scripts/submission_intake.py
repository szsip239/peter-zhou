#!/usr/bin/env python3
"""Import and stage Peter Zhou answer submissions."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from json_store import atomic_write_json, atomic_write_text
from json_store import load_store
from mastery import (
    record_original_attempt,
    record_practice_attempt,
    update_linked_mistake_practice_counters,
)
from validate_record import (
    ValidationError,
    load_json,
    validate_practice_question,
    validate_raw_mistake,
    validate_answer_submission_bundle,
)


SUBMISSION_DIRS = ("inbox", "processed", "failed")
GRADING_RESULT_SCHEMA_VERSION = "answer_grading_result.v1"
UNANSWERED_ITEM_STATUSES = {"answerable", "defective", "unclear"}


def answer_submission_root(data_dir: Path) -> Path:
    return data_dir / "answer-submissions"


def ensure_submission_dirs(data_dir: Path) -> None:
    root = answer_submission_root(data_dir)
    for dirname in SUBMISSION_DIRS:
        (root / dirname).mkdir(parents=True, exist_ok=True)


def submission_ref(status: str, submission_id: str) -> str:
    return f"answer-submissions/{status}/{submission_id}.json"


def import_submission(data_dir: Path, file_path: Path) -> dict[str, Any]:
    bundle = load_json(file_path)
    validate_answer_submission_bundle(bundle)
    if bundle["client_status"] != "submitted":
        raise ValidationError("only client_status=submitted bundles can be imported into inbox")

    ensure_submission_dirs(data_dir)
    submission_id = bundle["submission_id"]
    destination = data_dir / submission_ref("inbox", submission_id)
    if destination.exists():
        raise ValidationError(f"submission already exists in inbox: {submission_id}")

    atomic_write_json(destination, bundle)
    return {
        "submission_id": submission_id,
        "status": "inbox",
        "submission_ref": submission_ref("inbox", submission_id),
    }


def load_submission(data_dir: Path, submission_id: str, status: str = "inbox") -> dict[str, Any]:
    path = data_dir / submission_ref(status, submission_id)
    if not path.exists():
        raise ValidationError(f"submission not found in {status}: {submission_id}")
    bundle = load_json(path)
    validate_answer_submission_bundle(bundle)
    return bundle


def mistake_store_paths(data_dir: Path) -> list[Path]:
    mistake_dir = data_dir / "mistake-bank"
    if not mistake_dir.exists():
        return []
    return sorted(mistake_dir.glob("*.json"))


def load_wrong_question(data_dir: Path, wrong_question_id: str) -> dict[str, Any]:
    for store_path in mistake_store_paths(data_dir):
        for record in load_store(store_path):
            if record.get("wrong_question_id") == wrong_question_id:
                validate_raw_mistake(record)
                return record
    raise ValidationError(f"wrong question not found: {wrong_question_id}")


def load_practice_question(data_dir: Path, practice_question_id: str) -> dict[str, Any]:
    practice_dir = data_dir / "practice-questions"
    for store_path in sorted(practice_dir.glob("*.json")) if practice_dir.exists() else []:
        for record in load_store(store_path):
            if record.get("practice_question_id") == practice_question_id:
                validate_practice_question(record)
                return record
    raise ValidationError(f"practice question not found: {practice_question_id}")


def load_explanation_context(data_dir: Path, grading_ref: dict[str, Any]) -> dict[str, Any] | None:
    explanation_id = grading_ref.get("explanation_id")
    if not isinstance(explanation_id, str):
        return None
    parts = explanation_id.split("-")
    if len(parts) < 3:
        return None
    subject = parts[1]
    store_path = data_dir / "explanations" / f"{subject}.json"
    for record in load_store(store_path):
        if record.get("explanation_id") == explanation_id:
            return {
                "explanation_id": record.get("explanation_id"),
                "wrong_question_id": record.get("wrong_question_id"),
                "summary": record.get("summary"),
                "transfer_practice_questions": record.get("transfer_practice_questions", []),
                "interactive_checks": record.get("interactive_checks", []),
            }
    return None


def load_knowledge_practice_context(
    data_dir: Path, grading_ref: dict[str, Any]
) -> dict[str, Any]:
    context_path = (data_dir / grading_ref["context_ref"]).resolve()
    data_root = data_dir.resolve()
    if not context_path.is_relative_to(data_root):
        raise ValidationError("knowledge module context_ref must stay inside data_dir")
    context = load_json(context_path)
    if context.get("module_id") != grading_ref["module_id"]:
        raise ValidationError("knowledge module grading_ref does not match context module_id")
    selection = context.get("knowledge_practice_selection")
    grading_key = selection.get("grading_key") if isinstance(selection, dict) else None
    if not isinstance(grading_key, list):
        raise ValidationError("knowledge module context has no practice grading key")
    match = next(
        (
            item
            for item in grading_key
            if isinstance(item, dict)
            and item.get("task_id") == grading_ref["inline_practice_key"]
        ),
        None,
    )
    if match is None:
        raise ValidationError("knowledge module inline practice key is not in the grading key")
    if match.get("source_exercise_ref") != grading_ref["source_exercise_ref"]:
        raise ValidationError("knowledge module source exercise ref does not match grading key")
    return {
        "module_id": context["module_id"],
        "task_id": match["task_id"],
        "source_exercise_ref": match["source_exercise_ref"],
        "expected_answer": match.get("expected_answer", ""),
        "solution_notes": match.get("solution_notes", ""),
    }


def context_for_item(data_dir: Path, item: dict[str, Any]) -> dict[str, Any]:
    target_kind = item["target_kind"]
    if target_kind == "original_wrong_question":
        record = load_wrong_question(data_dir, item["wrong_question_id"])
        return {
            "target_kind": target_kind,
            "wrong_question_id": record["wrong_question_id"],
            "subject": record["subject"],
            "context_text": record.get("context_text", ""),
            "original_question": record.get("original_question", ""),
            "correct_answer": record.get("correct_answer", ""),
            "solution_outline": record.get("solution_outline", ""),
        }
    if target_kind == "stored_practice_question":
        record = load_practice_question(data_dir, item["practice_question_id"])
        return {
            "target_kind": target_kind,
            "practice_question_id": record["practice_question_id"],
            "subject": record["subject"],
            "question": record.get("question", ""),
            "expected_answer": record.get("expected_answer", ""),
            "solution_notes": record.get("solution_notes", ""),
        }

    linked_wrong_questions = [
        load_wrong_question(data_dir, wrong_question_id)
        for wrong_question_id in item["linked_wrong_question_ids"]
    ]
    inline_context = {
        "target_kind": target_kind,
        "question_snapshot": item["question_snapshot"],
        "grading_ref": item["grading_ref"],
        "linked_wrong_question_ids": [
            record["wrong_question_id"] for record in linked_wrong_questions
        ],
    }
    if target_kind == "inline_knowledge_practice":
        inline_context["knowledge_practice_context"] = load_knowledge_practice_context(
            data_dir, item["grading_ref"]
        )
    elif target_kind == "inline_agent_chat_practice":
        inline_context["agent_chat_context"] = load_agent_chat_practice_context(
            data_dir, item["grading_ref"]
        )
    else:
        inline_context["explanation_context"] = load_explanation_context(
            data_dir, item["grading_ref"]
        )
    return inline_context


def grading_target_key(item: dict[str, Any]) -> str:
    target_kind = item["target_kind"]
    if target_kind == "original_wrong_question":
        return f"{target_kind}:{item['wrong_question_id']}"
    if target_kind == "stored_practice_question":
        return f"{target_kind}:{item['practice_question_id']}"
    grading_ref = item["grading_ref"]
    identity = (
        grading_ref.get("task_id")
        or grading_ref.get("inline_practice_key")
        or grading_ref.get("source_exercise_ref")
        or item["submission_item_id"]
    )
    owner = (
        grading_ref.get("workflow_id")
        or grading_ref.get("module_id")
        or grading_ref.get("explanation_id")
        or grading_ref.get("artifact_kind")
    )
    return f"{target_kind}:{owner}:{identity}"


def grading_submission_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "submission_item_id": item["submission_item_id"],
        "target_kind": item["target_kind"],
        "subject": item["subject"],
        "answer_format": item["answer_format"],
        "student_answer": item["student_answer"],
        "grading_target_key": grading_target_key(item),
    }


def load_agent_chat_practice_context(
    data_dir: Path, grading_ref: dict[str, Any]
) -> dict[str, Any]:
    path = (data_dir / grading_ref["context_ref"]).resolve()
    root = data_dir.resolve()
    if not path.is_relative_to(root):
        raise ValidationError("agent chat context_ref must stay inside data_dir")
    context = load_json(path)
    if context.get("schema_version") != "agent_chat_grading_context.v1":
        raise ValidationError("agent chat grading context has an invalid schema")
    if context.get("workflow_id") != grading_ref["workflow_id"]:
        raise ValidationError("agent chat grading context workflow_id does not match")
    tasks = context.get("tasks")
    if not isinstance(tasks, list):
        raise ValidationError("agent chat grading context tasks must be a list")
    match = next(
        (
            item
            for item in tasks
            if isinstance(item, dict) and item.get("task_id") == grading_ref["task_id"]
        ),
        None,
    )
    if match is None:
        raise ValidationError("agent chat task_id is not in the grading context")
    return match


def build_grading_prompt(data_dir: Path, submission_id: str, output: Path) -> dict[str, Any]:
    bundle = load_submission(data_dir, submission_id, "inbox")
    submitted_items = [grading_submission_item(item) for item in bundle["items"]]
    grading_targets: dict[str, dict[str, Any]] = {}
    for item in bundle["items"]:
        target_key = grading_target_key(item)
        grading_targets.setdefault(target_key, context_for_item(data_dir, item))
    prompt = f"""# Peter Zhou Answer Submission Grading Prompt

Grade this submitted answer bundle. Use the provided canonical records and inline grading references. Do not update durable JSON directly.

submission_id: {submission_id}

Submitted items:

```json
{json.dumps(submitted_items, ensure_ascii=False, indent=2)}
```

Canonical grading targets:

```json
{json.dumps(grading_targets, ensure_ascii=False, indent=2)}
```

Return only structured JSON with this shape:

```json
{{
  "schema_version": "answer_grading_result.v1",
  "submission_id": "{submission_id}",
  "graded_at": "ISO-8601 timestamp",
  "items": [
    {{
      "submission_item_id": "item-0001",
      "is_correct": true,
      "grading_notes": "brief Chinese feedback",
      "confidence": 0.9,
      "needs_review": false
    }}
  ]
}}
```

Rules:

- Grade each submitted item exactly once.
- For `original_wrong_question`, compare the answer against the linked `RawMistakeRecord.correct_answer` and solution outline.
- For `stored_practice_question`, compare against the linked `PracticeQuestionRecord.expected_answer` and solution notes.
- For `inline_explanation_practice`, resolve the grading basis from `grading_ref` and the archived explanation context. If the exact inline exercise cannot be confidently matched, set `needs_review=true`.
- For `inline_knowledge_practice`, compare against the exact task in the archived knowledge-module grading key and preserve its `source_exercise_ref`. If refs do not match, set `needs_review=true`.
- For `inline_agent_chat_practice`, compare against the exact hidden task in the workflow grading context. Never expose this hidden context before the student's answer is submitted.
- Use Chinese for `grading_notes`.
- Do not invent missing answer keys; mark uncertain cases for review.
"""
    atomic_write_text(output, prompt)
    return {"submission_id": submission_id, "prompt_path": str(output)}


def require_grading_string(record: dict[str, Any], field: str) -> str:
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} must be a non-empty string")
    return value


def require_grading_bool(record: dict[str, Any], field: str) -> bool:
    value = record.get(field)
    if not isinstance(value, bool):
        raise ValidationError(f"{field} must be a boolean")
    return value


def require_grading_confidence(record: dict[str, Any], field: str) -> float:
    value = record.get(field)
    if not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise ValidationError(f"{field} must be a number between 0 and 1")
    return float(value)


def validate_grading_result(raw: Any, bundle: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValidationError("grading result must be an object")
    schema_version = require_grading_string(raw, "schema_version")
    if schema_version != GRADING_RESULT_SCHEMA_VERSION:
        raise ValidationError(f"schema_version must be {GRADING_RESULT_SCHEMA_VERSION}")
    submission_id = require_grading_string(raw, "submission_id")
    if submission_id != bundle["submission_id"]:
        raise ValidationError("grading result submission_id must match the submitted bundle")
    require_grading_string(raw, "graded_at")
    items = raw.get("items")
    if not isinstance(items, list) or not items:
        raise ValidationError("grading result items must be a non-empty list")

    expected_item_ids = {item["submission_item_id"] for item in bundle["items"]}
    seen_item_ids = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValidationError(f"grading result items[{index}] must be an object")
        item_id = require_grading_string(item, "submission_item_id")
        if item_id in seen_item_ids:
            raise ValidationError(f"duplicate grading result item: {item_id}")
        seen_item_ids.add(item_id)
        if item_id not in expected_item_ids:
            raise ValidationError(f"grading result item does not exist in submission: {item_id}")
        require_grading_bool(item, "is_correct")
        require_grading_string(item, "grading_notes")
        require_grading_confidence(item, "confidence")
        needs_review = require_grading_bool(item, "needs_review")
        if needs_review:
            raise ValidationError(f"grading result item requires review before apply: {item_id}")

    missing = sorted(expected_item_ids - seen_item_ids)
    if missing:
        raise ValidationError(f"grading result missing submitted items: {missing}")
    return raw


def apply_inline_practice_grading(
    data_dir: Path,
    item: dict[str, Any],
    grade: dict[str, Any],
    evidence_ref: str,
) -> list[dict[str, Any]]:
    return update_linked_mistake_practice_counters(
        data_dir,
        item["linked_wrong_question_ids"],
        grade["is_correct"],
        item["answered_at"],
        evidence_ref=evidence_ref,
    )


def apply_item_grading(
    data_dir: Path,
    submission_id: str,
    item: dict[str, Any],
    grade: dict[str, Any],
) -> dict[str, Any]:
    target_kind = item["target_kind"]
    evidence_ref = f"answer-submission:{submission_id}#{item['submission_item_id']}"
    if target_kind == "original_wrong_question":
        result = record_original_attempt(
            data_dir,
            item["wrong_question_id"],
            item["student_answer"],
            grade["is_correct"],
            item["answered_at"],
            evidence_ref=evidence_ref,
        )
        return {"submission_item_id": item["submission_item_id"], **result}
    if target_kind == "stored_practice_question":
        result = record_practice_attempt(
            data_dir,
            item["practice_question_id"],
            item["student_answer"],
            grade["is_correct"],
            item["answered_at"],
            evidence_ref=evidence_ref,
        )
        return {"submission_item_id": item["submission_item_id"], **result}

    mastery_changes = apply_inline_practice_grading(data_dir, item, grade, evidence_ref)
    return {
        "submission_item_id": item["submission_item_id"],
        "linked_wrong_question_ids": item["linked_wrong_question_ids"],
        "mastery_changes": mastery_changes,
    }


def build_grading_summary(
    bundle: dict[str, Any],
    grading_result: dict[str, Any],
    applied_items: list[dict[str, Any]],
) -> dict[str, Any]:
    grades = {item["submission_item_id"]: item for item in grading_result["items"]}
    applied = {item["submission_item_id"]: item for item in applied_items}
    items = []
    for submission_item in bundle["items"]:
        item_id = submission_item["submission_item_id"]
        grade = grades[item_id]
        item_result = applied[item_id]
        items.append(
            {
                "submission_item_id": item_id,
                "target_kind": submission_item["target_kind"],
                "is_correct": grade["is_correct"],
                "grading_notes": grade["grading_notes"],
                "mastery_changes": item_result.get("mastery_changes", []),
            }
        )
    return {
        "correct_count": sum(1 for item in items if item["is_correct"]),
        "incorrect_count": sum(1 for item in items if not item["is_correct"]),
        "repeat_correction_wrong_question_ids": sorted(
            {
                change["wrong_question_id"]
                for item in items
                for change in item["mastery_changes"]
                if change["needs_repeat_correction"]
            }
        ),
        "items": items,
    }


def apply_grading(data_dir: Path, submission_id: str, grading_result_path: Path) -> dict[str, Any]:
    ensure_submission_dirs(data_dir)
    inbox_path = data_dir / submission_ref("inbox", submission_id)
    processed_path = data_dir / submission_ref("processed", submission_id)
    if processed_path.exists():
        processed = load_json(processed_path)
        grading_summary = processed.get("grading_summary") or build_grading_summary(
            processed["submission"],
            processed["grading_result"],
            processed.get("applied_items", []),
        )
        return {
            "submission_id": submission_id,
            "status": "processed",
            "processed_ref": submission_ref("processed", submission_id),
            "applied_item_count": len(processed.get("applied_items", [])),
            "grading_summary": grading_summary,
            "reused": True,
        }

    bundle = load_submission(data_dir, submission_id, "inbox")
    grading_result = validate_grading_result(load_json(grading_result_path), bundle)
    grades_by_item_id = {
        item["submission_item_id"]: item
        for item in grading_result["items"]
    }
    for item in bundle["items"]:
        context_for_item(data_dir, item)

    applied_items = []
    for item in bundle["items"]:
        applied_items.append(
            apply_item_grading(
                data_dir,
                submission_id,
                item,
                grades_by_item_id[item["submission_item_id"]],
            )
        )

    grading_summary = build_grading_summary(bundle, grading_result, applied_items)
    processed = {
        "schema_version": "answer_submission_processed.v1",
        "processed_at": grading_result["graded_at"],
        "submission": bundle,
        "grading_result": grading_result,
        "applied_items": applied_items,
        "grading_summary": grading_summary,
    }
    atomic_write_json(processed_path, processed)
    inbox_path.unlink(missing_ok=True)
    return {
        "submission_id": submission_id,
        "status": "processed",
        "processed_ref": submission_ref("processed", submission_id),
        "applied_item_count": len(applied_items),
        "grading_summary": grading_summary,
        "reused": False,
    }


def mark_failed(
    data_dir: Path,
    submission_id: str,
    error_code: str,
    message: str,
    retryable: bool,
) -> dict[str, Any]:
    ensure_submission_dirs(data_dir)
    inbox_path = data_dir / submission_ref("inbox", submission_id)
    if not inbox_path.is_file():
        raise ValidationError(f"submission not found in inbox: {submission_id}")
    bundle = load_submission(data_dir, submission_id, "inbox")
    failed_path = data_dir / submission_ref("failed", submission_id)
    failed = {
        "schema_version": "answer_submission_failed.v1",
        "submission": bundle,
        "error": {
            "code": error_code,
            "message": message,
            "retryable": retryable,
        },
    }
    atomic_write_json(failed_path, failed)
    inbox_path.unlink()
    return {
        "submission_id": submission_id,
        "status": "failed",
        "failed_ref": submission_ref("failed", submission_id),
        "retryable": retryable,
    }


def normalize_returned_scan(
    data_dir: Path,
    candidate_path: Path,
    returned_file: Path,
    output: Path,
    now: str,
) -> dict[str, Any]:
    if not returned_file.is_file():
        raise ValidationError(f"returned file not found: {returned_file}")
    candidate = load_json(candidate_path)
    if candidate.get("schema_version") != "returned_scan_answers.v1":
        raise ValidationError("returned scan candidate schema must be returned_scan_answers.v1")
    correction_paper_id = candidate.get("correction_paper_id")
    if not isinstance(correction_paper_id, str) or not correction_paper_id:
        raise ValidationError("returned scan candidate requires correction_paper_id")
    items = candidate.get("items")
    if not isinstance(items, list) or not items:
        raise ValidationError("returned scan candidate requires items")
    submission_id = f"submission-scan-{now.replace('-', '').replace(':', '').replace('T', '').replace('+', '')[:14]}"
    normalized_items = []
    for item in items:
        if not isinstance(item, dict):
            raise ValidationError("returned scan items must be objects")
        student_answer = item.get("student_answer")
        if not isinstance(student_answer, str) or not student_answer.strip():
            raise ValidationError(
                "returned scan blank answers must be omitted and reviewed as unanswered items"
            )
        normalized = dict(item)
        normalized.setdefault("answer_format", "text")
        normalized_items.append(normalized)
    unanswered_item_reviews = normalize_unanswered_item_reviews(
        candidate.get("unanswered_item_reviews", [])
    )
    returned_ref = str(returned_file.resolve())
    bundle = {
        "schema_version": "answer_submission_bundle.v1",
        "submission_id": submission_id,
        "submission_source": "correction_paper_scan",
        "client_status": "submitted",
        "created_at": now,
        "submitted_at": now,
        "source_artifact": {
            "artifact_kind": "correction_paper",
            "correction_paper_id": correction_paper_id,
            "returned_file_ref": returned_ref,
        },
        "items": normalized_items,
    }
    validate_answer_submission_bundle(bundle)
    atomic_write_json(output, bundle)
    return {
        "submission_id": submission_id,
        "output_path": str(output),
        "needs_review": any(bool(item.get("needs_review")) for item in normalized_items),
        "unanswered_item_reviews": unanswered_item_reviews,
    }


def normalize_unanswered_item_reviews(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ValidationError("unanswered_item_reviews must be a list")
    normalized: list[dict[str, Any]] = []
    for index, review in enumerate(raw):
        if not isinstance(review, dict):
            raise ValidationError(f"unanswered_item_reviews[{index}] must be an object")
        question_number = review.get("question_number")
        subject = review.get("subject")
        wrong_question_id = review.get("wrong_question_id")
        question_status = review.get("question_status")
        issue_types = review.get("issue_types")
        review_notes = review.get("review_notes")
        confidence = review.get("confidence")
        if not isinstance(question_number, str) or not question_number.strip():
            raise ValidationError(
                f"unanswered_item_reviews[{index}].question_number must be a non-empty string"
            )
        if not isinstance(subject, str) or not subject.strip():
            raise ValidationError(
                f"unanswered_item_reviews[{index}].subject must be a non-empty string"
            )
        if not isinstance(wrong_question_id, str) or not wrong_question_id.strip():
            raise ValidationError(
                f"unanswered_item_reviews[{index}].wrong_question_id must be a non-empty string"
            )
        if question_status not in UNANSWERED_ITEM_STATUSES:
            raise ValidationError(
                f"unanswered_item_reviews[{index}].question_status must be one of "
                f"{sorted(UNANSWERED_ITEM_STATUSES)}"
            )
        if not isinstance(issue_types, list) or any(
            not isinstance(issue_type, str) or not issue_type.strip()
            for issue_type in issue_types
        ):
            raise ValidationError(
                f"unanswered_item_reviews[{index}].issue_types must be a list of strings"
            )
        if question_status == "defective" and not issue_types:
            raise ValidationError(
                f"unanswered_item_reviews[{index}] defective items require issue_types"
            )
        if not isinstance(review_notes, str) or not review_notes.strip():
            raise ValidationError(
                f"unanswered_item_reviews[{index}].review_notes must be a non-empty string"
            )
        if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise ValidationError(
                f"unanswered_item_reviews[{index}].confidence must be between 0 and 1"
            )
        normalized.append(
            {
                "question_number": question_number.strip(),
                "subject": subject.strip(),
                "wrong_question_id": wrong_question_id.strip(),
                "question_status": question_status,
                "issue_types": [item.strip() for item in issue_types],
                "review_notes": review_notes.strip(),
                "confidence": float(confidence),
            }
        )
    return normalized


def route_source(classification_path: Path) -> dict[str, Any]:
    classification = load_json(classification_path)
    if classification.get("schema_version") != "source_route_result.v1":
        raise ValidationError("source classification schema must be source_route_result.v1")
    document_kind = classification.get("document_kind")
    if document_kind == "peter_zhou_correction_paper":
        correction_paper_id = classification.get("correction_paper_id")
        if not isinstance(correction_paper_id, str) or not correction_paper_id:
            raise ValidationError("correction-paper route requires correction_paper_id")
        return {
            "route": "answer_grading",
            "submission_source": "correction_paper_scan",
            "correction_paper_id": correction_paper_id,
            "confidence": classification.get("confidence"),
            "needs_review": bool(classification.get("needs_review", False)),
        }
    if document_kind == "school_paper":
        return {"route": "paper_recognition", "submission_source": None}
    raise ValidationError("document_kind must be school_paper or peter_zhou_correction_paper")


def main() -> int:
    parser = argparse.ArgumentParser(description="Import Peter Zhou answer submissions.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    import_parser = subparsers.add_parser("import", help="validate and stage a submitted answer bundle")
    import_parser.add_argument("--data-dir", required=True, type=Path)
    import_parser.add_argument("--file", required=True, type=Path)
    import_parser.add_argument("--json", action="store_true")

    prompt_parser = subparsers.add_parser("build-grading-prompt", help="build an agent grading prompt")
    prompt_parser.add_argument("--data-dir", required=True, type=Path)
    prompt_parser.add_argument("--submission-id", required=True)
    prompt_parser.add_argument("--output", required=True, type=Path)
    prompt_parser.add_argument("--json", action="store_true")

    apply_parser = subparsers.add_parser("apply-grading", help="apply an agent grading result")
    apply_parser.add_argument("--data-dir", required=True, type=Path)
    apply_parser.add_argument("--submission-id", required=True)
    apply_parser.add_argument("--grading-result", required=True, type=Path)
    apply_parser.add_argument("--json", action="store_true")

    failed = subparsers.add_parser(
        "mark-failed", help="preserve an inbox bundle with structured retry metadata"
    )
    failed.add_argument("--data-dir", required=True, type=Path)
    failed.add_argument("--submission-id", required=True)
    failed.add_argument("--error-code", required=True)
    failed.add_argument("--message", required=True)
    failed.add_argument("--retryable", choices=("true", "false"), required=True)
    failed.add_argument("--json", action="store_true")

    normalize_scan = subparsers.add_parser(
        "normalize-scan", help="normalize Agent-read returned answers into a submission bundle"
    )
    normalize_scan.add_argument("--data-dir", required=True, type=Path)
    normalize_scan.add_argument("--candidate", required=True, type=Path)
    normalize_scan.add_argument("--returned-file", required=True, type=Path)
    normalize_scan.add_argument("--output", required=True, type=Path)
    normalize_scan.add_argument("--now", required=True)
    normalize_scan.add_argument("--json", action="store_true")

    route = subparsers.add_parser(
        "route-source", help="route an Agent-classified source document"
    )
    route.add_argument("--classification", required=True, type=Path)
    route.add_argument("--json", action="store_true")

    args = parser.parse_args()

    try:
        if args.command == "import":
            summary = import_submission(args.data_dir, args.file)
        elif args.command == "build-grading-prompt":
            summary = build_grading_prompt(args.data_dir, args.submission_id, args.output)
        elif args.command == "apply-grading":
            summary = apply_grading(args.data_dir, args.submission_id, args.grading_result)
        elif args.command == "mark-failed":
            summary = mark_failed(
                args.data_dir,
                args.submission_id,
                args.error_code,
                args.message,
                args.retryable == "true",
            )
        elif args.command == "normalize-scan":
            summary = normalize_returned_scan(
                args.data_dir,
                args.candidate,
                args.returned_file,
                args.output,
                args.now,
            )
        elif args.command == "route-source":
            summary = route_source(args.classification)
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"submission-intake: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
