#!/usr/bin/env python3
"""Script-owned JSON persistence helpers for Peter Zhou data stores."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from validate_record import (
    SOURCE_STATUSES,
    VALIDATORS,
    ValidationError,
    load_json,
    validate_source_document,
    validate_source_status_transition,
)


def load_store(path: Path) -> list[dict[str, Any]]:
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


def atomic_write_json(path: Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            suffix=".tmp",
            prefix=f".{path.name}.",
            dir=path.parent,
            encoding="utf-8",
            delete=False,
        ) as fp:
            temp_path = Path(fp.name)
            json.dump(data, fp, ensure_ascii=False, indent=2)
            fp.write("\n")
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(temp_path, path)
        fsync_directory(path.parent)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


def fsync_directory(path: Path) -> None:
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def atomic_write_text(path: Path | str, content: str, *, encoding: str = "utf-8") -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            suffix=".tmp",
            prefix=f".{path.name}.",
            dir=path.parent,
            encoding=encoding,
            delete=False,
        ) as fp:
            temp_path = Path(fp.name)
            fp.write(content)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(temp_path, path)
        fsync_directory(path.parent)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


def atomic_write_bytes(path: Path | str, content: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "wb",
            suffix=".tmp",
            prefix=f".{path.name}.",
            dir=path.parent,
            delete=False,
        ) as fp:
            temp_path = Path(fp.name)
            fp.write(content)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(temp_path, path)
        fsync_directory(path.parent)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


def append_record(kind: str, store_path: Path, record_path: Path) -> int:
    if kind not in VALIDATORS:
        raise ValidationError(f"unsupported record kind: {kind}")

    record = load_json(record_path)
    VALIDATORS[kind](record)
    records = load_store(store_path)
    records.append(record)
    atomic_write_json(store_path, records)
    return len(records)


def update_source_status(store_path: Path, file_name: str, status: str, timestamp: str) -> dict[str, Any]:
    records = load_store(store_path)
    for index, record in enumerate(records):
        if record.get("file_name") != file_name:
            continue

        validate_source_document(record)
        previous_status = record["status"]
        updated = dict(record)
        updated["status"] = status
        if status == "processed":
            updated["processed_at"] = timestamp
        if status == "confirmed":
            updated["confirmed_at"] = timestamp

        validate_source_status_transition(previous_status, status)
        validate_source_document(updated)
        records[index] = updated
        atomic_write_json(store_path, records)
        return updated

    raise ValidationError(f"source document not found: {file_name}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Safely update Peter Zhou JSON stores.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    append = subparsers.add_parser("append", help="validate and append one record to a JSON list store")
    append.add_argument("--kind", required=True, choices=sorted(VALIDATORS))
    append.add_argument("--store", required=True, type=Path)
    append.add_argument("--record", required=True, type=Path)

    update_status = subparsers.add_parser(
        "update-source-status",
        help="safely update one source document status",
    )
    update_status.add_argument("--store", required=True, type=Path)
    update_status.add_argument("--file-name", required=True)
    update_status.add_argument("--status", required=True, choices=sorted(SOURCE_STATUSES))
    update_status.add_argument("--timestamp", required=True)

    args = parser.parse_args()

    try:
        if args.command == "append":
            count = append_record(args.kind, args.store, args.record)
            payload = {"command": args.command, "count": count}
        elif args.command == "update-source-status":
            updated = update_source_status(args.store, args.file_name, args.status, args.timestamp)
            payload = {"command": args.command, "record": updated}
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"json-store: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
