#!/usr/bin/env python3
"""Refresh a local Peter Zhou source queue from an optional Windows SSH source."""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

from json_store import load_store
from source_queue import SUPPORTED_EXTENSIONS, prepare_sources
from validate_record import ValidationError, validate_source_document


ADAPTER_TIMEOUT_SECONDS = 90


def transport_command(binary: str, identity_file: Path | None = None) -> list[str]:
    if identity_file is not None:
        return [
            binary,
            "-i",
            str(identity_file),
            "-o",
            "BatchMode=yes",
            "-o",
            "PreferredAuthentications=publickey",
            "-o",
            "PasswordAuthentication=no",
            "-o",
            "IdentitiesOnly=yes",
        ]
    sshpass = shutil.which("sshpass")
    if not sshpass:
        user_local_sshpass = Path.home() / ".local" / "bin" / "sshpass"
        if user_local_sshpass.is_file() and os.access(user_local_sshpass, os.X_OK):
            sshpass = str(user_local_sshpass)
    if os.environ.get("SSHPASS") and sshpass:
        return [
            sshpass,
            "-e",
            binary,
            "-o",
            "PreferredAuthentications=password",
            "-o",
            "PubkeyAuthentication=no",
            "-o",
            "KbdInteractiveAuthentication=no",
        ]
    return [binary]


def encoded_inventory_command(remote_dir: str) -> str:
    escaped = remote_dir.replace("'", "''")
    extensions = ",".join(f"'{extension}'" for extension in sorted(SUPPORTED_EXTENSIONS))
    script = (
        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); "
        f"$root = '{escaped}'; "
        "if (-not (Test-Path -LiteralPath $root)) { Write-Error 'SOURCE_NOT_FOUND'; exit 2 }; "
        f"$allowed = @({extensions}); "
        "$rows = @(Get-ChildItem -LiteralPath $root -File | "
        "Where-Object { $allowed -contains $_.Extension.ToLower() } | "
        "ForEach-Object { [pscustomobject]@{ "
        "name = $_.Name; size = $_.Length; "
        "last_write_time = $_.LastWriteTime.ToString('o') } }); "
        "ConvertTo-Json -InputObject $rows -Compress"
    )
    return base64.b64encode(script.encode("utf-16le")).decode("ascii")


def remote_inventory(
    ssh_target: str,
    remote_dir: str,
    identity_file: Path | None = None,
) -> list[dict[str, Any]]:
    command = [
        *transport_command("ssh", identity_file),
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-o",
        "ConnectTimeout=5",
        ssh_target,
        "powershell",
        "-NoProfile",
        "-EncodedCommand",
        encoded_inventory_command(remote_dir),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=ADAPTER_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValidationError(
            f"adapter_timeout: remote inventory exceeded {ADAPTER_TIMEOUT_SECONDS}s; retryable=true"
        ) from exc
    if result.returncode != 0:
        raise ValidationError(
            f"remote_inventory_failed: SSH source inventory failed; "
            f"exit={result.returncode}; retryable=true"
        )
    try:
        payload = json.loads(result.stdout or "[]")
    except json.JSONDecodeError as exc:
        raise ValidationError("remote inventory returned invalid JSON") from exc
    rows = payload if isinstance(payload, list) else [payload]
    inventory = []
    for item in rows:
        if not isinstance(item, dict):
            raise ValidationError("remote inventory entries must be objects")
        name = item.get("name")
        if not isinstance(name, str) or not name or name != Path(name).name or "/" in name or "\\" in name:
            raise ValidationError("remote inventory contains an unsafe file name")
        if Path(name).suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        inventory.append(
            {
                "name": name,
                "size": int(item.get("size", 0)),
                "last_write_time": str(item.get("last_write_time", "")),
            }
        )
    return sorted(inventory, key=lambda item: item["name"].lower())


def remote_scp_path(remote_dir: str, file_name: str) -> str:
    normalized = remote_dir.replace("\\", "/").rstrip("/")
    return str(PurePosixPath(normalized) / file_name)


def download_remote_file(
    ssh_target: str,
    remote_dir: str,
    file_name: str,
    destination: Path,
    identity_file: Path | None = None,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(destination.suffix + ".part")
    partial.unlink(missing_ok=True)
    command = [
        *transport_command("scp", identity_file),
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-o",
        "ConnectTimeout=5",
        f"{ssh_target}:{remote_scp_path(remote_dir, file_name)}",
        str(partial),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=ADAPTER_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        partial.unlink(missing_ok=True)
        raise ValidationError(
            f"adapter_timeout: remote download exceeded {ADAPTER_TIMEOUT_SECONDS}s; retryable=true"
        ) from exc
    if result.returncode != 0:
        partial.unlink(missing_ok=True)
        raise ValidationError(
            f"remote_download_failed: download failed for {file_name}; "
            f"exit={result.returncode}; retryable=true"
        )
    if not partial.is_file():
        raise ValidationError(f"remote download produced no file for {file_name}")
    partial.replace(destination)


def source_status_counts(data_dir: Path) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for record in load_store(data_dir / "source-documents.json"):
        validate_source_document(record)
        counts[str(record["status"])] += 1
    return dict(sorted(counts.items()))


def refresh_remote_sources(
    *,
    ssh_target: str,
    remote_dir: str,
    cache_dir: Path,
    data_dir: Path,
    retry_failed: bool,
    now: str,
    identity_file: Path | None = None,
) -> dict[str, Any]:
    inventory = remote_inventory(ssh_target, remote_dir, identity_file)
    existing = {
        record["file_name"]: record
        for record in load_store(data_dir / "source-documents.json")
        if isinstance(record, dict) and isinstance(record.get("file_name"), str)
    }
    cache_dir.mkdir(parents=True, exist_ok=True)
    downloaded = 0
    already_registered = 0
    download_failures: list[dict[str, str]] = []
    for item in inventory:
        name = item["name"]
        record = existing.get(name)
        if record and record.get("status") in {"processed", "confirmed"}:
            already_registered += 1
            continue
        if record and record.get("status") == "failed" and not retry_failed:
            already_registered += 1
            continue
        destination = cache_dir / name
        if destination.is_file():
            continue
        try:
            download_remote_file(
                ssh_target,
                remote_dir,
                name,
                destination,
                identity_file,
            )
            downloaded += 1
        except ValidationError as exc:
            download_failures.append({"file_name": name, "error": str(exc)})

    queue = prepare_sources(
        cache_dir,
        data_dir,
        retry_failed=retry_failed,
        now=now,
    )
    statuses = source_status_counts(data_dir)
    return {
        "schema_version": "peter_zhou_ssh_source_refresh.v1",
        "remote_discovered": len(inventory),
        "downloaded": downloaded,
        "already_registered": already_registered,
        "download_failed": len(download_failures),
        "download_failures": download_failures,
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh Peter Zhou sources from Windows over SSH.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    refresh = subparsers.add_parser("refresh", help="list, download, and prepare remote source files")
    refresh.add_argument("--ssh-target", required=True)
    refresh.add_argument("--remote-dir", required=True)
    refresh.add_argument("--cache-dir", required=True, type=Path)
    refresh.add_argument("--data-dir", required=True, type=Path)
    refresh.add_argument("--identity-file", type=Path)
    refresh.add_argument("--retry-failed", action="store_true")
    refresh.add_argument("--now", default="")
    refresh.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        identity_file = args.identity_file
        if identity_file is not None:
            identity_file = identity_file.expanduser().resolve()
            if not identity_file.is_file():
                raise ValidationError("SSH identity file not found")
        summary = refresh_remote_sources(
            ssh_target=args.ssh_target,
            remote_dir=args.remote_dir,
            cache_dir=args.cache_dir,
            data_dir=args.data_dir,
            retry_failed=args.retry_failed,
            now=args.now,
            identity_file=identity_file,
        )
    except ValidationError as exc:
        print(f"ssh-source-sync: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(
            f"remote={summary['remote_discovered']} downloaded={summary['downloaded']} "
            f"pending={summary['pending_intake_count']} failed={summary['failed_source_count']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
