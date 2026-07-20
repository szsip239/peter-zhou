#!/usr/bin/env python3
"""Exactly-once attempt persistence and mastery updates."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from json_store import atomic_write_json, load_store
from mistake_repository import mistake_store_paths
from validate_record import (
    ValidationError,
    validate_answer_attempt,
    validate_practice_question,
    validate_raw_mistake,
)


ORIGINAL_CORRECT_POINTS = 1.0
SIMILAR_CORRECT_POINTS = 1.0


def mastery_score(record: dict[str, Any]) -> float:
    correction = record["correction"]
    return (
        correction["original_correct_count"] * ORIGINAL_CORRECT_POINTS
        + correction["similar_correct_count"] * SIMILAR_CORRECT_POINTS
    )


def needs_repeat_correction(record: dict[str, Any]) -> bool:
    """Return whether the latest original redo was answered incorrectly."""
    attempts = record.get("original_attempts") or []
    return bool(attempts) and attempts[-1].get("is_correct") is False


def is_currently_mastered(record: dict[str, Any]) -> bool:
    return mastery_score(record) >= 1.0 and not needs_repeat_correction(record)


def mastery_change(
    record: dict[str, Any],
    *,
    before: float,
    points_awarded: float,
) -> dict[str, Any]:
    return {
        "wrong_question_id": record["wrong_question_id"],
        "before": round(before, 2),
        "after": round(mastery_score(record), 2),
        "points_awarded": round(points_awarded, 2),
        "currently_mastered": is_currently_mastered(record),
        "needs_repeat_correction": needs_repeat_correction(record),
    }


def next_attempt_id(attempts: list[dict[str, Any]]) -> str:
    return f"attempt-{len(attempts) + 1:04d}"


def evidence_already_applied(attempts: list[dict[str, Any]], evidence_ref: str | None) -> bool:
    return bool(evidence_ref) and any(item.get("evidence_ref") == evidence_ref for item in attempts)


def record_original_attempt(
    data_dir: Path,
    wrong_question_id: str,
    student_answer: str,
    is_correct: bool,
    answered_at: str,
    *,
    evidence_ref: str | None = None,
) -> dict[str, Any]:
    for store_path in mistake_store_paths(data_dir):
        records = load_store(store_path)
        for index, record in enumerate(records):
            if record.get("wrong_question_id") != wrong_question_id:
                continue
            validate_raw_mistake(record)
            attempts = list(record["original_attempts"])
            if evidence_already_applied(attempts, evidence_ref):
                score = mastery_score(record)
                return {
                    "wrong_question_id": wrong_question_id,
                    "mastery_score": score,
                    "mastery_changes": [
                        mastery_change(record, before=score, points_awarded=0.0)
                    ],
                    "reused": True,
                }
            before = mastery_score(record)
            attempt = {
                "attempt_id": next_attempt_id(attempts),
                "subject": record["subject"],
                "parent_kind": "wrong-question",
                "parent_id": wrong_question_id,
                "answered_at": answered_at,
                "student_answer": student_answer,
                "is_correct": is_correct,
                "evidence_ref": evidence_ref,
            }
            validate_answer_attempt(attempt)
            updated = dict(record)
            updated["original_attempts"] = attempts + [attempt]
            updated["correction"] = dict(record["correction"])
            updated["correction"]["original_attempt_count"] += 1
            if is_correct:
                updated["correction"]["original_correct_count"] += 1
            updated["correction"]["last_attempt_at"] = answered_at
            validate_raw_mistake(updated)
            records[index] = updated
            atomic_write_json(store_path, records)
            return {
                "wrong_question_id": wrong_question_id,
                "mastery_score": mastery_score(updated),
                "mastery_changes": [
                    mastery_change(
                        updated,
                        before=before,
                        points_awarded=ORIGINAL_CORRECT_POINTS if is_correct else 0.0,
                    )
                ],
                "reused": False,
            }
    raise ValidationError(f"wrong question not found: {wrong_question_id}")


def similar_evidence_refs(record: dict[str, Any]) -> list[str]:
    refs = record["correction"].get("similar_practice_evidence_refs", [])
    return [value for value in refs if isinstance(value, str)]


def update_linked_mistake_practice_counters(
    data_dir: Path,
    linked_wrong_question_ids: list[str],
    is_correct: bool,
    answered_at: str,
    *,
    evidence_ref: str | None = None,
) -> list[dict[str, Any]]:
    linked = set(linked_wrong_question_ids)
    changes: list[dict[str, Any]] = []
    for store_path in mistake_store_paths(data_dir):
        records = load_store(store_path)
        changed = False
        for index, record in enumerate(records):
            if record.get("wrong_question_id") not in linked:
                continue
            validate_raw_mistake(record)
            refs = similar_evidence_refs(record)
            if evidence_ref and evidence_ref in refs:
                score = mastery_score(record)
                changes.append(mastery_change(record, before=score, points_awarded=0.0))
                continue
            before = mastery_score(record)
            updated = dict(record)
            updated["correction"] = dict(record["correction"])
            updated["correction"]["similar_practice_count"] += 1
            if is_correct:
                updated["correction"]["similar_correct_count"] += 1
            updated["correction"]["last_attempt_at"] = answered_at
            if evidence_ref:
                updated["correction"]["similar_practice_evidence_refs"] = refs + [evidence_ref]
            validate_raw_mistake(updated)
            records[index] = updated
            changed = True
            changes.append(
                mastery_change(
                    updated,
                    before=before,
                    points_awarded=SIMILAR_CORRECT_POINTS if is_correct else 0.0,
                )
            )
        if changed:
            atomic_write_json(store_path, records)
    return sorted(changes, key=lambda item: item["wrong_question_id"])


def find_practice_record(
    data_dir: Path, practice_question_id: str
) -> tuple[Path, list[dict[str, Any]], int, dict[str, Any]]:
    root = data_dir / "practice-questions"
    for store_path in sorted(root.glob("*.json")) if root.exists() else []:
        records = load_store(store_path)
        for index, record in enumerate(records):
            if record.get("practice_question_id") == practice_question_id:
                validate_practice_question(record)
                return store_path, records, index, record
    raise ValidationError(f"practice question not found: {practice_question_id}")


def record_practice_attempt(
    data_dir: Path,
    practice_question_id: str,
    student_answer: str,
    is_correct: bool,
    answered_at: str,
    *,
    evidence_ref: str | None = None,
) -> dict[str, Any]:
    store_path, records, index, record = find_practice_record(data_dir, practice_question_id)
    attempts = list(record["answer_attempts"])
    reused = evidence_already_applied(attempts, evidence_ref)
    if not reused:
        attempt = {
            "attempt_id": next_attempt_id(attempts),
            "subject": record["subject"],
            "parent_kind": "practice-question",
            "parent_id": practice_question_id,
            "answered_at": answered_at,
            "student_answer": student_answer,
            "is_correct": is_correct,
            "evidence_ref": evidence_ref,
        }
        validate_answer_attempt(attempt)
        updated = dict(record)
        updated["answer_attempts"] = attempts + [attempt]
        validate_practice_question(updated)
        records[index] = updated
        atomic_write_json(store_path, records)
    mastery_changes = update_linked_mistake_practice_counters(
        data_dir,
        record["linked_wrong_question_ids"],
        is_correct,
        answered_at,
        evidence_ref=evidence_ref,
    )
    return {
        "practice_question_id": practice_question_id,
        "linked_wrong_question_ids": record["linked_wrong_question_ids"],
        "mastery_changes": mastery_changes,
        "reused": reused,
    }
