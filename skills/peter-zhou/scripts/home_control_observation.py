#!/usr/bin/env python3
"""Compile reviewed home-control traffic observations without authoring rules."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import sys
from typing import Any

from json_store import atomic_write_json
from runtime_config import load_config
from validate_record import ValidationError


BATCH_SCHEMA_VERSION = "home_control_observation_batch.v1"
REPORT_SCHEMA_VERSION = "home_control_observation_report.v1"
LOG_KINDS = {
    "application_log",
    "behavior_log",
    "connection_log",
    "dns_log",
    "url_log",
}
PROTOCOLS = {"tcp", "udp"}
IDENTIFIER_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
EVENT_FIELDS = {
    "event_id",
    "timestamp",
    "log_kind",
    "domain",
    "application",
    "destination_ip",
    "destination_port",
    "protocol",
}


def load_json_object(path: Path, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"{label} is not valid JSON: {path}") from exc
    if not isinstance(payload, dict):
        raise ValidationError(f"{label} must be a JSON object")
    return payload


def parse_timestamp(raw: Any, label: str) -> datetime:
    if not isinstance(raw, str):
        raise ValidationError(f"{label} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(f"{label} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValidationError(f"{label} must include a UTC offset")
    return parsed


def validate_identifier(raw: Any, label: str) -> str:
    if not isinstance(raw, str) or not IDENTIFIER_RE.fullmatch(raw):
        raise ValidationError(f"{label} must be a stable lowercase identifier")
    return raw


def validate_event(
    raw: Any,
    *,
    batch_id: str,
    started_at: datetime,
    ended_at: datetime,
) -> list[tuple[str, str, str]]:
    if not isinstance(raw, dict):
        raise ValidationError("observation event must be an object")
    unsupported_fields = sorted(set(raw) - EVENT_FIELDS)
    if unsupported_fields:
        raise ValidationError(
            "unsupported observation event fields: "
            + ", ".join(unsupported_fields)
        )
    event_id = validate_identifier(raw.get("event_id"), "event_id")
    timestamp = parse_timestamp(raw.get("timestamp"), f"{batch_id}:{event_id} timestamp")
    if timestamp < started_at or timestamp > ended_at:
        raise ValidationError(
            f"observation event outside reproduction window: {batch_id}:{event_id}"
        )
    log_kind = raw.get("log_kind")
    if log_kind not in LOG_KINDS:
        raise ValidationError(f"unsupported log_kind: {batch_id}:{event_id}")

    event_ref = f"{batch_id}:{event_id}"
    targets: list[tuple[str, str, str]] = []
    domain = raw.get("domain")
    if domain is not None:
        if not isinstance(domain, str) or not domain.strip():
            raise ValidationError(f"domain must be non-empty: {event_ref}")
        normalized_domain = domain.strip().lower().rstrip(".")
        if "/" in normalized_domain or " " in normalized_domain:
            raise ValidationError(f"domain must not contain a path: {event_ref}")
        targets.append(("domain", normalized_domain, event_ref))

    application = raw.get("application")
    if application is not None:
        if not isinstance(application, str) or not application.strip():
            raise ValidationError(f"application must be non-empty: {event_ref}")
        targets.append(("application", application.strip(), event_ref))

    destination_ip = raw.get("destination_ip")
    destination_port = raw.get("destination_port")
    protocol = raw.get("protocol")
    endpoint_fields = (destination_ip, destination_port, protocol)
    if any(value is not None for value in endpoint_fields):
        if not all(value is not None for value in endpoint_fields):
            raise ValidationError(
                f"destination_ip, destination_port, and protocol must be supplied together: {event_ref}"
            )
        try:
            normalized_ip = str(ipaddress.ip_address(destination_ip))
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"invalid destination_ip: {event_ref}") from exc
        if (
            not isinstance(destination_port, int)
            or isinstance(destination_port, bool)
            or not 1 <= destination_port <= 65535
        ):
            raise ValidationError(f"invalid destination_port: {event_ref}")
        if protocol not in PROTOCOLS:
            raise ValidationError(f"protocol must be tcp or udp: {event_ref}")
        targets.append(
            (
                "endpoint",
                f"{normalized_ip}:{destination_port}/{protocol}",
                event_ref,
            )
        )

    if not targets:
        raise ValidationError(f"observation event has no direct target: {event_ref}")
    return targets


def validate_batch(
    path: Path, configured_services: set[str]
) -> tuple[str, str, list[tuple[str, str, str]], dict[str, Any]]:
    payload = load_json_object(path, "observation batch")
    if payload.get("schema_version") != BATCH_SCHEMA_VERSION:
        raise ValidationError(f"unsupported observation batch schema: {path.name}")
    batch_id = validate_identifier(payload.get("batch_id"), "batch_id")
    service_key = validate_identifier(payload.get("service_key"), "service_key")
    if service_key not in configured_services:
        raise ValidationError(
            f"observation service is not configured: {service_key}"
        )
    window = payload.get("window")
    if not isinstance(window, dict):
        raise ValidationError(f"observation window must be an object: {batch_id}")
    started_at = parse_timestamp(window.get("started_at"), f"{batch_id} started_at")
    ended_at = parse_timestamp(window.get("ended_at"), f"{batch_id} ended_at")
    if ended_at <= started_at:
        raise ValidationError(f"observation window must have positive duration: {batch_id}")
    capture_context = payload.get("capture_context")
    if not isinstance(capture_context, dict):
        raise ValidationError(f"capture_context must be an object: {batch_id}")
    mode = capture_context.get("mode")
    if mode not in {"baseline", "controlled_reproduction"}:
        raise ValidationError(
            f"capture_context mode must be baseline or controlled_reproduction: {batch_id}"
        )
    normalized_context = {"mode": mode}
    for key in ("comparison_group", "source_label", "action"):
        value = capture_context.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValidationError(
                f"capture_context {key} must be non-empty: {batch_id}"
            )
        normalized_context[key] = value.strip()
    events = payload.get("events")
    if not isinstance(events, list) or not events:
        raise ValidationError(f"observation events must be a non-empty list: {batch_id}")
    targets: list[tuple[str, str, str]] = []
    seen_event_ids: set[str] = set()
    for event in events:
        if isinstance(event, dict):
            event_id = event.get("event_id")
            if isinstance(event_id, str) and event_id in seen_event_ids:
                raise ValidationError(f"duplicate event_id: {batch_id}:{event_id}")
            if isinstance(event_id, str):
                seen_event_ids.add(event_id)
        targets.extend(
            validate_event(
                event,
                batch_id=batch_id,
                started_at=started_at,
                ended_at=ended_at,
            )
        )
    return (
        batch_id,
        service_key,
        targets,
        {
            "batch_id": batch_id,
            "service_key": service_key,
            "started_at": started_at.isoformat(),
            "ended_at": ended_at.isoformat(),
            "capture_context": normalized_context,
            "event_count": len(events),
        },
    )


def aggregate_targets(
    rows: list[tuple[str, str, str]]
) -> list[dict[str, Any]]:
    aggregated: dict[tuple[str, str], list[str]] = {}
    order: list[tuple[str, str]] = []
    for target_type, value, event_ref in rows:
        key = (target_type, value)
        if key not in aggregated:
            aggregated[key] = []
            order.append(key)
        if event_ref not in aggregated[key]:
            aggregated[key].append(event_ref)
    return [
        {
            "classification": "observed",
            "target_type": target_type,
            "value": value,
            "event_refs": aggregated[(target_type, value)],
        }
        for target_type, value in order
    ]


def compile_report(
    config_path: Path,
    input_paths: list[Path],
    at: str,
) -> dict[str, Any]:
    config = load_config(config_path)
    policy = config.get("home_control")
    if not isinstance(policy, dict) or policy.get("enabled") is not True:
        raise ValidationError("home_control must be enabled")
    compiled_at = parse_timestamp(at, "--at")
    configured_services = {
        service["service_key"] for service in policy["services"]
    }
    reproduction_rows_by_service: dict[
        str, dict[str, list[tuple[str, str, str]]]
    ] = {
        service_key: {} for service_key in configured_services
    }
    baseline_targets_by_service: dict[str, dict[str, set[tuple[str, str]]]] = {
        service_key: {} for service_key in configured_services
    }
    source_batches: list[str] = []
    observation_windows: list[dict[str, Any]] = []
    seen_batches: set[str] = set()
    for input_path in input_paths:
        batch_id, service_key, rows, window_summary = validate_batch(
            input_path, configured_services
        )
        if batch_id in seen_batches:
            raise ValidationError(f"duplicate batch_id: {batch_id}")
        seen_batches.add(batch_id)
        source_batches.append(batch_id)
        observation_windows.append(window_summary)
        comparison_group = window_summary["capture_context"]["comparison_group"]
        if window_summary["capture_context"]["mode"] == "baseline":
            baseline_targets_by_service[service_key].setdefault(
                comparison_group, set()
            ).update((target_type, value) for target_type, value, _ in rows)
        else:
            reproduction_rows_by_service[service_key].setdefault(
                comparison_group, []
            ).extend(rows)

    services: list[dict[str, Any]] = []
    all_ready = True
    for configured in policy["services"]:
        service_key = configured["service_key"]
        reproduction_groups = reproduction_rows_by_service[service_key]
        reproduction_rows = [
            row for rows in reproduction_groups.values() for row in rows
        ]
        candidate_rows: list[tuple[str, str, str]] = []
        background_rows: list[tuple[str, str, str]] = []
        for comparison_group, rows in reproduction_groups.items():
            matching_baseline_targets = baseline_targets_by_service[
                service_key
            ].get(comparison_group, set())
            candidate_rows.extend(
                row
                for row in rows
                if (row[0], row[1]) not in matching_baseline_targets
            )
            background_rows.extend(
                row
                for row in rows
                if (row[0], row[1]) in matching_baseline_targets
            )
        targets = aggregate_targets(candidate_rows)
        background_targets = aggregate_targets(background_rows)
        for target in background_targets:
            target["excluded_reason"] = "also_seen_in_matching_baseline"
        target_types = {target["target_type"] for target in targets}
        gaps: list[dict[str, str]] = []
        if (
            set(reproduction_groups)
            - set(baseline_targets_by_service[service_key])
        ):
            gaps.append(
                {
                    "classification": "unknown",
                    "target_type": "baseline_window",
                    "reason": "no matching baseline observation window",
                }
            )
        if not target_types.intersection({"domain", "application"}):
            gaps.append(
                {
                    "classification": "unknown",
                    "target_type": "service_identity",
                    "reason": "no observed domain or application signature",
                }
            )
        if "endpoint" not in target_types:
            gaps.append(
                {
                    "classification": "unknown",
                    "target_type": "connection_endpoint",
                    "reason": "no observed destination IP, port, and protocol",
                }
            )
        if gaps:
            all_ready = False
        services.append(
            {
                "service_key": service_key,
                "scope": "whole_lan",
                "observed_event_count": len(
                    {
                        event_ref
                        for _, _, event_ref in reproduction_rows
                    }
                ),
                "targets": targets,
                "also_seen_in_baseline": background_targets,
                "gaps": gaps,
            }
        )

    report_material = {
        "source_batches": source_batches,
        "observation_windows": observation_windows,
        "services": services,
    }
    report_id = hashlib.sha256(
        json.dumps(report_material, ensure_ascii=False, sort_keys=True).encode(
            "utf-8"
        )
    ).hexdigest()[:16]
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_id": report_id,
        "compiled_at": compiled_at.isoformat(),
        "status": (
            "ready_for_human_review" if all_ready else "needs_more_observation"
        ),
        "rule_write_allowed": False,
        "source_batches": source_batches,
        "observation_windows": observation_windows,
        "services": services,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compile reviewed iKuai traffic observations."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    compile_parser = subparsers.add_parser(
        "compile", help="validate observations and write a review report"
    )
    compile_parser.add_argument("--config", type=Path, required=True)
    compile_parser.add_argument(
        "--input", type=Path, action="append", required=True
    )
    compile_parser.add_argument("--at", required=True)
    compile_parser.add_argument("--output", type=Path, required=True)
    compile_parser.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command != "compile":
            raise ValidationError(f"unsupported command: {args.command}")
        payload = compile_report(args.config, args.input, args.at)
        atomic_write_json(args.output, payload)
    except ValidationError as exc:
        print(f"home-control-observation: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
