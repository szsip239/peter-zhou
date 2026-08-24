#!/usr/bin/env python3
"""Initialize and use the private Peter Zhou runtime configuration."""

from __future__ import annotations

import argparse
from collections import Counter
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from json_store import atomic_write_json, load_store
from source_queue import prepare_sources
from validate_record import ValidationError, validate_source_document


SCHEMA_VERSION = "peter_zhou_runtime_config.v1"
HOME_CONTROL_SCHEMA_VERSION = "peter_zhou_home_control_config.v1"
TV_DISPLAY_SCHEMA_VERSION = "peter_zhou_tv_display_config.v1"
DEFAULT_CONFIG_PATH = Path(
    os.environ.get("PETER_ZHOU_CONFIG", "~/.peter-zhou/config.json")
).expanduser()
DEFAULT_DATA_DIR = Path("~/.peter-zhou/data").expanduser()


def normalized_path(value: Path) -> Path:
    return value.expanduser().resolve()


def validate_paths(source_dir: Path, data_dir: Path, config_path: Path) -> None:
    if not source_dir.is_dir():
        raise ValidationError(f"source directory not found: {source_dir}")
    if data_dir == source_dir or source_dir in data_dir.parents:
        raise ValidationError("data directory must be outside the source directory")
    if config_path == source_dir or source_dir in config_path.parents:
        raise ValidationError("config file must be outside the source directory")


def build_config(source_dir: Path, data_dir: Path) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "data_dir": str(data_dir),
        "source": {
            "type": "local",
            "directory": str(source_dir),
        },
    }


def validate_home_control(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValidationError("runtime config home_control must be an object")
    if raw.get("schema_version") != HOME_CONTROL_SCHEMA_VERSION:
        raise ValidationError("unsupported home_control schema")
    if not isinstance(raw.get("enabled"), bool):
        raise ValidationError("home_control enabled must be a boolean")
    timezone = raw.get("timezone")
    if not isinstance(timezone, str) or not timezone:
        raise ValidationError("home_control timezone must be a non-empty string")
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValidationError("home_control timezone must be a valid IANA timezone") from exc
    threshold = raw.get("daily_mastery_threshold")
    if (
        not isinstance(threshold, (int, float))
        or isinstance(threshold, bool)
        or threshold <= 0
    ):
        raise ValidationError("home_control daily_mastery_threshold must be positive")
    services = raw.get("services")
    if not isinstance(services, list) or not services:
        raise ValidationError("home_control services must be a non-empty list")
    normalized_services: list[dict[str, str]] = []
    service_keys: set[str] = set()
    rule_ids: set[str] = set()
    for service in services:
        if not isinstance(service, dict):
            raise ValidationError("home_control service must be an object")
        service_key = service.get("service_key")
        if not isinstance(service_key, str) or not re.fullmatch(
            r"[a-z0-9]+(?:_[a-z0-9]+)*", service_key
        ):
            raise ValidationError("home_control service_key must be lowercase snake_case")
        if service_key in service_keys:
            raise ValidationError("home_control service_key must be unique")
        if service.get("scope") != "whole_lan":
            raise ValidationError("home_control service scope must be whole_lan")
        rule_id = service.get("ikuai_rule_id")
        if not isinstance(rule_id, str) or not re.fullmatch(
            r"PZ_[A-Z0-9]+(?:_[A-Z0-9]+)*", rule_id
        ):
            raise ValidationError("home_control ikuai_rule_id must use a PZ_ allowlist name")
        service_keys.add(service_key)
        rule_ids.add(rule_id)
        normalized_services.append(
            {
                "service_key": service_key,
                "scope": "whole_lan",
                "ikuai_rule_id": rule_id,
            }
        )
    normalized = {
        "schema_version": HOME_CONTROL_SCHEMA_VERSION,
        "enabled": raw["enabled"],
        "timezone": timezone,
        "daily_mastery_threshold": float(threshold),
        "services": normalized_services,
    }
    router = raw.get("router")
    if router is not None:
        if not isinstance(router, dict) or router.get("type") != "ikuai_local_api":
            raise ValidationError("home_control router type must be ikuai_local_api")
        base_url = router.get("base_url")
        if not isinstance(base_url, str):
            raise ValidationError("home_control router base_url must be an HTTP URL")
        parsed_url = urlparse(base_url)
        if (
            parsed_url.scheme not in {"http", "https"}
            or not parsed_url.hostname
            or parsed_url.username
            or parsed_url.password
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise ValidationError(
                "home_control router base_url must be an HTTP URL without credentials"
            )
        username = router.get("username")
        if (
            not isinstance(username, str)
            or not username
            or any(char in username for char in "\r\n")
        ):
            raise ValidationError("home_control router username must be single-line text")
        credential = router.get("credential")
        if (
            not isinstance(credential, dict)
            or credential.get("type") != "environment"
        ):
            raise ValidationError(
                "home_control router credential type must be environment"
            )
        credential_name = credential.get("name")
        if not isinstance(credential_name, str) or not re.fullmatch(
            r"[A-Z_][A-Z0-9_]*", credential_name
        ):
            raise ValidationError(
                "home_control router credential environment name is invalid"
            )
        normalized_router: dict[str, Any] = {
            "type": "ikuai_local_api",
            "base_url": base_url.rstrip("/"),
            "username": username,
            "credential": {
                "type": "environment",
                "name": credential_name,
            },
        }
        bindings = router.get("rule_bindings")
        if bindings is not None:
            if not isinstance(bindings, list) or not bindings:
                raise ValidationError("home_control router rule_bindings must be a non-empty list")
            normalized_bindings: list[dict[str, str]] = []
            bound_rule_ids: set[str] = set()
            for binding in bindings:
                if not isinstance(binding, dict):
                    raise ValidationError("home_control router rule binding must be an object")
                rule_id = binding.get("rule_id")
                if rule_id not in rule_ids or rule_id in bound_rule_ids:
                    raise ValidationError(
                        "home_control router rule binding must uniquely match a configured rule"
                    )
                if binding.get("func_name") != "acl_l7":
                    raise ValidationError(
                        "home_control router rule binding func_name must be acl_l7"
                    )
                tag_name = binding.get("tag_name")
                if (
                    not isinstance(tag_name, str)
                    or not tag_name.strip()
                    or len(tag_name) > 64
                    or any(char in tag_name for char in "\r\n")
                ):
                    raise ValidationError(
                        "home_control router rule binding tag_name is invalid"
                    )
                bound_rule_ids.add(rule_id)
                normalized_bindings.append(
                    {
                        "rule_id": rule_id,
                        "func_name": "acl_l7",
                        "tag_name": tag_name,
                    }
                )
            if bound_rule_ids != rule_ids:
                raise ValidationError(
                    "home_control router rule_bindings must cover every configured rule"
                )
            normalized_router["rule_bindings"] = normalized_bindings
        normalized["router"] = normalized_router
    notifier = raw.get("notifier")
    if notifier is not None:
        if not isinstance(notifier, dict) or notifier.get("type") != "dlna":
            raise ValidationError("home_control notifier type must be dlna")
        host = notifier.get("host")
        if not isinstance(host, str):
            raise ValidationError("home_control notifier host must be an IP address")
        try:
            parsed_host = ipaddress.ip_address(host)
        except ValueError as exc:
            raise ValidationError("home_control notifier host must be an IP address") from exc
        if not parsed_host.is_private:
            raise ValidationError("home_control notifier host must be a private IP address")
        display_seconds = notifier.get("display_seconds")
        if (
            not isinstance(display_seconds, int)
            or isinstance(display_seconds, bool)
            or not 1 <= display_seconds <= 30
        ):
            raise ValidationError(
                "home_control notifier display_seconds must be between 1 and 30"
            )
        normalized["notifier"] = {
            "type": "dlna",
            "host": str(parsed_host),
            "display_seconds": display_seconds,
        }
    return normalized


def validate_tv_display(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValidationError("runtime config tv_display must be an object")
    if raw.get("schema_version") != TV_DISPLAY_SCHEMA_VERSION:
        raise ValidationError("unsupported tv_display schema")
    if not isinstance(raw.get("enabled"), bool):
        raise ValidationError("tv_display enabled must be a boolean")
    adapter = raw.get("adapter")
    adapter_type = adapter.get("type") if isinstance(adapter, dict) else None
    if adapter_type not in {"android_tv_browser", "android_tv_native"}:
        raise ValidationError(
            "tv_display adapter type must be android_tv_browser or android_tv_native"
        )
    host = adapter.get("host")
    if not isinstance(host, str):
        raise ValidationError("tv_display adapter host must be an IP address")
    try:
        parsed_host = ipaddress.ip_address(host)
    except ValueError as exc:
        raise ValidationError("tv_display adapter host must be an IP address") from exc
    if not parsed_host.is_private:
        raise ValidationError("tv_display adapter host must be a private IP address")
    adb_port = adapter.get("adb_port")
    if (
        not isinstance(adb_port, int)
        or isinstance(adb_port, bool)
        or not 1 <= adb_port <= 65535
    ):
        raise ValidationError("tv_display adapter adb_port must be between 1 and 65535")
    session_seconds = raw.get("session_seconds")
    if (
        not isinstance(session_seconds, int)
        or isinstance(session_seconds, bool)
        or not 60 <= session_seconds <= 7200
    ):
        raise ValidationError("tv_display session_seconds must be between 60 and 7200")
    return {
        "schema_version": TV_DISPLAY_SCHEMA_VERSION,
        "enabled": raw["enabled"],
        "adapter": {
            "type": adapter_type,
            "host": str(parsed_host),
            "adb_port": adb_port,
        },
        "session_seconds": session_seconds,
    }


def include_optional_runtime_sections(
    config: dict[str, Any], raw: dict[str, Any]
) -> dict[str, Any]:
    normalized = dict(config)
    if "home_control" in raw:
        normalized["home_control"] = validate_home_control(raw["home_control"])
    if "tv_display" in raw:
        normalized["tv_display"] = validate_tv_display(raw["tv_display"])
    return normalized


def build_ssh_config(
    *,
    ssh_target: str,
    remote_dir: str,
    cache_dir: Path,
    data_dir: Path,
    identity_file: Path | None = None,
) -> dict[str, Any]:
    source: dict[str, Any] = {
        "type": "windows_ssh",
        "ssh_target": ssh_target,
        "remote_directory": remote_dir,
        "cache_directory": str(cache_dir),
    }
    if identity_file is not None:
        source["identity_file"] = str(identity_file)
    return {
        "schema_version": SCHEMA_VERSION,
        "data_dir": str(data_dir),
        "source": source,
    }


def initialize_config(
    *,
    config_path: Path,
    source_dir: Path,
    data_dir: Path,
    force: bool,
) -> dict[str, Any]:
    config_path = normalized_path(config_path)
    source_dir = normalized_path(source_dir)
    data_dir = normalized_path(data_dir)
    validate_paths(source_dir, data_dir, config_path)
    if config_path.exists() and not force:
        raise ValidationError(f"config already exists: {config_path}; pass --force to replace it")
    data_dir.mkdir(parents=True, exist_ok=True)
    config = build_config(source_dir, data_dir)
    atomic_write_json(config_path, config)
    config_path.chmod(0o600)
    return config


def initialize_ssh_config(
    *,
    config_path: Path,
    ssh_target: str,
    remote_dir: str,
    cache_dir: Path,
    data_dir: Path,
    force: bool,
    identity_file: Path | None = None,
) -> dict[str, Any]:
    config_path = normalized_path(config_path)
    cache_dir = normalized_path(cache_dir)
    data_dir = normalized_path(data_dir)
    if identity_file is not None:
        identity_file = normalized_path(identity_file)
        if not identity_file.is_file():
            raise ValidationError(f"SSH identity file not found: {identity_file}")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+@[A-Za-z0-9_.:-]+", ssh_target):
        raise ValidationError("ssh target must use user@host without shell characters")
    if not remote_dir or any(char in remote_dir for char in "\r\n"):
        raise ValidationError("remote directory must be a non-empty single-line path")
    if data_dir == cache_dir or cache_dir in data_dir.parents or data_dir in cache_dir.parents:
        raise ValidationError("data directory and source cache must not overlap")
    if config_path.exists() and not force:
        raise ValidationError(f"config already exists: {config_path}; pass --force to replace it")
    cache_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    config = build_ssh_config(
        ssh_target=ssh_target,
        remote_dir=remote_dir,
        cache_dir=cache_dir,
        data_dir=data_dir,
        identity_file=identity_file,
    )
    atomic_write_json(config_path, config)
    config_path.chmod(0o600)
    return config


def configure_home_control(
    *,
    config_path: Path,
    timezone: str,
    daily_mastery_threshold: float,
    service_specs: list[str],
    dlna_host: str,
    display_seconds: int,
    ikuai_url: str | None,
    ikuai_username: str | None,
    ikuai_password_env: str | None,
    ikuai_rule_binding_specs: list[str],
) -> dict[str, Any]:
    config_path = normalized_path(config_path)
    config = load_config(config_path)
    services = []
    for spec in service_specs:
        if "=" not in spec:
            raise ValidationError("--service must use service_key=PZ_RULE_ID")
        service_key, rule_id = spec.split("=", 1)
        services.append(
            {
                "service_key": service_key,
                "scope": "whole_lan",
                "ikuai_rule_id": rule_id,
            }
        )
    raw_home_control: dict[str, Any] = {
        "schema_version": HOME_CONTROL_SCHEMA_VERSION,
        "enabled": True,
        "timezone": timezone,
        "daily_mastery_threshold": daily_mastery_threshold,
        "services": services,
        "notifier": {
            "type": "dlna",
            "host": dlna_host,
            "display_seconds": display_seconds,
        },
    }
    router_values = (ikuai_url, ikuai_username, ikuai_password_env)
    if any(router_values):
        if not all(router_values):
            raise ValidationError(
                "--ikuai-url, --ikuai-username, and --ikuai-password-env "
                "must be provided together"
            )
        raw_home_control["router"] = {
            "type": "ikuai_local_api",
            "base_url": ikuai_url,
            "username": ikuai_username,
            "credential": {
                "type": "environment",
                "name": ikuai_password_env,
            },
        }
        bindings = []
        for spec in ikuai_rule_binding_specs:
            if "=" not in spec or ":" not in spec.split("=", 1)[1]:
                raise ValidationError(
                    "--ikuai-rule-binding must use PZ_RULE_ID=acl_l7:tag_name"
                )
            rule_id, target = spec.split("=", 1)
            func_name, tag_name = target.split(":", 1)
            bindings.append(
                {
                    "rule_id": rule_id,
                    "func_name": func_name,
                    "tag_name": tag_name,
                }
            )
        if bindings:
            raw_home_control["router"]["rule_bindings"] = bindings
    elif ikuai_rule_binding_specs:
        raise ValidationError("--ikuai-rule-binding requires iKuai connection settings")
    home_control = validate_home_control(raw_home_control)
    updated = {**config, "home_control": home_control}
    atomic_write_json(config_path, updated)
    config_path.chmod(0o600)
    return updated


def configure_tv_display(
    *,
    config_path: Path,
    host: str,
    adb_port: int,
    session_seconds: int,
    adapter: str = "browser",
) -> dict[str, Any]:
    config_path = normalized_path(config_path)
    config = load_config(config_path)
    tv_display = validate_tv_display(
        {
            "schema_version": TV_DISPLAY_SCHEMA_VERSION,
            "enabled": True,
            "adapter": {
                "type": (
                    "android_tv_native" if adapter == "native" else "android_tv_browser"
                ),
                "host": host,
                "adb_port": adb_port,
            },
            "session_seconds": session_seconds,
        }
    )
    updated = {**config, "tv_display": tv_display}
    atomic_write_json(config_path, updated)
    config_path.chmod(0o600)
    return updated


def load_config(config_path: Path) -> dict[str, Any]:
    resolved = normalized_path(config_path)
    if not resolved.is_file():
        raise ValidationError(
            f"runtime config not found: {resolved}; run runtime_config.py init first"
        )
    try:
        payload = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"runtime config is not valid JSON: {resolved}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        raise ValidationError(f"unsupported runtime config schema: {resolved}")
    source = payload.get("source")
    if not isinstance(source, dict) or source.get("type") not in {"local", "windows_ssh"}:
        raise ValidationError("runtime config source.type must be local or windows_ssh")
    if not isinstance(payload.get("data_dir"), str):
        raise ValidationError("runtime config data_dir must be a string")
    data_dir = normalized_path(Path(payload["data_dir"]))
    if source["type"] == "local":
        if not isinstance(source.get("directory"), str):
            raise ValidationError("runtime config source.directory must be a string")
        source_dir = normalized_path(Path(source["directory"]))
        validate_paths(source_dir, data_dir, resolved)
        return include_optional_runtime_sections(
            build_config(source_dir, data_dir),
            payload,
        )

    required = ("ssh_target", "remote_directory", "cache_directory")
    if any(not isinstance(source.get(field), str) or not source[field] for field in required):
        raise ValidationError("windows_ssh source fields must be non-empty strings")
    cache_dir = normalized_path(Path(source["cache_directory"]))
    identity_file = source.get("identity_file")
    if identity_file is not None:
        if not isinstance(identity_file, str) or not identity_file:
            raise ValidationError("windows_ssh source identity_file must be a non-empty string")
        identity_file = normalized_path(Path(identity_file))
        if not identity_file.is_file():
            raise ValidationError(f"SSH identity file not found: {identity_file}")
    return include_optional_runtime_sections(
        build_ssh_config(
            ssh_target=source["ssh_target"],
            remote_dir=source["remote_directory"],
            cache_dir=cache_dir,
            data_dir=data_dir,
            identity_file=identity_file,
        ),
        payload,
    )


def source_status_counts(data_dir: Path) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for record in load_store(data_dir / "source-documents.json"):
        validate_source_document(record)
        counts[str(record["status"])] += 1
    return dict(sorted(counts.items()))


def refresh_configured_source(
    config: dict[str, Any], *, retry_failed: bool, now: str
) -> dict[str, Any]:
    data_dir = Path(config["data_dir"])
    if config["source"]["type"] == "windows_ssh":
        from ssh_source_sync import refresh_remote_sources

        remote = refresh_remote_sources(
            ssh_target=config["source"]["ssh_target"],
            remote_dir=config["source"]["remote_directory"],
            cache_dir=Path(config["source"]["cache_directory"]),
            data_dir=data_dir,
            retry_failed=retry_failed,
            now=now,
            identity_file=(
                Path(config["source"]["identity_file"])
                if config["source"].get("identity_file")
                else None
            ),
        )
        remote["schema_version"] = "peter_zhou_source_refresh.v1"
        remote["source_type"] = "windows_ssh"
        return remote

    source_dir = Path(config["source"]["directory"])
    queue = prepare_sources(source_dir, data_dir, retry_failed=retry_failed, now=now)
    statuses = source_status_counts(data_dir)
    return {
        "schema_version": "peter_zhou_source_refresh.v1",
        "source_type": "local",
        "pending_intake_count": statuses.get("new", 0),
        "pending_review_count": statuses.get("processed", 0),
        "failed_source_count": statuses.get("failed", 0),
        "manifest_count": queue["manifest_count"],
        "manifest_paths": [item["manifest_path"] for item in queue["manifests"]],
        "queue": {
            "discovered": queue["discovered"],
            "pending": queue["pending"],
            "skipped": queue["skipped"],
            "failed": queue["failed"],
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage Peter Zhou local runtime paths.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init", help="create the private runtime configuration")
    init.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    init.add_argument("--source-dir", type=Path, required=True)
    init.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    init.add_argument("--force", action="store_true")
    init.add_argument("--json", action="store_true")

    init_ssh = subparsers.add_parser(
        "init-ssh", help="create private configuration for an optional Windows SSH source"
    )
    init_ssh.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    init_ssh.add_argument("--ssh-target", required=True)
    init_ssh.add_argument("--remote-dir", required=True)
    init_ssh.add_argument("--cache-dir", type=Path, required=True)
    init_ssh.add_argument("--identity-file", type=Path)
    init_ssh.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    init_ssh.add_argument("--force", action="store_true")
    init_ssh.add_argument("--json", action="store_true")

    show = subparsers.add_parser("show", help="show the resolved runtime configuration")
    show.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    show.add_argument("--json", action="store_true")

    refresh = subparsers.add_parser("refresh", help="scan the configured source directory")
    refresh.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    refresh.add_argument("--retry-failed", action="store_true")
    refresh.add_argument("--now", default="")
    refresh.add_argument("--json", action="store_true")
    home_control = subparsers.add_parser(
        "configure-home-control",
        help="configure optional learning-gated home network controls",
    )
    home_control.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    home_control.add_argument("--timezone", required=True)
    home_control.add_argument(
        "--daily-mastery-threshold", type=float, required=True
    )
    home_control.add_argument(
        "--service",
        action="append",
        required=True,
        help="whole-LAN service mapping in service_key=PZ_RULE_ID form",
    )
    home_control.add_argument("--dlna-host", required=True)
    home_control.add_argument("--display-seconds", type=int, default=10)
    home_control.add_argument("--ikuai-url")
    home_control.add_argument("--ikuai-username")
    home_control.add_argument("--ikuai-password-env")
    home_control.add_argument(
        "--ikuai-rule-binding",
        action="append",
        default=[],
        help="physical binding in PZ_RULE_ID=acl_l7:tag_name form",
    )
    home_control.add_argument("--json", action="store_true")
    tv_display = subparsers.add_parser(
        "configure-tv-display",
        help="configure an optional Android TV browser display target",
    )
    tv_display.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    tv_display.add_argument("--host", required=True)
    tv_display.add_argument("--adb-port", type=int, default=5555)
    tv_display.add_argument("--adapter", choices=("browser", "native"), default="browser")
    tv_display.add_argument("--session-seconds", type=int, default=1800)
    tv_display.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "init":
            payload = initialize_config(
                config_path=args.config,
                source_dir=args.source_dir,
                data_dir=args.data_dir,
                force=args.force,
            )
        elif args.command == "init-ssh":
            payload = initialize_ssh_config(
                config_path=args.config,
                ssh_target=args.ssh_target,
                remote_dir=args.remote_dir,
                cache_dir=args.cache_dir,
                data_dir=args.data_dir,
                force=args.force,
                identity_file=args.identity_file,
            )
        elif args.command == "show":
            payload = load_config(args.config)
        elif args.command == "refresh":
            payload = refresh_configured_source(
                load_config(args.config), retry_failed=args.retry_failed, now=args.now
            )
        elif args.command == "configure-home-control":
            payload = configure_home_control(
                config_path=args.config,
                timezone=args.timezone,
                daily_mastery_threshold=args.daily_mastery_threshold,
                service_specs=args.service,
                dlna_host=args.dlna_host,
                display_seconds=args.display_seconds,
                ikuai_url=args.ikuai_url,
                ikuai_username=args.ikuai_username,
                ikuai_password_env=args.ikuai_password_env,
                ikuai_rule_binding_specs=args.ikuai_rule_binding,
            )
        elif args.command == "configure-tv-display":
            payload = configure_tv_display(
                config_path=args.config,
                host=args.host,
                adb_port=args.adb_port,
                session_seconds=args.session_seconds,
                adapter=args.adapter,
            )
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"runtime-config: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
