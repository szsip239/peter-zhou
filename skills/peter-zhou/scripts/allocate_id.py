#!/usr/bin/env python3
"""Allocate the next Peter Zhou local id from an existing JSON store."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from validate_record import SUBJECTS, ValidationError, validate_subject


SUBJECT_KINDS = {"wrong-question", "practice-question", "explanation"}
ID_FIELDS = {
    "attempt": "attempt_id",
    "correction-paper": "correction_paper_id",
    "explanation": "explanation_id",
    "practice-question": "practice_question_id",
    "wrong-question": "wrong_question_id",
}


def load_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid JSON store: {exc}") from exc
    if not isinstance(raw, list):
        raise ValidationError("store must be a JSON list")
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValidationError(f"store[{index}] must be an object")
    return raw


def pattern_for(kind: str, subject: str | None) -> re.Pattern[str]:
    if kind == "wrong-question":
        return re.compile(rf"{re.escape(subject or '')}-(\d{{4}})")
    if kind == "practice-question":
        return re.compile(rf"practice-{re.escape(subject or '')}-(\d{{4}})")
    if kind == "explanation":
        return re.compile(rf"explanation-{re.escape(subject or '')}-(\d{{4}})")
    if kind == "correction-paper":
        return re.compile(r"correction-paper-(\d{4})")
    if kind == "attempt":
        return re.compile(r"attempt-(\d{4})")
    raise ValidationError(f"unsupported id kind: {kind}")


def format_id(kind: str, number: int, subject: str | None) -> str:
    suffix = f"{number:04d}"
    if kind == "wrong-question":
        return f"{subject}-{suffix}"
    if kind == "practice-question":
        return f"practice-{subject}-{suffix}"
    if kind == "explanation":
        return f"explanation-{subject}-{suffix}"
    if kind == "correction-paper":
        return f"correction-paper-{suffix}"
    if kind == "attempt":
        return f"attempt-{suffix}"
    raise ValidationError(f"unsupported id kind: {kind}")


def allocate_id(kind: str, records: list[dict[str, Any]], subject: str | None = None) -> str:
    if kind in SUBJECT_KINDS:
        if not subject:
            raise ValidationError(f"--subject is required for {kind}")
        validate_subject(subject)
    elif subject:
        raise ValidationError(f"--subject is not used for {kind}")

    field = ID_FIELDS[kind]
    pattern = pattern_for(kind, subject)
    max_number = 0
    for record in records:
        value = record.get(field)
        if isinstance(value, str):
            match = pattern.fullmatch(value)
            if match:
                max_number = max(max_number, int(match.group(1)))
    return format_id(kind, max_number + 1, subject)


def main() -> int:
    parser = argparse.ArgumentParser(description="Allocate the next Peter Zhou record id.")
    parser.add_argument("--kind", required=True, choices=sorted(ID_FIELDS))
    parser.add_argument("--store", required=True, type=Path)
    parser.add_argument("--subject", choices=sorted(SUBJECTS))
    args = parser.parse_args()

    try:
        new_id = allocate_id(args.kind, load_records(args.store), args.subject)
    except ValidationError as exc:
        print(f"allocate-id: {exc}", file=sys.stderr)
        return 1

    print(json.dumps({"kind": args.kind, "id": new_id}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
