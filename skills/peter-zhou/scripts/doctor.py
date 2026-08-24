#!/usr/bin/env python3
"""Read-only environment check for the Peter Zhou skill."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from source_queue import resolve_pdf_renderer


SKILL_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SKILL_ROOT.parents[1]
PDF_FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/local/share/fonts/DejaVuSans.ttf",
    "/opt/homebrew/share/fonts/dejavu/DejaVuSans.ttf",
]


def check_python() -> dict[str, object]:
    return {
        "name": "python",
        "ok": True,
        "detail": sys.version.split()[0],
    }


def check_command(name: str, command: str) -> dict[str, object]:
    found = shutil.which(command)
    return {
        "name": name,
        "ok": found is not None,
        "detail": found or f"{command} not found",
    }


def check_android_platform_tools() -> dict[str, object]:
    configured = os.environ.get("PETER_ZHOU_ADB")
    if configured:
        candidate = Path(configured).expanduser().resolve()
        found = str(candidate) if candidate.is_file() and os.access(candidate, os.X_OK) else None
    else:
        found = shutil.which("adb")
        if not found:
            user_local = Path.home() / ".local" / "bin" / "adb"
            if user_local.is_file() and os.access(user_local, os.X_OK):
                found = str(user_local.resolve())
    return {
        "name": "android-platform-tools",
        "ok": found is not None,
        "detail": found or "adb not found; install Android SDK Platform-Tools or set PETER_ZHOU_ADB",
    }


def check_pdf_renderer() -> dict[str, object]:
    try:
        renderer = resolve_pdf_renderer()
    except Exception as exc:
        return {
            "name": "pdf-renderer",
            "ok": False,
            "detail": str(exc),
        }
    return {
        "name": "pdf-renderer",
        "ok": True,
        "detail": renderer,
    }


def check_python_module(name: str, module_name: str) -> dict[str, object]:
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    f"import {module_name} as module; "
                    "print(getattr(module, '__version__', getattr(module, 'Version', 'available')))"
                ),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except subprocess.TimeoutExpired:
        return {
            "name": name,
            "ok": False,
            "detail": f"{module_name} import timed out after 10s",
        }
    if result.returncode != 0:
        return {
            "name": name,
            "ok": False,
            "detail": f"{module_name} not importable",
        }
    return {
        "name": name,
        "ok": True,
        "detail": result.stdout.strip() or "available",
    }


def check_path(name: str, path: Path) -> dict[str, object]:
    return {
        "name": name,
        "ok": path.exists(),
        "detail": str(path.relative_to(REPO_ROOT)) if path.exists() else "missing",
    }


def check_pdf_font() -> dict[str, object]:
    configured = os.environ.get("PETER_ZHOU_PDF_FONT")
    candidates = [configured] if configured else []
    candidates.extend(PDF_FONT_CANDIDATES)
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return {"name": "pdf-font", "ok": True, "detail": candidate}
    return {
        "name": "pdf-font",
        "ok": False,
        "detail": "set PETER_ZHOU_PDF_FONT to a readable .ttf font for embedded printable PDFs",
    }


def build_report(workflow: str | None = None) -> dict[str, object]:
    common_checks = [
        check_python(),
        check_path("skill-root", SKILL_ROOT),
        check_path("schema-reference", SKILL_ROOT / "references" / "schema.md"),
    ]
    if workflow is None:
        selected_checks = [
            check_pdf_renderer(),
            check_python_module("pillow", "PIL"),
            check_python_module("reportlab", "reportlab.platypus"),
            check_pdf_font(),
            check_path(
                "knowledge-graph-manifest",
                SKILL_ROOT / "references" / "knowledge-graph" / "math-junior-high" / "manifest.json",
            ),
        ]
    elif workflow in {"paper_recognition", "paper_recognition_batch"}:
        selected_checks = [
            check_pdf_renderer(),
            check_python_module("pillow", "PIL"),
        ]
    elif workflow == "knowledge_courseware":
        selected_checks = [
            check_path(
                "knowledge-graph-manifest",
                SKILL_ROOT / "references" / "knowledge-graph" / "math-junior-high" / "manifest.json",
            ),
        ]
    elif workflow == "correction_paper":
        selected_checks = [
            check_python_module("reportlab", "reportlab.platypus"),
            check_pdf_font(),
        ]
    elif workflow == "tv_display":
        selected_checks = [check_android_platform_tools()]
    else:
        selected_checks = []
    checks = [
        *common_checks,
        *selected_checks,
    ]

    return {
        "skill": "peter-zhou",
        "workflow": workflow,
        "auto_install": False,
        "status": "ok" if all(check["ok"] for check in checks) else "attention",
        "checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Peter Zhou skill runtime capabilities.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    parser.add_argument(
        "--workflow",
        choices=[
            "paper_recognition",
            "paper_recognition_batch",
            "answer_grading",
            "agent_chat_review",
            "mistake_explanation",
            "knowledge_courseware",
            "correction_paper",
            "tv_display",
        ],
        help="Limit checks to one runtime workflow.",
    )
    args = parser.parse_args()

    report = build_report(args.workflow)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    print(f"Peter Zhou doctor: {report['status']}")
    print("auto_install: false")
    for check in report["checks"]:
        mark = "OK" if check["ok"] else "WARN"
        print(f"- {mark} {check['name']}: {check['detail']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
