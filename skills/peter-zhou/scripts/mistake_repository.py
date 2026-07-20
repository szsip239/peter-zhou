#!/usr/bin/env python3
"""Canonical mistake-bank access behind one small repository interface."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from json_store import atomic_write_json, load_store
from validate_record import ValidationError, validate_raw_mistake


def mistake_store_paths(data_dir: Path) -> list[Path]:
    root = data_dir / "mistake-bank"
    return sorted(root.glob("*.json")) if root.exists() else []


def load_all_mistakes(data_dir: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in mistake_store_paths(data_dir):
        for record in load_store(path):
            validate_raw_mistake(record)
            records.append(record)
    return records


def get_mistake(data_dir: Path, wrong_question_id: str) -> dict[str, Any]:
    for path in mistake_store_paths(data_dir):
        for record in load_store(path):
            if record.get("wrong_question_id") == wrong_question_id:
                validate_raw_mistake(record)
                return record
    raise ValidationError(f"wrong question not found: {wrong_question_id}")


def update_mistake(
    data_dir: Path,
    wrong_question_id: str,
    updater: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    for path in mistake_store_paths(data_dir):
        records = load_store(path)
        for index, record in enumerate(records):
            if record.get("wrong_question_id") != wrong_question_id:
                continue
            validate_raw_mistake(record)
            updated = updater(record)
            validate_raw_mistake(updated)
            records[index] = updated
            atomic_write_json(path, records)
            return updated
    raise ValidationError(f"wrong question not found: {wrong_question_id}")
