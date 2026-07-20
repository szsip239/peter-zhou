#!/usr/bin/env python3
"""Pull runtime data into an isolated development snapshot."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SNAPSHOT_DIR = REPO_ROOT / "tmp" / "runtime-data-snapshot"
ADAPTER_TIMEOUT_SECONDS = 300


class RuntimeDataSyncError(ValueError):
    pass


def validate_inputs(ssh_target: str, remote_data_dir: str, snapshot_dir: Path) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+@[A-Za-z0-9_.:-]+", ssh_target):
        raise RuntimeDataSyncError("ssh target must use user@host without shell characters")
    if not remote_data_dir.startswith("/") or any(char in remote_data_dir for char in "\r\n"):
        raise RuntimeDataSyncError("remote data directory must be an absolute path")

    snapshot = snapshot_dir.expanduser().resolve()
    production_data = (REPO_ROOT / "data").resolve()
    forbidden = {
        Path("/").resolve(),
        Path.home().resolve(),
        REPO_ROOT.resolve(),
    }
    if snapshot in forbidden or snapshot == production_data or production_data in snapshot.parents:
        raise RuntimeDataSyncError(
            "destination must be an isolated development snapshot, not repository production data"
        )
    return snapshot


def sshpass_command() -> list[str]:
    sshpass = shutil.which("sshpass")
    if not sshpass:
        local = Path.home() / ".local" / "bin" / "sshpass"
        if local.is_file() and os.access(local, os.X_OK):
            sshpass = str(local)
    if os.environ.get("SSHPASS") and sshpass:
        return [sshpass, "-e"]
    return []


def rsync_command(
    ssh_target: str,
    remote_data_dir: str,
    destination: Path,
    dry_run: bool,
) -> list[str]:
    ssh_transport = (
        "ssh -o PreferredAuthentications=password "
        "-o PubkeyAuthentication=no -o KbdInteractiveAuthentication=no "
        "-o StrictHostKeyChecking=accept-new -o ConnectTimeout=8"
    )
    command = [
        *sshpass_command(),
        "rsync",
        "-a",
        "--delete",
        "--itemize-changes",
        "-e",
        ssh_transport,
    ]
    if dry_run:
        command.append("--dry-run")
    command.extend(
        [
            f"{ssh_target}:{remote_data_dir.rstrip('/')}/",
            f"{destination}/",
        ]
    )
    return command


def changed_item_count(output: str) -> int:
    prefixes = {">", "<", "c", "h", ".", "*"}
    return sum(1 for line in output.splitlines() if len(line) >= 11 and line[0] in prefixes)


def pull_snapshot(
    ssh_target: str,
    remote_data_dir: str,
    snapshot_dir: Path,
    dry_run: bool,
) -> dict[str, Any]:
    snapshot = validate_inputs(ssh_target, remote_data_dir, snapshot_dir)
    snapshot.parent.mkdir(parents=True, exist_ok=True)

    if dry_run:
        destination = snapshot
    else:
        destination = snapshot.with_name(f"{snapshot.name}.incoming")
        if destination.exists():
            shutil.rmtree(destination)
        destination.mkdir(parents=True)

    command = rsync_command(ssh_target, remote_data_dir, destination, dry_run)
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=ADAPTER_TIMEOUT_SECONDS,
        )
    except FileNotFoundError as exc:
        if not dry_run and destination.exists():
            shutil.rmtree(destination)
        raise RuntimeDataSyncError("rsync is not available on this host") from exc
    except subprocess.TimeoutExpired as exc:
        if not dry_run and destination.exists():
            shutil.rmtree(destination)
        raise RuntimeDataSyncError(
            f"adapter_timeout: runtime data pull exceeded {ADAPTER_TIMEOUT_SECONDS}s; retryable=true"
        ) from exc
    if result.returncode != 0:
        if not dry_run and destination.exists():
            shutil.rmtree(destination)
        message = result.stderr.strip() or result.stdout.strip() or "runtime data pull failed"
        raise RuntimeDataSyncError(message)

    if not dry_run:
        previous = snapshot.with_name(f"{snapshot.name}.previous")
        if previous.exists():
            shutil.rmtree(previous)
        if snapshot.exists():
            snapshot.rename(previous)
        try:
            destination.rename(snapshot)
        except Exception:
            if previous.exists() and not snapshot.exists():
                previous.rename(snapshot)
            raise
        if previous.exists():
            shutil.rmtree(previous)

    return {
        "schema_version": "runtime_data_snapshot.v1",
        "direction": "runtime-to-development",
        "status": "planned" if dry_run else "updated",
        "snapshot_dir": str(snapshot),
        "changed_item_count": changed_item_count(result.stdout),
        "file_count": sum(1 for path in snapshot.rglob("*") if path.is_file()) if snapshot.exists() else 0,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Pull runtime data into an isolated development snapshot.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    pull = subparsers.add_parser("pull", help="pull a one-way runtime data snapshot")
    pull.add_argument("--ssh-target", required=True)
    pull.add_argument("--remote-data-dir", required=True)
    pull.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    pull.add_argument("--dry-run", action="store_true")
    pull.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command != "pull":
            raise RuntimeDataSyncError(f"unsupported command: {args.command}")
        summary = pull_snapshot(
            args.ssh_target,
            args.remote_data_dir,
            args.snapshot_dir,
            args.dry_run,
        )
    except RuntimeDataSyncError as exc:
        print(f"runtime-data-sync: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
