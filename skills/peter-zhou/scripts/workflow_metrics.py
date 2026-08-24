#!/usr/bin/env python3
"""Privacy-safe runtime metrics for Peter Zhou workflows."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

from validate_record import ValidationError


WORKFLOW_METRICS_SCHEMA = "workflow_metrics.v1"
WORKFLOW_METRICS_REPORT_SCHEMA = "workflow_metrics_report.v1"
IMAGE_SUFFIXES = {".jpeg", ".jpg", ".png", ".webp"}
NATIVE_VISION_STEPS = {
    "generate_explanation",
    "native_vision",
    "printability_review",
    "returned_scan_extraction",
    "source_route_review",
}
IMAGE_GENERATION_STEPS = {"generate_xiaohei", "xiaohei_image"}
SCRIPT_OPERATIONS = {"start", "resume"}
TASK_TYPES = {"text", "native_vision", "image_generation"}
CACHE_NAMES = {
    "workflow_fingerprint",
    "explanation_archive",
    "printability_review",
    "rendered_pages",
}
CACHE_OUTCOMES = {"hit", "miss"}
EXTERNAL_ADAPTERS = {"doubao_fallback", "pdftoppm"}
EXTERNAL_OUTCOMES = {"success", "failed"}


def empty_workflow_metrics() -> dict[str, Any]:
    return {
        "schema_version": WORKFLOW_METRICS_SCHEMA,
        "script_calls": [],
        "agent_tasks": [],
        "user_waits": [],
        "cache_events": [],
        "external_calls": [],
    }


def _validate_event_keys(
    event: Any,
    *,
    name: str,
    allowed: set[str],
    required: set[str],
) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise ValidationError(f"workflow metrics {name} must be an object")
    keys = set(event)
    if not required.issubset(keys) or not keys.issubset(allowed):
        raise ValidationError(f"workflow metrics {name} has invalid fields")
    return event


def _require_enum(value: Any, allowed: set[str], name: str) -> None:
    if not isinstance(value, str) or value not in allowed:
        raise ValidationError(f"workflow metrics {name} is invalid")


def _require_step(value: Any, name: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9_]{1,64}", value):
        raise ValidationError(f"workflow metrics {name} is invalid")


def _require_timestamp(value: Any, name: str, *, nullable: bool = False) -> None:
    if nullable and value is None:
        return
    if not isinstance(value, str) or len(value) > 40:
        raise ValidationError(f"workflow metrics {name} is invalid")
    try:
        datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError(f"workflow metrics {name} is invalid") from exc


def _require_nonnegative_int(value: Any, name: str, *, nullable: bool = False) -> None:
    if nullable and value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValidationError(f"workflow metrics {name} is invalid")


def validate_workflow_metrics(metrics: Any) -> dict[str, Any]:
    if not isinstance(metrics, dict):
        raise ValidationError("workflow metrics must be an object")
    if metrics.get("schema_version") != WORKFLOW_METRICS_SCHEMA:
        raise ValidationError(
            f"workflow metrics schema_version must be {WORKFLOW_METRICS_SCHEMA}"
        )
    allowed_top_level = {
        "schema_version",
        "script_calls",
        "agent_tasks",
        "user_waits",
        "cache_events",
        "external_calls",
    }
    if set(metrics) != allowed_top_level:
        raise ValidationError("workflow metrics has invalid fields")
    for key in allowed_top_level - {"schema_version"}:
        if not isinstance(metrics.get(key), list):
            raise ValidationError(f"workflow metrics {key} must be a list")
    for event in metrics["script_calls"]:
        event = _validate_event_keys(
            event,
            name="script_call",
            allowed={"operation", "started_at", "duration_ms", "reused"},
            required={"operation", "started_at", "duration_ms", "reused"},
        )
        _require_enum(event["operation"], SCRIPT_OPERATIONS, "script operation")
        _require_timestamp(event["started_at"], "script started_at")
        _require_nonnegative_int(event["duration_ms"], "script duration_ms")
        if not isinstance(event["reused"], bool):
            raise ValidationError("workflow metrics script reused is invalid")
    for event in metrics["agent_tasks"]:
        event = _validate_event_keys(
            event,
            name="agent_task",
            allowed={
                "step",
                "task_type",
                "issued_at",
                "resumed_at",
                "wait_ms",
                "prompt_bytes",
                "image_count",
                "image_bytes",
                "output_bytes",
            },
            required={
                "step",
                "task_type",
                "issued_at",
                "resumed_at",
                "wait_ms",
                "prompt_bytes",
                "image_count",
                "image_bytes",
            },
        )
        _require_step(event["step"], "agent step")
        _require_enum(event["task_type"], TASK_TYPES, "agent task_type")
        _require_timestamp(event["issued_at"], "agent issued_at")
        _require_timestamp(event["resumed_at"], "agent resumed_at", nullable=True)
        _require_nonnegative_int(event["wait_ms"], "agent wait_ms", nullable=True)
        _require_nonnegative_int(event["prompt_bytes"], "agent prompt_bytes")
        _require_nonnegative_int(event["image_count"], "agent image_count")
        _require_nonnegative_int(event["image_bytes"], "agent image_bytes")
        if "output_bytes" in event:
            _require_nonnegative_int(
                event["output_bytes"],
                "agent output_bytes",
                nullable=True,
            )
    for event in metrics["user_waits"]:
        event = _validate_event_keys(
            event,
            name="user_wait",
            allowed={"step", "sequence", "issued_at"},
            required={"step", "sequence", "issued_at"},
        )
        _require_step(event["step"], "user step")
        _require_nonnegative_int(event["sequence"], "user sequence")
        _require_timestamp(event["issued_at"], "user issued_at")
    for event in metrics["cache_events"]:
        event = _validate_event_keys(
            event,
            name="cache_event",
            allowed={"cache", "outcome", "at"},
            required={"cache", "outcome", "at"},
        )
        _require_enum(event["cache"], CACHE_NAMES, "cache name")
        _require_enum(event["outcome"], CACHE_OUTCOMES, "cache outcome")
        _require_timestamp(event["at"], "cache at")
    for event in metrics["external_calls"]:
        event = _validate_event_keys(
            event,
            name="external_call",
            allowed={"adapter", "duration_ms", "outcome", "at"},
            required={"adapter", "duration_ms", "outcome", "at"},
        )
        _require_enum(event["adapter"], EXTERNAL_ADAPTERS, "external adapter")
        _require_nonnegative_int(event["duration_ms"], "external duration_ms")
        _require_enum(event["outcome"], EXTERNAL_OUTCOMES, "external outcome")
        _require_timestamp(event["at"], "external at")
    return metrics


def ensure_workflow_metrics(run: dict[str, Any]) -> dict[str, Any]:
    metrics = run.get("performance_metrics")
    if metrics is None:
        metrics = empty_workflow_metrics()
        run["performance_metrics"] = metrics
    return validate_workflow_metrics(metrics)


def _task_type(step: str) -> str:
    if step in NATIVE_VISION_STEPS:
        return "native_vision"
    if step in IMAGE_GENERATION_STEPS:
        return "image_generation"
    return "text"


def _file_size(value: Any) -> int:
    if not isinstance(value, str):
        return 0
    path = Path(value)
    try:
        return path.stat().st_size if path.is_file() else 0
    except OSError:
        return 0


def record_boundary_issued(run: dict[str, Any], now: str) -> None:
    action = run.get("next_action")
    if not isinstance(action, dict):
        return
    metrics = ensure_workflow_metrics(run)
    step = str(run.get("current_step") or "unknown")
    if action.get("kind") in {"agent_task", "agent_image_task"}:
        if (
            metrics["agent_tasks"]
            and metrics["agent_tasks"][-1]["step"] == step
            and metrics["agent_tasks"][-1]["resumed_at"] is None
        ):
            return
        prompt_bytes = _file_size(action.get("instructions_ref"))
        image_paths = [
            value
            for value in action.get("input_refs", [])
            if isinstance(value, str) and Path(value).suffix.lower() in IMAGE_SUFFIXES
        ]
        metrics["agent_tasks"].append(
            {
                "step": step,
                "task_type": _task_type(step),
                "issued_at": now,
                "resumed_at": None,
                "wait_ms": None,
                "prompt_bytes": prompt_bytes,
                "image_count": len(image_paths),
                "image_bytes": sum(_file_size(value) for value in image_paths),
                "output_bytes": None,
            }
        )
        return
    if action.get("kind") not in {"user_question", "user_review"}:
        return
    progress = action.get("progress")
    sequence = (
        progress.get("position")
        if isinstance(progress, dict) and isinstance(progress.get("position"), int)
        else len(run.get("completed_steps") or [])
    )
    if (
        metrics["user_waits"]
        and metrics["user_waits"][-1]["step"] == step
        and metrics["user_waits"][-1]["sequence"] == sequence
    ):
        return
    metrics["user_waits"].append(
        {"step": step, "sequence": max(0, sequence), "issued_at": now}
    )


def record_agent_task_resumed(
    run: dict[str, Any],
    now: str,
    output_path: Path | None = None,
) -> None:
    metrics = ensure_workflow_metrics(run)
    if not metrics["agent_tasks"]:
        return
    event = metrics["agent_tasks"][-1]
    if event["resumed_at"] is not None:
        return
    issued_at = datetime.fromisoformat(event["issued_at"])
    resumed_at = datetime.fromisoformat(now)
    event["resumed_at"] = now
    event["wait_ms"] = max(0, int((resumed_at - issued_at).total_seconds() * 1000))
    event["output_bytes"] = _file_size(str(output_path)) if output_path is not None else 0


def record_inline_agent_task(
    run: dict[str, Any],
    *,
    step: str,
    at: str,
    prompt_path: str | None = None,
) -> None:
    _require_step(step, "agent step")
    metrics = ensure_workflow_metrics(run)
    metrics["agent_tasks"].append(
        {
            "step": step,
            "task_type": "text",
            "issued_at": at,
            "resumed_at": at,
            "wait_ms": 0,
            "prompt_bytes": _file_size(prompt_path),
            "image_count": 0,
            "image_bytes": 0,
            "output_bytes": 0,
        }
    )


def record_script_call(
    run: dict[str, Any],
    *,
    operation: str,
    started_at: str,
    duration_ms: int,
    reused: bool,
) -> None:
    metrics = ensure_workflow_metrics(run)
    metrics["script_calls"].append(
        {
            "operation": operation,
            "started_at": started_at,
            "duration_ms": max(0, duration_ms),
            "reused": reused,
        }
    )
    if reused:
        metrics["cache_events"].append(
            {"cache": "workflow_fingerprint", "outcome": "hit", "at": started_at}
        )


def record_cache_event(
    run: dict[str, Any],
    *,
    cache: str,
    outcome: str,
    at: str,
) -> None:
    _require_enum(cache, CACHE_NAMES, "cache name")
    _require_enum(outcome, CACHE_OUTCOMES, "cache outcome")
    metrics = ensure_workflow_metrics(run)
    metrics["cache_events"].append({"cache": cache, "outcome": outcome, "at": at})


def record_external_call(
    run: dict[str, Any],
    *,
    adapter: str,
    duration_ms: int,
    outcome: str,
    at: str,
) -> None:
    _require_enum(adapter, EXTERNAL_ADAPTERS, "external adapter")
    _require_enum(outcome, EXTERNAL_OUTCOMES, "external outcome")
    metrics = ensure_workflow_metrics(run)
    metrics["external_calls"].append(
        {
            "adapter": adapter,
            "duration_ms": max(0, duration_ms),
            "outcome": outcome,
            "at": at,
        }
    )


def _empty_step_summary() -> dict[str, Any]:
    return {
        "agent_task_count": 0,
        "agent_task_types": {},
        "agent_wait_ms": 0,
        "prompt_bytes": 0,
        "image_count": 0,
        "image_bytes": 0,
        "agent_output_bytes": 0,
        "user_wait_count": 0,
    }


def aggregate_workflow_metrics(runs: list[dict[str, Any]]) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": WORKFLOW_METRICS_REPORT_SCHEMA,
        "workflow_kinds": {},
    }
    for run in runs:
        metrics = ensure_workflow_metrics(run)
        kind = run["workflow_kind"]
        summary = report["workflow_kinds"].setdefault(
            kind,
            {
                "run_count": 0,
                "script_call_count": 0,
                "script_duration_ms": 0,
                "agent_task_count": 0,
                "agent_task_types": {},
                "agent_wait_ms": 0,
                "prompt_bytes": 0,
                "image_count": 0,
                "image_bytes": 0,
                "agent_output_bytes": 0,
                "user_wait_count": 0,
                "fallback_count": 0,
                "external_call_count": 0,
                "external_duration_ms": 0,
                "external_adapters": {},
                "cache_hits": 0,
                "cache_misses": 0,
                "steps": {},
            },
        )
        summary["run_count"] += 1
        summary["script_call_count"] += len(metrics["script_calls"])
        summary["script_duration_ms"] += sum(
            event["duration_ms"] for event in metrics["script_calls"]
        )
        summary["agent_task_count"] += len(metrics["agent_tasks"])
        summary["agent_wait_ms"] += sum(
            event["wait_ms"] or 0 for event in metrics["agent_tasks"]
        )
        summary["prompt_bytes"] += sum(
            event["prompt_bytes"] for event in metrics["agent_tasks"]
        )
        summary["image_count"] += sum(
            event["image_count"] for event in metrics["agent_tasks"]
        )
        summary["image_bytes"] += sum(
            event["image_bytes"] for event in metrics["agent_tasks"]
        )
        summary["agent_output_bytes"] += sum(
            event.get("output_bytes") or 0 for event in metrics["agent_tasks"]
        )
        summary["user_wait_count"] += len(metrics["user_waits"])
        summary["fallback_count"] += sum(
            event["adapter"] == "doubao_fallback"
            for event in metrics["external_calls"]
        )
        summary["external_call_count"] += len(metrics["external_calls"])
        summary["external_duration_ms"] += sum(
            event["duration_ms"] for event in metrics["external_calls"]
        )
        for event in metrics["external_calls"]:
            adapter = summary["external_adapters"].setdefault(
                event["adapter"],
                {"call_count": 0, "duration_ms": 0, "failure_count": 0},
            )
            adapter["call_count"] += 1
            adapter["duration_ms"] += event["duration_ms"]
            adapter["failure_count"] += event["outcome"] == "failed"
        summary["cache_hits"] += sum(
            event["outcome"] == "hit" for event in metrics["cache_events"]
        )
        summary["cache_misses"] += sum(
            event["outcome"] == "miss" for event in metrics["cache_events"]
        )
        for event in metrics["agent_tasks"]:
            task_type = event["task_type"]
            summary["agent_task_types"][task_type] = (
                summary["agent_task_types"].get(task_type, 0) + 1
            )
            step = summary["steps"].setdefault(event["step"], _empty_step_summary())
            step["agent_task_count"] += 1
            step["agent_task_types"][task_type] = (
                step["agent_task_types"].get(task_type, 0) + 1
            )
            step["agent_wait_ms"] += event["wait_ms"] or 0
            step["prompt_bytes"] += event["prompt_bytes"]
            step["image_count"] += event["image_count"]
            step["image_bytes"] += event["image_bytes"]
            step["agent_output_bytes"] += event.get("output_bytes") or 0
        for event in metrics["user_waits"]:
            step = summary["steps"].setdefault(event["step"], _empty_step_summary())
            step["user_wait_count"] += 1
    return report
