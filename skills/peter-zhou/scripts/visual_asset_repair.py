#!/usr/bin/env python3
"""Audit and repair printable visual assets for existing mistake records."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from intake_recognition import crop_region_images, page_image_by_number, save_crop_images
from json_store import atomic_write_json, load_store
from validate_record import (
    ValidationError,
    load_json,
    validate_formula_latex,
    validate_raw_mistake,
    validate_student_facing_assets,
    validate_subject,
)


SYMBOLIC_TEXT_RE = re.compile(r"[△∠≅⊥㎡°√]|\\b(?:cm|m²|m2)\\b|\\d+\\s*/\\s*\\d+")
PRINT_REVIEW_SCHEMA = "correction_printability_review.v1"
REQUIRED_TEXT_MARK_RE = re.compile(
    r"(?:加点|着重号|(?:画|划)(?:横线|波浪线|线)(?:的)?(?:字|词|句|语句|部分))"
)


def required_text_marks_missing(record: dict[str, Any]) -> bool:
    visible_text = "\n".join(
        str(record.get(field) or "") for field in ("context_text", "original_question")
    )
    return bool(REQUIRED_TEXT_MARK_RE.search(visible_text)) and not record.get("text_marks")


def file_sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def print_payload(record: dict[str, Any], data_dir: Path) -> dict[str, Any]:
    assets: list[dict[str, Any]] = []
    for asset in record.get("student_facing_assets") or []:
        if not isinstance(asset, dict):
            continue
        asset_ref = asset.get("asset_ref")
        assets.append(
            {
                "asset_type": asset.get("asset_type", ""),
                "title": asset.get("title", ""),
                "content": asset.get("content", ""),
                "latex": asset.get("latex", ""),
                "asset_ref": asset_ref or "",
                "asset_sha256": (
                    file_sha256(data_dir / asset_ref)
                    if isinstance(asset_ref, str) and asset_ref
                    else None
                ),
            }
        )
    return {
        "question_kind": record.get("question_kind", "text"),
        "context_text": record.get("context_text", ""),
        "original_question": record.get("original_question", ""),
        "text_marks": record.get("text_marks") or [],
        "correct_answer": record.get("correct_answer", ""),
        "solution_outline": record.get("solution_outline", ""),
        "formula_latex": record.get("formula_latex") or [],
        "student_facing_assets": assets,
    }


def print_payload_sha256(record: dict[str, Any], data_dir: Path) -> str:
    encoded = json.dumps(
        print_payload(record, data_dir),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def print_review_state(record: dict[str, Any], data_dir: Path) -> dict[str, Any]:
    if required_text_marks_missing(record):
        return {"status": "stale", "reason": "required_text_marks_missing"}
    missing_assets = []
    for asset in record.get("student_facing_assets") or []:
        if not isinstance(asset, dict):
            continue
        asset_ref = asset.get("asset_ref")
        if isinstance(asset_ref, str) and asset_ref and not (data_dir / asset_ref).is_file():
            missing_assets.append(asset_ref)
    if missing_assets:
        return {"status": "stale", "reason": "missing_asset_files", "missing_assets": missing_assets}
    review = record.get("print_review")
    if not isinstance(review, dict):
        return {"status": "unreviewed", "reason": "print_review_missing"}
    current_hash = print_payload_sha256(record, data_dir)
    if review.get("payload_sha256") != current_hash:
        return {"status": "stale", "reason": "print_payload_changed"}
    return {
        "status": review.get("status"),
        "reason": "review_current",
        "issue_types": review.get("issue_types", []),
    }


def validate_review_item(item: Any) -> tuple[str, str, list[str], str]:
    if not isinstance(item, dict):
        raise ValidationError("printability review items must be objects")
    wrong_question_id = item.get("wrong_question_id")
    status = item.get("status")
    issue_types = item.get("issue_types")
    review_notes = item.get("review_notes")
    if not isinstance(wrong_question_id, str) or not wrong_question_id:
        raise ValidationError("printability review requires wrong_question_id")
    if status not in {"approved", "rejected"}:
        raise ValidationError("printability review status must be approved or rejected")
    if not isinstance(issue_types, list) or any(
        not isinstance(value, str) or not value.strip() for value in issue_types
    ):
        raise ValidationError("printability review issue_types must be a list of strings")
    if status == "approved" and issue_types:
        raise ValidationError("approved printability review must not contain issue_types")
    if status == "rejected" and not issue_types:
        raise ValidationError("rejected printability review requires issue_types")
    if not isinstance(review_notes, str):
        raise ValidationError("printability review requires review_notes")
    return wrong_question_id, status, list(dict.fromkeys(issue_types)), review_notes


def apply_print_reviews(
    data_dir: Path,
    reviews_path: Path,
    reviewed_at: str,
    expected_ids: list[str] | None = None,
) -> dict[str, Any]:
    payload = load_json(reviews_path)
    if not isinstance(payload, dict) or payload.get("schema_version") != PRINT_REVIEW_SCHEMA:
        raise ValidationError(f"printability review must use {PRINT_REVIEW_SCHEMA}")
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise ValidationError("printability review items must be a non-empty list")

    parsed = [validate_review_item(item) for item in items]
    ids = [item[0] for item in parsed]
    if len(ids) != len(set(ids)):
        raise ValidationError("printability review wrong_question_id values must be unique")
    if expected_ids is not None and set(ids) != set(expected_ids):
        raise ValidationError("printability review must cover exactly the requested wrong questions")

    stores = load_records_by_store(data_dir, None)
    locations: dict[str, tuple[Path, int, dict[str, Any]]] = {}
    for store_path, records in stores.items():
        for index, record in enumerate(records):
            locations[record["wrong_question_id"]] = (store_path, index, record)

    touched: set[Path] = set()
    for wrong_question_id, status, issue_types, review_notes in parsed:
        if wrong_question_id not in locations:
            raise ValidationError(f"wrong question not found: {wrong_question_id}")
        store_path, index, record = locations[wrong_question_id]
        if status == "approved" and required_text_marks_missing(record):
            raise ValidationError(
                f"{wrong_question_id} cannot be approved: required text marks are missing"
            )
        updated = dict(record)
        updated["print_review"] = {
            "status": status,
            "reviewed_by": "agent_native_vision",
            "reviewed_at": reviewed_at,
            "payload_sha256": print_payload_sha256(updated, data_dir),
            "issue_types": issue_types,
            "review_notes": review_notes,
        }
        validate_raw_mistake(updated)
        stores[store_path][index] = updated
        touched.add(store_path)

    for store_path in sorted(touched):
        atomic_write_json(store_path, stores[store_path])
    return {
        "reviewed_wrong_question_ids": ids,
        "approved_wrong_question_ids": [item[0] for item in parsed if item[1] == "approved"],
        "rejected_wrong_question_ids": [item[0] for item in parsed if item[1] == "rejected"],
    }


def mistake_store_paths(data_dir: Path, subject: str | None) -> list[Path]:
    mistake_dir = data_dir / "mistake-bank"
    if subject:
        validate_subject(subject)
        path = mistake_dir / f"{subject}.json"
        return [path] if path.exists() else []
    return sorted(mistake_dir.glob("*.json")) if mistake_dir.exists() else []


def load_records_by_store(data_dir: Path, subject: str | None) -> dict[Path, list[dict[str, Any]]]:
    stores: dict[Path, list[dict[str, Any]]] = {}
    for path in mistake_store_paths(data_dir, subject):
        records = load_store(path)
        for record in records:
            validate_raw_mistake(record)
        stores[path] = records
    return stores


def has_safe_asset_ref(record: dict[str, Any], data_dir: Path) -> bool:
    for asset in record.get("student_facing_assets") or []:
        if (
            isinstance(asset, dict)
            and isinstance(asset.get("asset_ref"), str)
            and asset["asset_ref"].strip()
            and (data_dir / asset["asset_ref"]).is_file()
        ):
            return True
    return False


def symbolic_text_needs_latex(record: dict[str, Any]) -> bool:
    if record.get("formula_latex"):
        return False
    text = " ".join(
        str(record.get(field) or "")
        for field in ["original_question", "correct_answer", "solution_outline"]
    )
    return bool(SYMBOLIC_TEXT_RE.search(text))


def audit(data_dir: Path, subject: str | None) -> dict[str, Any]:
    visual_records: list[dict[str, Any]] = []
    missing_asset_refs: list[dict[str, Any]] = []
    symbolic_missing: list[str] = []

    for records in load_records_by_store(data_dir, subject).values():
        for record in records:
            if record.get("question_kind") != "visual" or not record.get("is_wrong", True):
                continue
            visual_records.append(record)
            if not has_safe_asset_ref(record, data_dir):
                missing_asset_refs.append(
                    {
                        "wrong_question_id": record["wrong_question_id"],
                        "paper_id": record["paper_id"],
                        "question_number": record["question_number"],
                        "asset_count": len(record.get("student_facing_assets") or []),
                    }
                )
            if symbolic_text_needs_latex(record):
                symbolic_missing.append(record["wrong_question_id"])

    return {
        "visual_record_count": len(visual_records),
        "missing_asset_ref_count": len(missing_asset_refs),
        "missing_asset_refs": missing_asset_refs,
        "symbolic_formula_latex_missing": symbolic_missing,
    }


def persist_assets_from_update(
    data_dir: Path,
    manifest: dict[str, Any],
    record: dict[str, Any],
    assets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    indexed_pages = page_image_by_number(manifest)
    persisted_assets: list[dict[str, Any]] = []
    for index, asset in enumerate(assets, start=1):
        if not isinstance(asset, dict):
            raise ValidationError("student_facing_assets entries must be objects")
        persisted = dict(asset)
        asset_regions = persisted.pop("asset_regions", None)
        asset_source_path = persisted.pop("asset_source_path", None)
        asset_ref = (
            f"student-assets/{record['paper_id']}__"
            f"{record['wrong_question_id']}__asset-{index:03d}.png"
        )
        if asset_regions:
            crops = crop_region_images(manifest, indexed_pages, asset_regions)
            (data_dir / asset_ref).parent.mkdir(parents=True, exist_ok=True)
            save_crop_images(crops, data_dir / asset_ref)
            persisted["asset_ref"] = asset_ref
        elif asset_source_path:
            source_path = Path(str(asset_source_path))
            if not source_path.exists():
                raise ValidationError(f"asset_source_path does not exist: {asset_source_path}")
            (data_dir / asset_ref).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_path, data_dir / asset_ref)
            persisted["asset_ref"] = asset_ref
        validate_student_facing_assets([persisted], allow_asset_ref=True)
        persisted_assets.append(persisted)
    return persisted_assets


def apply_updates(data_dir: Path, source_manifest_path: Path, updates_path: Path) -> dict[str, Any]:
    manifest = load_json(source_manifest_path)
    if not isinstance(manifest, dict):
        raise ValidationError("source manifest must be a JSON object")
    page_image_by_number(manifest)

    payload = load_json(updates_path)
    if not isinstance(payload, dict) or not isinstance(payload.get("updates"), list):
        raise ValidationError("updates file must contain an updates list")

    stores = load_records_by_store(data_dir, None)
    record_locations: dict[str, tuple[Path, int, dict[str, Any]]] = {}
    for store_path, records in stores.items():
        for index, record in enumerate(records):
            record_locations[record["wrong_question_id"]] = (store_path, index, record)

    touched: set[Path] = set()
    updated_ids: list[str] = []
    for update in payload["updates"]:
        if not isinstance(update, dict):
            raise ValidationError("updates entries must be objects")
        wrong_question_id = update.get("wrong_question_id")
        if not isinstance(wrong_question_id, str) or wrong_question_id not in record_locations:
            raise ValidationError(f"wrong question not found: {wrong_question_id}")
        store_path, index, record = record_locations[wrong_question_id]
        updated = dict(record)

        if "question_kind" in update:
            updated["question_kind"] = update["question_kind"]
        if "formula_latex" in update:
            validate_formula_latex(update["formula_latex"])
            updated["formula_latex"] = update["formula_latex"]
        if "student_facing_assets" in update:
            updated["student_facing_assets"] = persist_assets_from_update(
                data_dir,
                manifest,
                updated,
                update["student_facing_assets"],
            )

        validate_raw_mistake(updated)
        stores[store_path][index] = updated
        record_locations[wrong_question_id] = (store_path, index, updated)
        touched.add(store_path)
        updated_ids.append(wrong_question_id)

    for store_path in sorted(touched):
        atomic_write_json(store_path, stores[store_path])

    return {
        "updated_wrong_question_ids": updated_ids,
        "updated_store_paths": [str(path) for path in sorted(touched)],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit and repair Peter Zhou printable visual assets.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    audit_parser = subparsers.add_parser("audit", help="report visual records missing safe assets")
    audit_parser.add_argument("--data-dir", required=True, type=Path)
    audit_parser.add_argument("--subject")
    audit_parser.add_argument("--json", action="store_true")

    apply_parser = subparsers.add_parser("apply", help="apply script-owned visual asset repairs")
    apply_parser.add_argument("--data-dir", required=True, type=Path)
    apply_parser.add_argument("--source-manifest", required=True, type=Path)
    apply_parser.add_argument("--updates", required=True, type=Path)
    apply_parser.add_argument("--json", action="store_true")

    review_parser = subparsers.add_parser(
        "apply-print-review",
        help="persist Agent printability decisions with a script-owned payload fingerprint",
    )
    review_parser.add_argument("--data-dir", required=True, type=Path)
    review_parser.add_argument("--reviews", required=True, type=Path)
    review_parser.add_argument("--reviewed-at", required=True)
    review_parser.add_argument("--json", action="store_true")

    args = parser.parse_args()

    try:
        if args.command == "audit":
            payload = audit(args.data_dir, args.subject)
        elif args.command == "apply":
            payload = apply_updates(args.data_dir, args.source_manifest, args.updates)
        elif args.command == "apply-print-review":
            payload = apply_print_reviews(args.data_dir, args.reviews, args.reviewed_at)
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"visual-asset-repair: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
