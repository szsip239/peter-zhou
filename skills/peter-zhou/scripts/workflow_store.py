#!/usr/bin/env python3
"""Persistent resumable workflow state for Peter Zhou Agent-driven operations."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any

from json_store import atomic_write_json
from validate_record import ValidationError
from workflow_metrics import validate_workflow_metrics


WORKFLOW_RUN_SCHEMA = "workflow_run.v1"
WORKFLOW_RESULT_SCHEMA = "workflow_result.v1"
WORKFLOW_PROMPT_VERSION = "2026-07-29.1"
AGENT_MODEL_IDENTITY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
WORKFLOW_STATUSES = {
    "prepared",
    "running",
    "waiting_for_agent",
    "waiting_for_user_review",
    "validating",
    "completed",
    "failed",
}
WORKFLOW_TRANSITIONS = {
    "prepared": {"prepared", "running", "waiting_for_agent", "waiting_for_user_review", "completed", "failed"},
    "running": {"running", "waiting_for_agent", "waiting_for_user_review", "validating", "completed", "failed"},
    "waiting_for_agent": {"waiting_for_agent", "waiting_for_user_review", "validating", "completed", "failed"},
    "waiting_for_user_review": {"waiting_for_user_review", "waiting_for_agent", "completed", "failed"},
    "validating": {"validating", "waiting_for_agent", "waiting_for_user_review", "completed", "failed"},
    "failed": {"failed", "running", "waiting_for_agent", "waiting_for_user_review"},
    "completed": {"completed"},
}
WORKFLOW_KINDS = {
    "paper_recognition",
    "paper_recognition_batch",
    "answer_grading",
    "mistake_explanation",
    "knowledge_courseware",
    "correction_paper",
    "agent_chat_review",
}


def workflow_root(data_dir: Path) -> Path:
    return data_dir / "workflows"


def workflow_path(data_dir: Path, workflow_id: str) -> Path:
    return workflow_root(data_dir) / workflow_id / "run.json"


def validate_workflow_id(value: str) -> None:
    if not re.fullmatch(r"workflow-[a-z0-9-]+-[a-f0-9]{12}(?:-\d{2})?", value):
        raise ValidationError("workflow_id has an invalid format")


def validate_workflow_run(run: Any) -> dict[str, Any]:
    if not isinstance(run, dict):
        raise ValidationError("workflow run must be an object")
    if run.get("schema_version") != WORKFLOW_RUN_SCHEMA:
        raise ValidationError(f"workflow schema_version must be {WORKFLOW_RUN_SCHEMA}")
    validate_workflow_id(str(run.get("workflow_id", "")))
    if run.get("workflow_kind") not in WORKFLOW_KINDS:
        raise ValidationError("workflow_kind is unsupported")
    if run.get("status") not in WORKFLOW_STATUSES:
        raise ValidationError("workflow status is unsupported")
    if not isinstance(run.get("fingerprint"), str) or len(run["fingerprint"]) != 64:
        raise ValidationError("workflow fingerprint must be sha256")
    if not isinstance(run.get("completed_steps"), list):
        raise ValidationError("completed_steps must be a list")
    if not isinstance(run.get("artifacts"), list):
        raise ValidationError("artifacts must be a list")
    if not isinstance(run.get("warnings"), list):
        raise ValidationError("warnings must be a list")
    if not isinstance(run.get("inputs"), dict):
        raise ValidationError("inputs must be an object")
    if "performance_metrics" in run:
        validate_workflow_metrics(run["performance_metrics"])
    return run


def hash_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_agent_model_identity(value: str) -> str:
    if not AGENT_MODEL_IDENTITY_PATTERN.fullmatch(value):
        raise ValidationError(
            "agent model identity must be 1-128 safe identifier characters"
        )
    return value


def workflow_fingerprint(kind: str, inputs: dict[str, Any]) -> str:
    model_identity = validate_agent_model_identity(
        str(inputs.get("agent_model_identity", "agent-native-model"))
    )
    normalized: dict[str, Any] = {
        "workflow_kind": kind,
        "workflow_schema": WORKFLOW_RUN_SCHEMA,
        "prompt_version": WORKFLOW_PROMPT_VERSION,
        "model_identity": model_identity,
    }
    if kind in {"paper_recognition", "paper_recognition_batch"}:
        normalized["fallback_model_identity"] = os.environ.get(
            "ARK_MODEL", "doubao-seed-2.0-pro"
        )
    for key, value in sorted(inputs.items()):
        if key.endswith("_path") and isinstance(value, str):
            path = Path(value)
            normalized[key] = {
                "path": str(path.resolve()),
                "sha256": hash_path(path) if path.is_file() else "missing",
            }
        elif key.endswith("_paths") and isinstance(value, list):
            normalized[key] = [
                {
                    "path": str(Path(item).resolve()),
                    "sha256": hash_path(Path(item)) if Path(item).is_file() else "missing",
                }
                for item in value
            ]
        else:
            normalized[key] = value
    payload = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def base_workflow_id(kind: str, fingerprint: str) -> str:
    slug = kind.replace("_", "-")
    return f"workflow-{slug}-{fingerprint[:12]}"


def allocate_workflow_id(data_dir: Path, kind: str, fingerprint: str, refresh: bool) -> str:
    base = base_workflow_id(kind, fingerprint)
    if not refresh or not workflow_path(data_dir, base).exists():
        return base
    counter = 2
    while workflow_path(data_dir, f"{base}-{counter:02d}").exists():
        counter += 1
    return f"{base}-{counter:02d}"


def find_by_fingerprint(data_dir: Path, kind: str, fingerprint: str) -> dict[str, Any] | None:
    path = workflow_path(data_dir, base_workflow_id(kind, fingerprint))
    if not path.is_file():
        return None
    try:
        run = json.loads(path.read_text(encoding="utf-8"))
        validate_workflow_run(run)
    except (OSError, json.JSONDecodeError, ValidationError):
        return None
    if run["workflow_kind"] != kind or run["fingerprint"] != fingerprint:
        return None
    return run


def save_workflow(data_dir: Path, run: dict[str, Any]) -> None:
    validate_workflow_run(run)
    path = workflow_path(data_dir, run["workflow_id"])
    if path.is_file():
        try:
            previous = validate_workflow_run(json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError as exc:
            raise ValidationError(f"invalid existing workflow JSON: {run['workflow_id']}") from exc
        if run["status"] not in WORKFLOW_TRANSITIONS[previous["status"]]:
            raise ValidationError(
                f"invalid workflow status transition: {previous['status']} -> {run['status']}"
            )
    atomic_write_json(path, run)


def load_workflow(data_dir: Path, workflow_id: str) -> dict[str, Any]:
    validate_workflow_id(workflow_id)
    path = workflow_path(data_dir, workflow_id)
    if not path.is_file():
        raise ValidationError(f"workflow not found: {workflow_id}")
    try:
        run = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid workflow JSON: {workflow_id}") from exc
    return validate_workflow_run(run)


def list_workflows(data_dir: Path) -> list[dict[str, Any]]:
    runs = []
    for path in workflow_root(data_dir).glob("workflow-*/run.json"):
        try:
            runs.append(load_workflow(data_dir, path.parent.name))
        except ValidationError:
            continue
    return sorted(runs, key=lambda run: (run.get("updated_at", ""), run["workflow_id"]), reverse=True)


def result_envelope(run: dict[str, Any], *, reused: bool = False) -> dict[str, Any]:
    return {
        "schema_version": WORKFLOW_RESULT_SCHEMA,
        "workflow_id": run["workflow_id"],
        "workflow_kind": run["workflow_kind"],
        "status": run["status"],
        "completed_steps": run["completed_steps"],
        "current_step": run.get("current_step"),
        "next_action": run.get("next_action"),
        "artifacts": run["artifacts"],
        "warnings": run["warnings"],
        "error": run.get("error"),
        "result_summary": run.get("result_summary"),
        "learning_access": run.get("learning_access"),
        "reused": reused,
    }
