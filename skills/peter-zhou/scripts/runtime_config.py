#!/usr/bin/env python3
"""Initialize and use the private Peter Zhou runtime configuration."""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

from json_store import atomic_write_json, load_store
from source_queue import prepare_sources
from validate_record import ValidationError, validate_source_document


SCHEMA_VERSION = "peter_zhou_runtime_config.v1"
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
            raise ValidationError("SSH identity file not found")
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
        return build_config(source_dir, data_dir)

    required = ("ssh_target", "remote_directory", "cache_directory")
    if any(not isinstance(source.get(field), str) or not source[field] for field in required):
        raise ValidationError("windows_ssh source fields must be non-empty strings")
    cache_dir = normalized_path(Path(source["cache_directory"]))
    identity_file = source.get("identity_file")
    if identity_file is not None:
        if not isinstance(identity_file, str) or not identity_file:
            raise ValidationError("windows_ssh identity_file must be a non-empty string")
        identity_file = normalized_path(Path(identity_file))
        if not identity_file.is_file():
            raise ValidationError("SSH identity file not found")
    return build_ssh_config(
        ssh_target=source["ssh_target"],
        remote_dir=source["remote_directory"],
        cache_dir=cache_dir,
        data_dir=data_dir,
        identity_file=identity_file,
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
