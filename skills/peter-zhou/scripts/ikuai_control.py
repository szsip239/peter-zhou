#!/usr/bin/env python3
"""Operate the allowlisted Peter Zhou iKuai adapter through the local JSON API."""

from __future__ import annotations

import argparse
import base64
from http.cookiejar import CookieJar
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener

from runtime_config import load_config
from validate_record import ValidationError


PROBE_SCHEMA_VERSION = "ikuai_probe.v1"
STATUS_SCHEMA_VERSION = "ikuai_status.v1"
RESULT_SCHEMA_VERSION = "home_control_result.v1"
PLAN_SCHEMA_VERSION = "ikuai_plan.v1"


def load_router_config(config_path: Path) -> dict[str, Any]:
    runtime = load_config(config_path)
    home_control = runtime.get("home_control")
    if not isinstance(home_control, dict) or home_control.get("enabled") is not True:
        raise ValidationError("home_control must be enabled")
    router = home_control.get("router")
    if not isinstance(router, dict) or router.get("type") != "ikuai_local_api":
        raise ValidationError("home_control router must use ikuai_local_api")
    return router


def load_password(router: dict[str, Any]) -> str:
    credential = router.get("credential")
    if not isinstance(credential, dict) or credential.get("type") != "environment":
        raise ValidationError("unsupported iKuai credential source")
    name = credential.get("name")
    if not isinstance(name, str):
        raise ValidationError("iKuai credential environment name is missing")
    password = os.environ.get(name)
    if not password:
        raise ValidationError(f"iKuai credential environment variable is not set: {name}")
    return password


class IKuaiLocalAPI:
    def __init__(self, base_url: str, timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json;charset=utf-8",
                "User-Agent": "Peter-Zhou-iKuai-Adapter/1",
            },
            method="POST",
        )
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
        except HTTPError as exc:
            raise ValidationError(f"iKuai API returned HTTP {exc.code}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise ValidationError("iKuai API is unreachable") from exc
        try:
            decoded = json.loads(body)
        except json.JSONDecodeError as exc:
            raise ValidationError("iKuai API returned invalid JSON") from exc
        if not isinstance(decoded, dict):
            raise ValidationError("iKuai API response must be a JSON object")
        return decoded

    def login(self, username: str, password: str) -> None:
        password_md5 = hashlib.md5(
            password.encode("utf-8"), usedforsecurity=False
        ).hexdigest()
        encoded_pass = base64.b64encode(
            f"salt_11{password}".encode("utf-8")
        ).decode("ascii")
        response = self.post(
            "/Action/login",
            {
                "username": username,
                "passwd": password_md5,
                "pass": encoded_pass,
                "remember_password": "",
            },
        )
        if response.get("Result") != 10000 and response.get("code") != 0:
            raise ValidationError("iKuai Web API authentication failed")

    def call(
        self, func_name: str, action: str, param: dict[str, Any]
    ) -> dict[str, Any]:
        response = self.post(
            "/Action/call",
            {
                "func_name": func_name,
                "action": action,
                "param": param,
            },
        )
        success = response.get("ErrMsg") == "Success" or response.get("code") == 0
        if not success:
            raise ValidationError("iKuai Web API call failed")
        data = response.get("Data", response.get("results", {}))
        if not isinstance(data, dict):
            raise ValidationError("iKuai Web API data must be an object")
        return data


def probe(config_path: Path) -> dict[str, Any]:
    router = load_router_config(config_path)
    password = load_password(router)
    client = IKuaiLocalAPI(router["base_url"])
    client.login(router["username"], password)
    system = client.call("homepage", "show", {"TYPE": "sysstat"})
    sysstat = system.get("sysstat")
    if not isinstance(sysstat, dict):
        raise ValidationError("iKuai homepage response is missing sysstat")
    verinfo = sysstat.get("verinfo")
    if not isinstance(verinfo, dict) or not isinstance(verinfo.get("verstring"), str):
        raise ValidationError("iKuai homepage response is missing firmware version")
    return {
        "schema_version": PROBE_SCHEMA_VERSION,
        "status": "ready",
        "adapter": "ikuai_local_api",
        "firmware_version": verinfo["verstring"],
        "authentication": "session_cookie",
        "rule_write_allowed": False,
    }


def status(config_path: Path) -> dict[str, Any]:
    router = load_router_config(config_path)
    client = IKuaiLocalAPI(router["base_url"])
    client.login(router["username"], load_password(router))
    audit_data = client.call("audit", "show", {})
    audit_rows = audit_data.get("data")
    if not isinstance(audit_rows, list) or not audit_rows or not isinstance(
        audit_rows[0], dict
    ):
        raise ValidationError("iKuai audit response is missing configuration")
    audit = audit_rows[0]
    rule_counts: dict[str, int] = {}
    for func_name in ("acl", "domain_blacklist", "acl_l7", "mac_app"):
        result = client.call(
            func_name,
            "show",
            {"TYPE": "total,data", "limit": "0,100"},
        )
        rows = result.get("data")
        if not isinstance(rows, list):
            raise ValidationError(f"iKuai {func_name} response is missing data")
        total = result.get("total")
        rule_counts[func_name] = total if isinstance(total, int) else len(rows)
    return {
        "schema_version": STATUS_SCHEMA_VERSION,
        "status": "ready",
        "adapter": "ikuai_local_api",
        "audit": {
            "url_record_enabled": bool(audit.get("open_url_record")),
            "application_record_enabled": bool(audit.get("open_appid_record")),
            "im_record_enabled": bool(audit.get("open_im_record")),
            "terminal_record_enabled": bool(audit.get("open_terminal_record")),
        },
        "rule_counts": rule_counts,
        "rule_write_allowed": False,
    }


def desired_rule_states(
    policy: dict[str, Any], decision: dict[str, Any]
) -> dict[str, bool]:
    supplied = decision.get("services")
    if not isinstance(supplied, list):
        raise ValidationError("learning access decision services must be a list")
    expected_by_key = {
        service["service_key"]: service for service in policy["services"]
    }
    if {
        item.get("service_key") for item in supplied if isinstance(item, dict)
    } != set(expected_by_key):
        raise ValidationError("learning access decision must match configured services")
    desired: dict[str, bool] = {}
    for item in supplied:
        if not isinstance(item, dict):
            raise ValidationError("learning access decision service must be an object")
        expected = expected_by_key.get(item.get("service_key"))
        if (
            expected is None
            or item.get("scope") != "whole_lan"
            or item.get("ikuai_rule_id") != expected["ikuai_rule_id"]
        ):
            raise ValidationError("learning access decision service does not match config")
        access = item.get("desired_access")
        if access not in {"allowed", "blocked"}:
            raise ValidationError("desired_access must be allowed or blocked")
        rule_id = expected["ikuai_rule_id"]
        enabled = access == "blocked"
        if rule_id in desired and desired[rule_id] != enabled:
            raise ValidationError("services sharing one iKuai rule must agree on access")
        desired[rule_id] = enabled
    return desired


def parse_enabled(value: Any) -> bool:
    if value in {True, 1, "1", "yes", "on", "enable", "enabled"}:
        return True
    if value in {False, 0, "0", "no", "off", "disable", "disabled"}:
        return False
    raise ValidationError("iKuai rule response has an unknown enabled state")


def read_bound_rule(
    client: IKuaiLocalAPI, binding: dict[str, Any]
) -> tuple[int, bool]:
    data = client.call(
        binding["func_name"],
        "show",
        {"TYPE": "total,data", "limit": "0,100"},
    )
    rows = data.get("data")
    if not isinstance(rows, list):
        raise ValidationError("iKuai rule response is missing data")
    matches = [
        row
        for row in rows
        if isinstance(row, dict) and row.get("tagname") == binding["tag_name"]
    ]
    if len(matches) != 1:
        raise ValidationError(
            f"iKuai rule binding must match exactly one rule: {binding['rule_id']}"
        )
    row_id = matches[0].get("id")
    if not isinstance(row_id, int) or isinstance(row_id, bool):
        raise ValidationError("iKuai rule response is missing numeric id")
    return row_id, parse_enabled(matches[0].get("enabled"))


def preflight_reconcile(
    client: IKuaiLocalAPI,
    bindings_by_id: dict[str, dict[str, Any]],
    desired: dict[str, bool],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    operations: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    for rule_id in sorted(desired):
        binding = bindings_by_id[rule_id]
        try:
            row_id, current_enabled = read_bound_rule(client, binding)
        except ValidationError:
            failures.append(
                {
                    "phase": "preflight",
                    "rule_id": rule_id,
                    "code": "rule_binding_unavailable",
                }
            )
            continue
        desired_enabled = desired[rule_id]
        operations.append(
            {
                "rule_id": rule_id,
                "binding": binding,
                "row_id": row_id,
                "current_enabled": current_enabled,
                "desired_enabled": desired_enabled,
                "action": (
                    "none"
                    if current_enabled == desired_enabled
                    else ("up" if desired_enabled else "down")
                ),
            }
        )
    return operations, failures


def public_plan(
    decision: dict[str, Any],
    operations: list[dict[str, Any]],
    failures: list[dict[str, str]],
) -> dict[str, Any]:
    return {
        "schema_version": PLAN_SCHEMA_VERSION,
        "decision_id": decision.get("decision_id"),
        "status": "preflight_failed" if failures else "ready",
        "write_required": any(item["action"] != "none" for item in operations),
        "operations": [
            {
                "rule_id": item["rule_id"],
                "current_enabled": item["current_enabled"],
                "desired_enabled": item["desired_enabled"],
                "action": item["action"],
            }
            for item in operations
        ],
        "failures": failures,
    }


def rollback_operations(
    client: IKuaiLocalAPI,
    changed: list[dict[str, Any]],
) -> dict[str, Any]:
    restored: list[str] = []
    failures: list[dict[str, str]] = []
    for item in reversed(changed):
        try:
            client.call(
                item["binding"]["func_name"],
                "up" if item["current_enabled"] else "down",
                {"id": item["row_id"]},
            )
            _, restored_enabled = read_bound_rule(client, item["binding"])
            if restored_enabled != item["current_enabled"]:
                raise ValidationError("rollback verification failed")
            restored.append(item["rule_id"])
        except ValidationError:
            failures.append(
                {
                    "phase": "rollback",
                    "rule_id": item["rule_id"],
                    "code": "rollback_failed",
                }
            )
    return {
        "attempted": bool(changed),
        "restored_rule_ids": restored,
        "failures": failures,
    }


def prepare_decision(
    config_path: Path,
    decision: dict[str, Any],
) -> tuple[IKuaiLocalAPI, list[dict[str, Any]], list[dict[str, str]], dict[str, Any]]:
    runtime = load_config(config_path)
    policy = runtime.get("home_control")
    if not isinstance(policy, dict) or policy.get("enabled") is not True:
        raise ValidationError("home_control must be enabled")
    router = policy.get("router")
    if not isinstance(router, dict):
        raise ValidationError("home_control router is missing")
    bindings = router.get("rule_bindings")
    if not isinstance(bindings, list) or not bindings:
        raise ValidationError("home_control router rule_bindings are required")
    desired = desired_rule_states(policy, decision)
    bindings_by_id = {binding["rule_id"]: binding for binding in bindings}
    if set(bindings_by_id) != set(desired):
        raise ValidationError("iKuai rule bindings do not match the decision")

    client = IKuaiLocalAPI(router["base_url"])
    client.login(router["username"], load_password(router))
    operations, preflight_failures = preflight_reconcile(
        client, bindings_by_id, desired
    )
    plan = public_plan(decision, operations, preflight_failures)
    return client, operations, preflight_failures, plan


def plan_decision(config_path: Path, decision: dict[str, Any]) -> dict[str, Any]:
    _, _, _, plan = prepare_decision(config_path, decision)
    return plan


def reconcile_decision(config_path: Path, decision: dict[str, Any]) -> dict[str, Any]:
    client, operations, preflight_failures, plan = prepare_decision(
        config_path, decision
    )
    if preflight_failures:
        return {
            "schema_version": RESULT_SCHEMA_VERSION,
            "decision_id": decision.get("decision_id"),
            "adapter": "ikuai_local_api",
            "status": "preflight_failed",
            "changed_rule_ids": [],
            "reused": False,
            "verified_rules": {},
            "plan": plan,
            "failures": preflight_failures,
            "rollback": {"attempted": False, "restored_rule_ids": [], "failures": []},
        }

    attempted: list[dict[str, Any]] = []
    failure: dict[str, str] | None = None
    for item in operations:
        if item["action"] == "none":
            continue
        attempted.append(item)
        try:
            client.call(
                item["binding"]["func_name"],
                item["action"],
                {"id": item["row_id"]},
            )
        except ValidationError:
            failure = {
                "phase": "apply",
                "rule_id": item["rule_id"],
                "code": "rule_write_failed",
            }
            break

    verified: dict[str, bool] = {}
    if failure is None:
        for item in operations:
            try:
                _, verified_enabled = read_bound_rule(client, item["binding"])
                if verified_enabled != item["desired_enabled"]:
                    raise ValidationError("rule verification failed")
                verified[item["rule_id"]] = verified_enabled
            except ValidationError:
                failure = {
                    "phase": "verify",
                    "rule_id": item["rule_id"],
                    "code": "rule_verification_failed",
                }
                break

    if failure is not None:
        rollback = rollback_operations(client, attempted)
        restored = set(rollback["restored_rule_ids"])
        remaining_changed = [
            item["rule_id"] for item in attempted if item["rule_id"] not in restored
        ]
        return {
            "schema_version": RESULT_SCHEMA_VERSION,
            "decision_id": decision.get("decision_id"),
            "adapter": "ikuai_local_api",
            "status": "rolled_back" if not rollback["failures"] else "partial_failure",
            "changed_rule_ids": remaining_changed,
            "reused": False,
            "verified_rules": {},
            "plan": plan,
            "failures": [failure],
            "rollback": rollback,
        }

    changed_rule_ids = [item["rule_id"] for item in attempted]
    return {
        "schema_version": RESULT_SCHEMA_VERSION,
        "decision_id": decision.get("decision_id"),
        "adapter": "ikuai_local_api",
        "status": "verified",
        "changed_rule_ids": changed_rule_ids,
        "reused": not changed_rule_ids,
        "verified_rules": verified,
        "plan": plan,
        "failures": [],
        "rollback": {"attempted": False, "restored_rule_ids": [], "failures": []},
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Control iKuai through its local API")
    subparsers = parser.add_subparsers(dest="command", required=True)
    probe_parser = subparsers.add_parser(
        "probe", help="authenticate and read firmware status without changing rules"
    )
    probe_parser.add_argument("--config", type=Path, required=True)
    probe_parser.add_argument("--json", action="store_true")
    status_parser = subparsers.add_parser(
        "status", help="read audit flags and rule counts without returning rule contents"
    )
    status_parser.add_argument("--config", type=Path, required=True)
    status_parser.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "probe":
            payload = probe(args.config)
        elif args.command == "status":
            payload = status(args.config)
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"ikuai-control: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
