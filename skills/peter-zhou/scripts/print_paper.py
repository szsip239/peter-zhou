#!/usr/bin/env python3
"""Discover, configure, and submit Peter Zhou paper assets through CUPS."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
from urllib.parse import urlparse


SCHEMA_VERSION = "print_job.v1"
DEFAULT_MEDIA = "iso_a4_210x297mm"
ADAPTER_TIMEOUT_SECONDS = 30


class PrintPaperError(ValueError):
    pass


def run_optional(command: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=ADAPTER_TIMEOUT_SECONDS,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None


def discover_printers() -> dict[str, Any]:
    configured_result = run_optional(["lpstat", "-e"])
    configured = []
    if configured_result and configured_result.returncode == 0:
        configured = [line.strip() for line in configured_result.stdout.splitlines() if line.strip()]

    network_result = run_optional(
        ["ippfind", "-T", "3", "_ipp._tcp", "--print-name", "--print"]
    )
    network: list[dict[str, str]] = []
    if network_result and network_result.returncode == 0:
        lines = [line.strip() for line in network_result.stdout.splitlines() if line.strip()]
        for index in range(0, len(lines) - 1, 2):
            if lines[index + 1].startswith(("ipp://", "ipps://")):
                network.append({"name": lines[index], "uri": lines[index + 1]})

    return {
        "schema_version": "printer_discovery.v1",
        "configured_printers": configured,
        "network_printers": network,
    }


def setup_printer(printer: str, uri: str) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", printer):
        raise PrintPaperError("printer name may contain only letters, numbers, dot, dash, and underscore")
    parsed = urlparse(uri)
    if parsed.scheme not in {"ipp", "ipps"} or not parsed.hostname:
        raise PrintPaperError("printer URI must be a valid ipp:// or ipps:// address")
    command = ["lpadmin", "-p", printer, "-E", "-v", uri, "-m", "everywhere"]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=ADAPTER_TIMEOUT_SECONDS,
        )
    except FileNotFoundError as exc:
        raise PrintPaperError("lpadmin is not available on this host") from exc
    except subprocess.TimeoutExpired as exc:
        raise PrintPaperError(
            f"adapter_timeout: printer setup exceeded {ADAPTER_TIMEOUT_SECONDS}s; retryable=true"
        ) from exc
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "CUPS could not configure the printer"
        raise PrintPaperError(message)
    return {
        "schema_version": "printer_setup.v1",
        "status": "configured",
        "printer": printer,
        "uri": uri,
        "driver": "everywhere",
    }


def document_format(path: Path) -> str:
    if not path.is_file():
        raise PrintPaperError(f"input file not found: {path}")
    with path.open("rb") as handle:
        header = handle.read(8)
    suffix = path.suffix.lower()
    if suffix == ".pdf" and header.startswith(b"%PDF-"):
        return "pdf"
    if suffix == ".png" and header == b"\x89PNG\r\n\x1a\n":
        return "png"
    raise PrintPaperError("print input must be a valid PDF or PNG file")


def cups_job_id(output: str) -> str | None:
    english = re.search(r"request id is\s+(\S+)", output, re.IGNORECASE)
    if english:
        return english.group(1)
    localized = re.search(r"(?<![A-Za-z0-9_.-])([A-Za-z0-9_.-]+-\d+)(?=\s|[（(]|$)", output)
    return localized.group(1) if localized else None


def print_plan(args: argparse.Namespace) -> dict[str, Any]:
    if args.copies < 1:
        raise PrintPaperError("copies must be at least 1")
    fmt = document_format(args.input)
    plan: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "status": "planned" if args.dry_run else "submitting",
        "input": str(args.input),
        "document_format": fmt,
        "printer": args.printer,
        "copies": args.copies,
        "media": args.media,
        "color_mode": args.color,
        "sides": "one-sided",
    }
    if args.dry_run:
        return plan

    command = [
        "lp",
        "-d",
        args.printer,
        "-n",
        str(args.copies),
        "-o",
        f"media={args.media}",
        "-o",
        "sides=one-sided",
        "-o",
        f"print-color-mode={args.color}",
        str(args.input),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=ADAPTER_TIMEOUT_SECONDS,
        )
    except FileNotFoundError as exc:
        raise PrintPaperError("lp is not available on this host") from exc
    except subprocess.TimeoutExpired as exc:
        raise PrintPaperError(
            f"adapter_timeout: print submission exceeded {ADAPTER_TIMEOUT_SECONDS}s; retryable=false"
        ) from exc
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "CUPS rejected the print job"
        raise PrintPaperError(message)
    job_id = cups_job_id(result.stdout)
    if not job_id:
        raise PrintPaperError("CUPS accepted the command but did not return a print job id")
    plan["status"] = "submitted"
    plan["job_id"] = job_id
    plan["cups_response"] = result.stdout.strip()
    return plan


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Print Peter Zhou PDF/PNG paper assets through CUPS.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    discover = subparsers.add_parser("discover", help="list configured and Bonjour/IPP printers")
    discover.add_argument("--json", action="store_true")

    setup = subparsers.add_parser("setup", help="create a driverless CUPS queue")
    setup.add_argument("--printer", required=True)
    setup.add_argument("--uri", required=True)
    setup.add_argument("--json", action="store_true")

    print_command = subparsers.add_parser("print", help="plan or submit a print job")
    print_command.add_argument("--input", required=True, type=Path)
    print_command.add_argument("--printer", required=True)
    print_command.add_argument("--copies", type=int, default=1)
    print_command.add_argument("--media", default=DEFAULT_MEDIA)
    print_command.add_argument("--color", choices=["monochrome", "color"], default="monochrome")
    print_command.add_argument("--dry-run", action="store_true")
    print_command.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "discover":
            summary = discover_printers()
        elif args.command == "setup":
            summary = setup_printer(args.printer, args.uri)
        elif args.command == "print":
            summary = print_plan(args)
        else:
            raise PrintPaperError(f"unsupported command: {args.command}")
    except PrintPaperError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
