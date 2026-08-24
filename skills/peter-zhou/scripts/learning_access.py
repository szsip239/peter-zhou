#!/usr/bin/env python3
"""Derive learning-gated home access decisions from canonical grading evidence."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from json_store import atomic_write_json
from dlna_notice import notify as notify_dlna
from ikuai_control import (
    plan_decision as plan_ikuai_decision,
    reconcile_decision as reconcile_ikuai_decision,
)
from mastery import mastery_score
from mistake_repository import load_all_mistakes
from runtime_config import DEFAULT_CONFIG_PATH, load_config
from validate_record import ValidationError


DECISION_SCHEMA_VERSION = "learning_access_decision.v1"
RESULT_SCHEMA_VERSION = "home_control_result.v1"
FAKE_STATE_SCHEMA_VERSION = "home_control_fake_state.v1"
ACCESS_STATE_SCHEMA_VERSION = "learning_access_state.v1"
CONTROL_STATE_SCHEMA_VERSION = "home_control_state.v1"
REFRESH_SCHEMA_VERSION = "learning_access_refresh.v1"
PLAN_SCHEMA_VERSION = "learning_access_plan.v1"


def load_runtime_policy(config_path: Path) -> tuple[Path, dict[str, Any]]:
    payload = load_config(config_path)
    policy = payload.get("home_control")
    if not isinstance(policy, dict):
        raise ValidationError("runtime config home_control must be an object")
    if policy.get("enabled") is not True:
        raise ValidationError("home_control must be enabled")
    return Path(payload["data_dir"]), policy


def parse_evaluation_time(raw: str, timezone: ZoneInfo) -> datetime:
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError("--at must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValidationError("--at must include a UTC offset")
    return parsed.astimezone(timezone)


def current_total_mastery_score(data_dir: Path) -> float:
    return round(
        sum(
            mastery_score(record)
            for record in load_all_mistakes(data_dir)
            if record["is_wrong"]
        ),
        2,
    )


def access_state_path(data_dir: Path) -> Path:
    return data_dir / "home-control" / "learning-access-state.json"


def control_state_path(data_dir: Path) -> Path:
    return data_dir / "home-control" / "home-control-state.json"


def load_access_state(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    state = load_json_object(path, "learning access state")
    if state.get("schema_version") != ACCESS_STATE_SCHEMA_VERSION:
        raise ValidationError("unsupported learning access state schema")
    for field in ("day_start_mastery_score", "last_total_mastery_score"):
        value = state.get(field)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
            raise ValidationError(f"learning access state {field} must be non-negative")
    if not isinstance(state.get("local_date"), str):
        raise ValidationError("learning access state local_date must be a string")
    return state


def evaluate(
    config_path: Path,
    at: str,
    *,
    persist_state: bool = True,
) -> dict[str, Any]:
    data_dir, policy = load_runtime_policy(config_path)
    try:
        timezone = ZoneInfo(policy["timezone"])
    except (KeyError, TypeError, ZoneInfoNotFoundError) as exc:
        raise ValidationError("home_control timezone must be a valid IANA timezone") from exc
    evaluation_time = parse_evaluation_time(at, timezone)
    local_date = evaluation_time.date().isoformat()
    total = current_total_mastery_score(data_dir)
    state_path = access_state_path(data_dir)
    previous_state = load_access_state(state_path)
    if previous_state is None:
        day_start_total = total
    elif previous_state["local_date"] == local_date:
        day_start_total = float(previous_state["day_start_mastery_score"])
    else:
        day_start_total = float(previous_state["last_total_mastery_score"])
    daily_delta = round(max(0.0, total - day_start_total), 2)
    if persist_state:
        atomic_write_json(
            state_path,
            {
                "schema_version": ACCESS_STATE_SCHEMA_VERSION,
                "local_date": local_date,
                "day_start_mastery_score": day_start_total,
                "last_total_mastery_score": total,
                "updated_at": evaluation_time.isoformat(),
            },
        )
    threshold = float(policy["daily_mastery_threshold"])
    unlocked = daily_delta >= threshold
    desired_state = "unlocked" if unlocked else "locked"
    services = [
        {
            "service_key": service["service_key"],
            "scope": service["scope"],
            "ikuai_rule_id": service["ikuai_rule_id"],
            "desired_access": "allowed" if unlocked else "blocked",
        }
        for service in policy["services"]
    ]
    decision_material = {
        "local_date": local_date,
        "daily_mastery_delta": daily_delta,
        "threshold": threshold,
        "desired_state": desired_state,
        "services": services,
        "total_mastery_score": total,
        "day_start_mastery_score": day_start_total,
    }
    decision_id = hashlib.sha256(
        json.dumps(decision_material, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]
    return {
        "schema_version": DECISION_SCHEMA_VERSION,
        "decision_id": decision_id,
        "evaluated_at": evaluation_time.isoformat(),
        "local_date": local_date,
        "timezone": str(timezone),
        "total_mastery_score": total,
        "day_start_mastery_score": day_start_total,
        "daily_mastery_delta": daily_delta,
        "daily_mastery_threshold": threshold,
        "remaining_points": round(max(0.0, threshold - daily_delta), 2),
        "desired_state": desired_state,
        "reason_code": "threshold_reached" if unlocked else "threshold_not_reached",
        "services": services,
        "score_source": "dashboard.total_mastery_score",
    }


def dashboard_status(
    data_dir: Path,
    at: str,
    config_path: Path = DEFAULT_CONFIG_PATH,
) -> dict[str, Any]:
    if not config_path.is_file():
        return {"status": "not_configured"}
    try:
        runtime = load_config(config_path)
        if Path(runtime["data_dir"]).resolve() != data_dir.resolve():
            return {"status": "not_configured"}
        policy = runtime.get("home_control")
        if not isinstance(policy, dict) or policy.get("enabled") is not True:
            return {"status": "not_configured"}
        timezone = ZoneInfo(policy["timezone"])
        local_time = parse_evaluation_time(at, timezone)
        total = current_total_mastery_score(data_dir)
        access_state = load_access_state(access_state_path(data_dir))
        if access_state is None:
            baseline = total
        elif access_state["local_date"] == local_time.date().isoformat():
            baseline = float(access_state["day_start_mastery_score"])
        else:
            baseline = float(access_state["last_total_mastery_score"])
        delta = round(max(0.0, total - baseline), 2)
        threshold = float(policy["daily_mastery_threshold"])
        projection: dict[str, Any] = {
            "schema_version": "learning_access_dashboard.v1",
            "status": "configured",
            "daily_mastery_delta": delta,
            "daily_mastery_threshold": threshold,
            "remaining_points": round(max(0.0, threshold - delta), 2),
            "threshold_reached": delta >= threshold,
            "last_verified_state": "unknown",
            "last_verified_at": None,
            "last_control_status": "not_run",
        }
        state_file = control_state_path(data_dir)
        if state_file.is_file():
            control_state = load_json_object(state_file, "home control state")
            if control_state.get("schema_version") != CONTROL_STATE_SCHEMA_VERSION:
                raise ValidationError("unsupported home control state schema")
            if control_state.get("last_verified_state") in {"locked", "unlocked"}:
                projection["last_verified_state"] = control_state[
                    "last_verified_state"
                ]
                projection["last_verified_at"] = control_state.get(
                    "last_verified_at"
                )
            if isinstance(control_state.get("last_control_status"), str):
                projection["last_control_status"] = control_state[
                    "last_control_status"
                ]
        return projection
    except (KeyError, TypeError, ZoneInfoNotFoundError, ValidationError):
        return {"status": "unavailable", "reason_code": "state_invalid"}


def persist_control_state(
    data_dir: Path,
    decision: dict[str, Any],
    control: dict[str, Any],
) -> None:
    path = control_state_path(data_dir)
    previous: dict[str, Any] = {}
    if path.is_file():
        try:
            candidate = load_json_object(path, "home control state")
            if candidate.get("schema_version") == CONTROL_STATE_SCHEMA_VERSION:
                previous = candidate
        except ValidationError:
            previous = {}
    state = {
        "schema_version": CONTROL_STATE_SCHEMA_VERSION,
        "last_verified_state": previous.get("last_verified_state", "unknown"),
        "last_verified_at": previous.get("last_verified_at"),
        "last_control_status": str(control.get("status", "unknown")),
        "last_control_at": decision["evaluated_at"],
        "last_decision_id": decision["decision_id"],
    }
    if control.get("status") == "verified":
        state["last_verified_state"] = decision["desired_state"]
        state["last_verified_at"] = decision["evaluated_at"]
    atomic_write_json(path, state)


def load_json_object(path: Path, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"{label} is not valid JSON: {path}") from exc
    if not isinstance(payload, dict):
        raise ValidationError(f"{label} must be a JSON object")
    return payload


def validate_decision_for_policy(
    decision: dict[str, Any], policy: dict[str, Any]
) -> list[dict[str, Any]]:
    if decision.get("schema_version") != DECISION_SCHEMA_VERSION:
        raise ValidationError("unsupported learning access decision schema")
    services = decision.get("services")
    if not isinstance(services, list):
        raise ValidationError("learning access decision services must be a list")
    configured = {
        service["service_key"]: service
        for service in policy["services"]
    }
    supplied_service_keys = {
        service.get("service_key")
        for service in services
        if isinstance(service, dict)
    }
    unknown = sorted(
        service_key
        for service_key in supplied_service_keys
        if isinstance(service_key, str) and service_key not in configured
    )
    if unknown:
        raise ValidationError(
            f"decision service outside configured allowlist: {', '.join(unknown)}"
        )
    if supplied_service_keys != set(configured):
        raise ValidationError("decision must include every configured home-control service")
    validated: list[dict[str, Any]] = []
    for service in services:
        if not isinstance(service, dict):
            raise ValidationError("decision service must be an object")
        expected = configured.get(service.get("service_key"))
        if expected is None:
            raise ValidationError("decision service outside configured allowlist")
        if (
            service.get("scope") != "whole_lan"
            or service.get("ikuai_rule_id") != expected["ikuai_rule_id"]
        ):
            raise ValidationError(
                f"decision service does not match config: {expected['service_key']}"
            )
        if service.get("desired_access") not in {"allowed", "blocked"}:
            raise ValidationError("decision desired_access must be allowed or blocked")
        validated.append(service)
    return validated


def reconcile_fake_decision(
    policy: dict[str, Any], decision: dict[str, Any], state_path: Path
) -> dict[str, Any]:
    services = validate_decision_for_policy(decision, policy)
    state = load_json_object(state_path, "fake home-control state")
    if state.get("schema_version") != FAKE_STATE_SCHEMA_VERSION:
        raise ValidationError("unsupported fake home-control state schema")
    rules = state.get("rules")
    if not isinstance(rules, dict):
        raise ValidationError("fake home-control state rules must be an object")
    for service in services:
        rule_id = service["ikuai_rule_id"]
        if not isinstance(rules.get(rule_id), bool):
            raise ValidationError(f"fake home-control state missing rule: {rule_id}")

    changed_rule_ids: list[str] = []
    updated_rules = dict(rules)
    for service in services:
        rule_id = service["ikuai_rule_id"]
        desired_enabled = service["desired_access"] == "blocked"
        if updated_rules[rule_id] != desired_enabled:
            updated_rules[rule_id] = desired_enabled
            changed_rule_ids.append(rule_id)
    updated_state = {
        "schema_version": FAKE_STATE_SCHEMA_VERSION,
        "rules": updated_rules,
    }
    if changed_rule_ids:
        atomic_write_json(state_path, updated_state)
    verified_state = load_json_object(state_path, "fake home-control state")
    if verified_state != updated_state:
        raise ValidationError("fake home-control state verification failed")
    return {
        "schema_version": RESULT_SCHEMA_VERSION,
        "decision_id": decision.get("decision_id"),
        "adapter": "fake",
        "status": "verified",
        "changed_rule_ids": changed_rule_ids,
        "reused": not changed_rule_ids,
        "verified_rules": {
            service["ikuai_rule_id"]: updated_rules[service["ikuai_rule_id"]]
            for service in services
        },
    }


def reconcile_fake(
    config_path: Path, decision_path: Path, state_path: Path
) -> dict[str, Any]:
    _, policy = load_runtime_policy(config_path)
    decision = load_json_object(decision_path, "learning access decision")
    return reconcile_fake_decision(policy, decision, state_path)


def plan(config_path: Path, at: str) -> dict[str, Any]:
    decision = evaluate(config_path, at, persist_state=False)
    return {
        "schema_version": PLAN_SCHEMA_VERSION,
        "decision": decision,
        "control_plan": plan_ikuai_decision(config_path, decision),
    }


def refresh(
    config_path: Path,
    at: str,
    trigger: str,
    adapter: str,
    state_path: Path | None,
    awarded_points: float = 0.0,
) -> dict[str, Any]:
    data_dir, policy = load_runtime_policy(config_path)
    if awarded_points < 0:
        raise ValidationError("--awarded-points must be non-negative")
    if trigger != "grading" and awarded_points:
        raise ValidationError("--awarded-points is valid only for grading")
    access_path = access_state_path(data_dir)
    if trigger == "grading" and not access_path.exists():
        timezone = ZoneInfo(policy["timezone"])
        evaluation_time = parse_evaluation_time(at, timezone)
        total = current_total_mastery_score(data_dir)
        baseline = round(max(0.0, total - awarded_points), 2)
        atomic_write_json(
            access_path,
            {
                "schema_version": ACCESS_STATE_SCHEMA_VERSION,
                "local_date": evaluation_time.date().isoformat(),
                "day_start_mastery_score": baseline,
                "last_total_mastery_score": baseline,
                "updated_at": evaluation_time.isoformat(),
            },
        )
    decision = evaluate(config_path, at)
    if trigger == "grading" and decision["desired_state"] != "unlocked":
        control = {
            "schema_version": RESULT_SCHEMA_VERSION,
            "decision_id": decision["decision_id"],
            "adapter": "ikuai_local_api" if adapter == "ikuai" else "fake",
            "status": "skipped",
            "reason_code": "unlock_only_threshold_not_reached",
            "changed_rule_ids": [],
            "reused": True,
        }
    elif adapter == "fake":
        if state_path is None:
            raise ValidationError("--state-file is required for the fake adapter")
        control = reconcile_fake_decision(policy, decision, state_path)
    else:
        control = reconcile_ikuai_decision(config_path, decision)
    notifier = policy.get("notifier")
    if isinstance(notifier, dict):
        if control.get("status") != "verified":
            control["notification"] = {
                "schema_version": "dlna_notice_result.v1",
                "status": "skipped",
                "reason_code": "control_not_verified",
            }
        elif not control.get("changed_rule_ids"):
            control["notification"] = {
                "schema_version": "dlna_notice_result.v1",
                "status": "skipped",
                "reason_code": "no_access_transition",
            }
        else:
            if decision["desired_state"] == "unlocked":
                message = (
                    f"今日新增掌握分 {decision['daily_mastery_delta']:g}，"
                    "已达到目标，B站和游戏网络已开放。"
                )
            else:
                message = (
                    f"今日还差 {decision['remaining_points']:g} 分解锁，"
                    "先完成新的订正挑战。"
                )
            try:
                control["notification"] = notify_dlna(
                    notifier["host"],
                    decision["desired_state"],
                    notifier["display_seconds"],
                    message,
                    os.environ.get("PETER_ZHOU_DLNA_DESCRIPTION_URL"),
                )
            except ValidationError as exc:
                control["notification"] = {
                    "schema_version": "dlna_notice_result.v1",
                    "status": "failed",
                    "reason_code": "dlna_notice_error",
                    "message": str(exc),
                }
    persist_control_state(data_dir, decision, control)
    return {
        "schema_version": REFRESH_SCHEMA_VERSION,
        "trigger": trigger,
        "decision": decision,
        "control": control,
    }


def refresh_after_grading(
    data_dir: Path,
    at: str,
    awarded_points: float,
    config_path: Path = DEFAULT_CONFIG_PATH,
) -> dict[str, Any]:
    if not config_path.is_file():
        return {"status": "not_configured"}
    try:
        runtime = load_config(config_path)
        if Path(runtime["data_dir"]).resolve() != data_dir.resolve():
            return {"status": "skipped", "reason_code": "runtime_data_dir_mismatch"}
        policy = runtime.get("home_control")
        if not isinstance(policy, dict) or policy.get("enabled") is not True:
            return {"status": "not_configured"}
        router = policy.get("router")
        if not isinstance(router, dict) or not router.get("rule_bindings"):
            return {"status": "not_ready", "reason_code": "router_binding_missing"}
        return refresh(
            config_path,
            at,
            "grading",
            "ikuai",
            None,
            awarded_points,
        )
    except (OSError, TimeoutError, ValidationError) as exc:
        return {
            "status": "failed",
            "reason_code": "home_control_error",
            "message": str(exc),
        }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate Peter Zhou learning access.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    evaluate_parser = subparsers.add_parser(
        "evaluate", help="derive the desired home access state"
    )
    evaluate_parser.add_argument("--config", type=Path, required=True)
    evaluate_parser.add_argument("--at", required=True)
    evaluate_parser.add_argument("--json", action="store_true")
    plan_parser = subparsers.add_parser(
        "plan", help="derive policy and preflight every iKuai rule without writing"
    )
    plan_parser.add_argument("--config", type=Path, required=True)
    plan_parser.add_argument("--at", required=True)
    plan_parser.add_argument("--json", action="store_true")
    reconcile_parser = subparsers.add_parser(
        "reconcile", help="apply and verify an allowlisted home access decision"
    )
    reconcile_parser.add_argument("--config", type=Path, required=True)
    reconcile_parser.add_argument("--decision", type=Path, required=True)
    reconcile_parser.add_argument("--adapter", choices=("fake",), required=True)
    reconcile_parser.add_argument("--state-file", type=Path, required=True)
    reconcile_parser.add_argument("--json", action="store_true")
    refresh_parser = subparsers.add_parser(
        "refresh", help="evaluate and apply the trigger-specific home access policy"
    )
    refresh_parser.add_argument("--config", type=Path, required=True)
    refresh_parser.add_argument("--at", required=True)
    refresh_parser.add_argument("--trigger", choices=("keyword",), required=True)
    refresh_parser.add_argument("--adapter", choices=("fake", "ikuai"), required=True)
    refresh_parser.add_argument("--state-file", type=Path)
    refresh_parser.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "evaluate":
            payload = evaluate(args.config, args.at)
        elif args.command == "plan":
            payload = plan(args.config, args.at)
        elif args.command == "reconcile":
            payload = reconcile_fake(args.config, args.decision, args.state_file)
        elif args.command == "refresh":
            payload = refresh(
                args.config,
                args.at,
                args.trigger,
                args.adapter,
                args.state_file,
                0.0,
            )
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"learning-access: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
