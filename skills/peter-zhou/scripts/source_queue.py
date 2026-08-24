#!/usr/bin/env python3
"""Prepare source documents for Peter Zhou vision recognition."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

from json_store import atomic_write_json, load_store
from validate_record import ValidationError, validate_source_document


SUPPORTED_EXTENSIONS = {".jpeg", ".jpg", ".pdf", ".png"}
DOCUMENT_IMAGE_NAME = "document.png"
DOCUMENT_IMAGE_MAX_WIDTH = 1800
PDF_RENDERER_CANDIDATES = (
    Path("/opt/homebrew/bin/pdftoppm"),
    Path("/usr/local/bin/pdftoppm"),
    Path("/opt/local/bin/pdftoppm"),
)


def resolve_pdf_renderer() -> str:
    configured = os.environ.get("PETER_ZHOU_PDFTOPPM", "").strip()
    if configured:
        candidate = Path(configured).expanduser()
        if candidate.is_file():
            return str(candidate)
        raise ValidationError(f"configured PDF renderer not found: {candidate}")

    discovered = shutil.which("pdftoppm")
    if discovered:
        return discovered
    for candidate in PDF_RENDERER_CANDIDATES:
        if candidate.is_file():
            return str(candidate)
    raise ValidationError(
        "PDF renderer not found; install Poppler or set PETER_ZHOU_PDFTOPPM"
    )


def normalize_paper_id(path: Path) -> str:
    paper_id = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")
    paper_id = re.sub(r"-+", "-", paper_id)
    if paper_id.startswith("img-"):
        paper_id = paper_id[4:]
    if not paper_id:
        raise ValidationError(f"cannot derive paper_id from {path.name}")
    return paper_id


def parse_paper_date(file_name: str) -> str:
    for digits in re.findall(r"\d{7,8}", file_name):
        candidates: list[tuple[int, int, int]] = []
        if len(digits) == 8:
            candidates.append((int(digits[:4]), int(digits[4:6]), int(digits[6:8])))
        if len(digits) == 7:
            candidates.append((int(digits[:4]), int(digits[4:5]), int(digits[5:7])))
        for year, month, day in candidates:
            try:
                return date(year, month, day).isoformat()
            except ValueError:
                continue
    return ""


def discover_source_files(source_dir: Path) -> list[Path]:
    if not source_dir.is_dir():
        raise ValidationError(f"source directory not found: {source_dir}")
    return sorted(
        [
            path
            for path in source_dir.iterdir()
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
        ],
        key=lambda path: path.name.lower(),
    )


def create_source_document(path: Path) -> dict[str, Any]:
    record = {
        "file_name": path.name,
        "paper_id": normalize_paper_id(path),
        "status": "new",
        "paper_name": "",
        "paper_date": parse_paper_date(path.name),
        "subject": "unknown",
        "processed_at": None,
        "confirmed_at": None,
        "retry_count": 0,
    }
    validate_source_document(record)
    return record


def relative_ref(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def stitch_document_image(page_paths: list[Path], output_path: Path) -> None:
    if len(page_paths) == 1:
        output_path.write_bytes(page_paths[0].read_bytes())
        return

    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise ValidationError("Pillow is required to build multi-page document images") from exc

    opened = [Image.open(path).convert("RGB") for path in page_paths]
    scaled = []
    label_height = 44
    gap = 24
    margin = 24
    for index, image in enumerate(opened, start=1):
        scale = min(1.0, DOCUMENT_IMAGE_MAX_WIDTH / image.width)
        size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
        resized = image.resize(size)
        scaled.append((index, resized))

    canvas_width = max(image.width for _, image in scaled) + margin * 2
    canvas_height = margin + sum(label_height + image.height + gap for _, image in scaled)
    canvas = Image.new("RGB", (canvas_width, canvas_height), "white")
    draw = ImageDraw.Draw(canvas)
    y = margin
    for page_number, image in scaled:
        draw.text((margin, y), f"page {page_number:03d}", fill=(0, 0, 0))
        y += label_height
        x = margin + (canvas_width - margin * 2 - image.width) // 2
        canvas.paste(image, (x, y))
        y += image.height + gap
    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, format="PNG", optimize=True)
    for image in opened:
        image.close()


def render_pdf_pages(
    source_path: Path,
    data_dir: Path,
    paper_id: str,
) -> tuple[list[dict[str, Any]], Path, dict[str, Any]]:
    output_dir = data_dir / "rendered-pages" / paper_id
    output_dir.mkdir(parents=True, exist_ok=True)
    document_image_path = output_dir / DOCUMENT_IMAGE_NAME
    cached_pages = sorted(output_dir.glob("page-[0-9][0-9][0-9].png"))
    if cached_pages and document_image_path.exists():
        pages = []
        for index, page_path in enumerate(cached_pages, start=1):
            pages.append(
                {
                    "page_number": index,
                    "image_path": str(page_path),
                    "image_ref": relative_ref(page_path, data_dir),
                }
            )
        return (
            pages,
            document_image_path,
            {"rendered_pages_cache_hit": True, "pdf_render_ms": 0},
        )

    for stale in output_dir.glob("page*.png"):
        stale.unlink()
    document_image_path.unlink(missing_ok=True)

    output_prefix = output_dir / "page"
    render_started = time.perf_counter()
    result = subprocess.run(
        [resolve_pdf_renderer(), "-png", str(source_path), str(output_prefix)],
        capture_output=True,
        text=True,
        check=False,
    )
    render_ms = int((time.perf_counter() - render_started) * 1000)
    if result.returncode != 0:
        raise ValidationError(f"failed to render PDF {source_path.name}: {result.stderr.strip()}")

    rendered = sorted(output_dir.glob("page-*.png"))
    if not rendered:
        raise ValidationError(f"PDF rendered no pages: {source_path.name}")

    pages: list[dict[str, Any]] = []
    page_paths: list[Path] = []
    for index, page_path in enumerate(rendered, start=1):
        normalized = output_dir / f"page-{index:03d}.png"
        if page_path != normalized:
            page_path.replace(normalized)
        page_paths.append(normalized)
        pages.append(
            {
                "page_number": index,
                "image_path": str(normalized),
                "image_ref": relative_ref(normalized, data_dir),
            }
        )
    stitch_document_image(page_paths, document_image_path)
    return (
        pages,
        document_image_path,
        {"rendered_pages_cache_hit": False, "pdf_render_ms": max(0, render_ms)},
    )


def build_source_manifest(source_path: Path, data_dir: Path, record: dict[str, Any]) -> dict[str, Any]:
    source_type = "pdf" if source_path.suffix.lower() == ".pdf" else "image"
    if source_type == "pdf":
        pages, document_image_path, preparation_metrics = render_pdf_pages(
            source_path, data_dir, record["paper_id"]
        )
        document_image_ref = relative_ref(document_image_path, data_dir)
    else:
        document_image_path = source_path
        document_image_ref = str(source_path)
        pages = [
            {
                "page_number": 1,
                "image_path": str(source_path),
                "image_ref": str(source_path),
            }
        ]

    manifest_path = data_dir / "source-manifests" / f"{record['paper_id']}.json"
    manifest = {
        "paper_id": record["paper_id"],
        "source_file_name": source_path.name,
        "source_path": str(source_path),
        "source_type": source_type,
        "paper_name": record["paper_name"],
        "paper_date": record["paper_date"],
        "subject": record["subject"],
        "status": "pending",
        "document_image_path": str(document_image_path),
        "document_image_ref": document_image_ref,
        "pages": pages,
        "manifest_path": str(manifest_path),
    }
    if source_type == "pdf":
        manifest["preparation_metrics"] = preparation_metrics
    atomic_write_json(manifest_path, manifest)
    return manifest


def prepare_sources(
    source_dir: Path,
    data_dir: Path,
    *,
    retry_failed: bool = False,
    now: str = "",
) -> dict[str, Any]:
    source_documents_path = data_dir / "source-documents.json"
    source_documents = load_store(source_documents_path)
    by_file_name = {
        record["file_name"]: index
        for index, record in enumerate(source_documents)
        if isinstance(record.get("file_name"), str)
    }

    discovered_files = discover_source_files(source_dir)
    pending = 0
    skipped = 0
    failed = 0
    manifests: list[dict[str, Any]] = []

    for path in discovered_files:
        existing_index = by_file_name.get(path.name)
        if existing_index is None:
            source_documents.append(create_source_document(path))
            by_file_name[path.name] = len(source_documents) - 1
            existing_index = by_file_name[path.name]
        existing = source_documents[existing_index]

        validate_source_document(existing)
        if existing["status"] in {"processed", "confirmed"}:
            skipped += 1
            continue

        if existing["status"] == "failed":
            if retry_failed:
                existing["retry_count"] += 1
                existing["retry_requested_at"] = now
            else:
                skipped += 1
                continue

        try:
            manifests.append(build_source_manifest(path, data_dir, existing))
            pending += 1
        except ValidationError as exc:
            existing["status"] = "failed"
            existing["error_message"] = str(exc)
            existing["failed_at"] = now
            failed += 1

    atomic_write_json(source_documents_path, source_documents)
    return {
        "discovered": len(discovered_files),
        "pending": pending,
        "skipped": skipped,
        "failed": failed,
        "manifest_count": len(manifests),
        "manifests": manifests,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare Peter Zhou source manifests.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    prepare = subparsers.add_parser("prepare", help="scan source files and update SourceDocument index")
    prepare.add_argument("--source-dir", required=True, type=Path)
    prepare.add_argument("--data-dir", required=True, type=Path)
    prepare.add_argument("--retry-failed", action="store_true")
    prepare.add_argument("--now", default="")
    prepare.add_argument("--json", action="store_true")

    args = parser.parse_args()

    try:
        if args.command == "prepare":
            summary = prepare_sources(
                args.source_dir,
                args.data_dir,
                retry_failed=args.retry_failed,
                now=args.now,
            )
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"source-queue: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(f"pending={summary['pending']} skipped={summary['skipped']} failed={summary['failed']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
