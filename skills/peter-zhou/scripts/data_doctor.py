#!/usr/bin/env python3
"""Read-only data/reference/storage diagnostics and safe cache pruning."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
from typing import Any

from json_store import load_store
from validate_record import (
    ValidationError,
    validate_practice_question,
    validate_raw_mistake,
)
from workflow_store import list_workflows


CACHE_DIRS = ("rendered-pages", "recognition-runs")
CANONICAL_DIRS = (
    "mistake-bank",
    "mistake-crops",
    "student-assets",
    "source-files",
    "answer-submissions",
    "correction-papers",
    "explanations",
    "explanation-pages",
    "explanation-assets",
    "knowledge-modules",
    "practice-questions",
)


def directory_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def referenced_asset_paths(data_dir: Path) -> set[Path]:
    refs: set[Path] = set()
    for store_path in sorted((data_dir / "mistake-bank").glob("*.json")):
        try:
            records = load_store(store_path)
        except ValidationError:
            continue
        for record in records:
            crop_ref = record.get("crop_image_ref")
            if isinstance(crop_ref, str):
                refs.add((data_dir / crop_ref).resolve())
            for asset in record.get("student_facing_assets", []):
                if isinstance(asset, dict) and isinstance(asset.get("asset_ref"), str):
                    refs.add((data_dir / asset["asset_ref"]).resolve())
    return refs


def audit(data_dir: Path) -> dict[str, Any]:
    root = data_dir.resolve()
    issues: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    records_by_id: dict[str, dict[str, Any]] = {}
    practice_records_by_id: dict[str, dict[str, Any]] = {}
    referenced = referenced_asset_paths(data_dir)
    for store_path in sorted((data_dir / "mistake-bank").glob("*.json")):
        try:
            records = load_store(store_path)
        except ValidationError as exc:
            issues.append({"code": "invalid_store", "ref": str(store_path), "detail": str(exc)})
            continue
        for record in records:
            try:
                validate_raw_mistake(record)
            except ValidationError as exc:
                issues.append(
                    {
                        "code": "invalid_mistake",
                        "ref": record.get("wrong_question_id", str(store_path)),
                        "detail": str(exc),
                    }
                )
                continue
            wrong_id = record["wrong_question_id"]
            records_by_id[wrong_id] = record
            if wrong_id in seen_ids:
                issues.append({"code": "duplicate_wrong_question_id", "ref": wrong_id})
            seen_ids.add(wrong_id)
            crop = (data_dir / record["crop_image_ref"]).resolve()
            if not crop.is_relative_to(root):
                issues.append({"code": "out_of_root_ref", "ref": record["crop_image_ref"]})
            elif not crop.is_file():
                issues.append({"code": "missing_crop", "ref": record["crop_image_ref"]})
            if record.get("question_kind") == "visual":
                safe_assets = [
                    asset
                    for asset in record.get("student_facing_assets", [])
                    if isinstance(asset, dict)
                    and (
                        (
                            isinstance(asset.get("asset_ref"), str)
                            and (data_dir / asset["asset_ref"]).is_file()
                        )
                        or bool(str(asset.get("content", "")).strip())
                    )
                ]
                if not safe_assets:
                    issues.append({"code": "visual_without_safe_asset", "ref": wrong_id})
            for asset in record.get("student_facing_assets", []):
                asset_ref = asset.get("asset_ref") if isinstance(asset, dict) else None
                if not isinstance(asset_ref, str):
                    continue
                asset_path = (data_dir / asset_ref).resolve()
                if not asset_path.is_relative_to(root):
                    issues.append({"code": "out_of_root_ref", "ref": asset_ref})
                elif not asset_path.is_file():
                    issues.append({"code": "missing_student_asset", "ref": asset_ref})

    for store_path in sorted((data_dir / "practice-questions").glob("*.json")):
        try:
            practice_records = load_store(store_path)
        except ValidationError as exc:
            issues.append(
                {"code": "invalid_practice_store", "ref": str(store_path), "detail": str(exc)}
            )
            continue
        for record in practice_records:
            try:
                validate_practice_question(record)
            except ValidationError as exc:
                issues.append(
                    {
                        "code": "invalid_practice_question",
                        "ref": record.get("practice_question_id", str(store_path)),
                        "detail": str(exc),
                    }
                )
                continue
            practice_question_id = record["practice_question_id"]
            if practice_question_id in practice_records_by_id:
                issues.append(
                    {
                        "code": "duplicate_practice_question_id",
                        "ref": practice_question_id,
                    }
                )
            practice_records_by_id[practice_question_id] = record

    source_names = []
    try:
        source_documents = load_store(data_dir / "source-documents.json")
    except ValidationError as exc:
        issues.append(
            {
                "code": "invalid_source_document_store",
                "ref": str(data_dir / "source-documents.json"),
                "detail": str(exc),
            }
        )
        source_documents = []
    for source in source_documents:
        name = source.get("file_name")
        if isinstance(name, str):
            source_names.append(name)
    for name in sorted({name for name in source_names if source_names.count(name) > 1}):
        issues.append({"code": "duplicate_source_file_name", "ref": name})

    submission_locations: dict[str, list[str]] = {}
    for status in ("inbox", "processed", "failed"):
        for path in sorted((data_dir / "answer-submissions" / status).glob("*.json")):
            submission_locations.setdefault(path.stem, []).append(status)
    for submission_id, locations in submission_locations.items():
        if len(locations) > 1:
            issues.append(
                {
                    "code": "duplicate_submission_state",
                    "ref": submission_id,
                    "states": locations,
                }
            )
    for path in sorted((data_dir / "answer-submissions" / "processed").glob("*.json")):
        try:
            processed = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            issues.append({"code": "invalid_processed_submission", "ref": str(path)})
            continue
        if not isinstance(processed, dict):
            issues.append({"code": "invalid_processed_submission", "ref": str(path)})
            continue
        submission = processed.get("submission", {})
        if not isinstance(submission, dict) or not isinstance(submission.get("items"), list):
            issues.append({"code": "invalid_processed_submission", "ref": str(path)})
            continue
        submission_id = submission.get("submission_id", path.stem)
        for item in submission.get("items", []):
            evidence_ref = (
                f"answer-submission:{submission_id}#{item.get('submission_item_id', '')}"
            )
            if item.get("target_kind") == "original_wrong_question":
                record = records_by_id.get(item.get("wrong_question_id"))
                applied = record and any(
                    attempt.get("evidence_ref") == evidence_ref
                    for attempt in record.get("original_attempts", [])
                )
            else:
                practice = None
                if item.get("target_kind") == "stored_practice_question":
                    practice = practice_records_by_id.get(item.get("practice_question_id"))
                linked = item.get("linked_wrong_question_ids", [])
                if not linked and practice:
                    linked = practice.get("linked_wrong_question_ids", [])
                linked_mastery_applied = bool(linked) and all(
                    evidence_ref
                    in records_by_id.get(wrong_id, {})
                    .get("correction", {})
                    .get("similar_practice_evidence_refs", [])
                    for wrong_id in linked
                )
                if item.get("target_kind") == "stored_practice_question":
                    practice_attempt_applied = bool(practice) and any(
                        attempt.get("evidence_ref") == evidence_ref
                        for attempt in practice.get("answer_attempts", [])
                    )
                    applied = practice_attempt_applied and linked_mastery_applied
                else:
                    applied = linked_mastery_applied
            if not applied:
                issues.append(
                    {
                        "code": "processed_submission_missing_mastery_evidence",
                        "ref": evidence_ref,
                    }
                )

    for metadata_path in sorted(data_dir.glob("knowledge-modules/*/*/courseware-metadata.json")):
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            issues.append({"code": "invalid_courseware_metadata", "ref": str(metadata_path)})
            continue
        html_ref = metadata.get("html_ref")
        if metadata.get("status") == "rendered_and_validated":
            if not isinstance(html_ref, str) or not (data_dir / html_ref).is_file():
                issues.append({"code": "validated_courseware_missing_html", "ref": str(metadata_path)})
        elif metadata.get("status") not in {"rendered", "draft", "failed"}:
            issues.append({"code": "invalid_courseware_status", "ref": str(metadata_path)})

    failed_or_resumable = []
    for run in list_workflows(data_dir):
        if run["status"] in {
            "prepared",
            "running",
            "waiting_for_agent",
            "waiting_for_user_review",
            "validating",
            "failed",
        }:
            failed_or_resumable.append(
                {
                    "workflow_id": run["workflow_id"],
                    "kind": run["workflow_kind"],
                    "status": run["status"],
                    "current_step": run.get("current_step"),
                }
            )

    orphan_assets = []
    for dirname in ("mistake-crops", "student-assets"):
        for path in sorted((data_dir / dirname).rglob("*")):
            if path.is_file() and path.suffix != ".json" and path.resolve() not in referenced:
                orphan_assets.append(str(path.relative_to(data_dir)))
    return {
        "schema_version": "data_audit.v1",
        "status": "ok" if not issues else "attention",
        "issue_count": len(issues),
        "issues": issues,
        "orphan_assets": orphan_assets,
        "failed_or_resumable_workflows": failed_or_resumable,
    }


def storage(data_dir: Path) -> dict[str, Any]:
    canonical = {name: directory_bytes(data_dir / name) for name in CANONICAL_DIRS}
    caches = {name: directory_bytes(data_dir / name) for name in CACHE_DIRS}
    return {
        "schema_version": "data_storage.v1",
        "canonical_bytes": sum(canonical.values()),
        "cache_bytes": sum(caches.values()),
        "canonical": canonical,
        "reproducible_caches": caches,
    }


def prune_cache(data_dir: Path, apply: bool) -> dict[str, Any]:
    targets = []
    for dirname in CACHE_DIRS:
        root = data_dir / dirname
        if root.exists():
            targets.extend(sorted(root.iterdir()))
    reclaimed = sum(directory_bytes(path) if path.is_dir() else path.stat().st_size for path in targets)
    if apply:
        for path in targets:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
    return {
        "schema_version": "cache_prune.v1",
        "dry_run": not apply,
        "target_count": len(targets),
        "reclaimable_bytes": reclaimed,
        "targets": [str(path.relative_to(data_dir)) for path in targets],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit Peter Zhou runtime data.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("audit", "storage"):
        command = subparsers.add_parser(name)
        command.add_argument("--data-dir", required=True, type=Path)
        command.add_argument("--json", action="store_true")
    prune = subparsers.add_parser("prune-cache")
    prune.add_argument("--data-dir", required=True, type=Path)
    prune.add_argument("--dry-run", action="store_true")
    prune.add_argument("--apply", action="store_true")
    prune.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "audit":
            payload = audit(args.data_dir)
        elif args.command == "storage":
            payload = storage(args.data_dir)
        elif args.command == "prune-cache":
            if args.apply and args.dry_run:
                raise ValidationError("--apply and --dry-run cannot be used together")
            payload = prune_cache(args.data_dir, args.apply)
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except (OSError, ValidationError) as exc:
        print(f"data-doctor: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
