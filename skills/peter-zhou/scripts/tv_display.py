#!/usr/bin/env python3
"""Project validated Peter Zhou assets through an on-demand TV display adapter."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import html as html_lib
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen
import zipfile

from json_store import atomic_write_json, atomic_write_text
from runtime_config import DEFAULT_CONFIG_PATH, load_config
from validate_record import ValidationError


ADB_TIMEOUT_SECONDS = 5
HOME_HUB_TIMEOUT_SECONDS = 20
HOME_HUB_PAGE_SUFFIXES = frozenset(
    {
        ".css",
        ".gif",
        ".htm",
        ".html",
        ".ico",
        ".jpeg",
        ".jpg",
        ".js",
        ".json",
        ".mjs",
        ".otf",
        ".png",
        ".svg",
        ".ttf",
        ".txt",
        ".wasm",
        ".webp",
        ".woff",
        ".woff2",
    }
)
VIEW_ACTION = "android.intent.action.VIEW"
PROBE_URL = "http://127.0.0.1/"
NATIVE_CLIENT_PACKAGE = "com.peterzhou.tv"
NATIVE_CLIENT_ACTIVITY = "com.peterzhou.tv/.MainActivity"
NATIVE_CLIENT_SERVICE = "com.peterzhou.tv/.DisplayOverlayService"
NATIVE_CLIENT_MIN_VERSION_CODE = 5
NATIVE_REMOTE_ROOT = "/sdcard/Android/data/com.peterzhou.tv/files"
TV_DISPLAY_DIR = "tv-display"
STATE_FILE_NAME = "current-session.json"
READY_FILE_NAME = ".ready"
FETCH_FILE_NAME = ".tv-fetch"
TV_COMPATIBILITY_STYLE = """
<style id="peter-zhou-tv-compatibility">
  .world-zone { background: #f7fbf5; }
  .world-block { width: 22px; height: 22px; }
  .practice-answer, .practice-answer-label, .practice-submit-actions { display: none !important; }
  a:focus, button:focus, [tabindex]:focus {
    outline: 4px solid #f0bd3f !important;
    outline-offset: 4px !important;
  }
  @media (min-width: 1280px) {
    body { font-size: 18px; }
    a, button { min-height: 44px; }
  }
</style>
""".strip()


def resolve_adb() -> str | None:
    configured = os.environ.get("PETER_ZHOU_ADB")
    if configured:
        candidate = Path(configured).expanduser().resolve()
        return str(candidate) if candidate.is_file() and os.access(candidate, os.X_OK) else None
    found = shutil.which("adb")
    if found:
        return found
    user_local = Path.home() / ".local" / "bin" / "adb"
    return str(user_local.resolve()) if user_local.is_file() and os.access(user_local, os.X_OK) else None


def resolve_home_hub(configured: Path | None = None) -> str | None:
    candidates = []
    if configured is not None:
        candidates.append(configured.expanduser())
    environment = os.environ.get("PETER_ZHOU_HOME_HUB")
    if environment:
        candidates.append(Path(environment).expanduser())
    discovered = shutil.which("home-hub")
    if discovered:
        candidates.append(Path(discovered))
    candidates.append(
        Path.home()
        / "Library"
        / "Application Support"
        / "Home Hub"
        / "current"
        / "home-hub"
    )
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved.is_file() and os.access(resolved, os.X_OK):
            return str(resolved)
    return None


def display_config(config: dict[str, Any]) -> dict[str, Any]:
    tv_display = config.get("tv_display")
    if not isinstance(tv_display, dict) or not tv_display.get("enabled"):
        raise ValidationError(
            "tv_display is not enabled; run runtime_config.py configure-tv-display first"
        )
    return tv_display


def run_adb(adb: str, arguments: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            [adb, *arguments],
            capture_output=True,
            text=True,
            check=False,
            timeout=ADB_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValidationError("Android TV adapter did not respond within 5 seconds") from exc


def parse_screen_size(output: str) -> dict[str, int] | None:
    match = re.search(r"(?:Physical size|Override size):\s*(\d+)x(\d+)", output)
    if not match:
        return None
    return {"width": int(match.group(1)), "height": int(match.group(2))}


def parse_webview_package(output: str) -> dict[str, str] | None:
    match = re.search(
        r"Current WebView package \(name, version\): \(([^,]+),\s*([^\)]+)\)",
        output,
    )
    if not match:
        return None
    return {"package": match.group(1).strip(), "version": match.group(2).strip()}


def probe(config: dict[str, Any]) -> dict[str, Any]:
    settings = display_config(config)
    adapter = settings["adapter"]
    target = f'{adapter["host"]}:{adapter["adb_port"]}'
    adb = resolve_adb()
    adapter_type = adapter["type"]
    base = {
        "schema_version": "tv_display_probe.v1",
        "adapter": adapter_type,
    }
    if adb is None:
        return {
            **base,
            "status": "missing_adb",
            "next_step": "install_android_platform_tools",
        }

    connected = run_adb(adb, ["connect", target])
    connect_output = f"{connected.stdout}\n{connected.stderr}".lower()
    # Some TV boot cycles leave the host ADB daemon with a stale route even after
    # the device port is available. Recover once, then keep the normal state checks.
    if "no route to host" in connect_output:
        run_adb(adb, ["kill-server"])
        run_adb(adb, ["start-server"])
        connected = run_adb(adb, ["connect", target])
    if connected.returncode != 0:
        return {**base, "status": "tv_unreachable", "next_step": "wake_or_check_tv"}
    state = run_adb(adb, ["-s", target, "get-state"])
    if state.returncode != 0 or state.stdout.strip() != "device":
        combined = f"{state.stdout}\n{state.stderr}".lower()
        status = "authorization_required" if "unauthorized" in combined else "tv_unreachable"
        next_step = "approve_tv_debugging" if status == "authorization_required" else "wake_or_check_tv"
        return {**base, "status": status, "next_step": next_step}

    screen = run_adb(adb, ["-s", target, "shell", "wm", "size"])
    android = run_adb(
        adb,
        ["-s", target, "shell", "getprop", "ro.build.version.release"],
    )
    if adapter_type == "android_tv_native":
        installed = run_adb(
            adb,
            ["-s", target, "shell", "pm", "path", NATIVE_CLIENT_PACKAGE],
        )
        if installed.returncode != 0 or not installed.stdout.strip().startswith("package:"):
            return {
                **base,
                "status": "native_client_missing",
                "next_step": "install_native_client",
            }
        package_details = run_adb(
            adb,
            ["-s", target, "shell", "dumpsys", "package", NATIVE_CLIENT_PACKAGE],
        )
        version_match = re.search(r"\bversionCode=(\d+)\b", package_details.stdout)
        if (
            package_details.returncode != 0
            or version_match is None
            or int(version_match.group(1)) < NATIVE_CLIENT_MIN_VERSION_CODE
        ):
            return {
                **base,
                "status": "native_client_outdated",
                "next_step": "update_native_client",
            }
        overlay_permission = run_adb(
            adb,
            [
                "-s",
                target,
                "shell",
                "appops",
                "get",
                NATIVE_CLIENT_PACKAGE,
                "SYSTEM_ALERT_WINDOW",
            ],
        )
        if (
            overlay_permission.returncode != 0
            or re.search(
                r"SYSTEM_ALERT_WINDOW:\s*allow\b", overlay_permission.stdout
            )
            is None
        ):
            return {
                **base,
                "status": "native_display_permission_missing",
                "next_step": "update_native_client",
            }
        webview = run_adb(
            adb,
            ["-s", target, "shell", "dumpsys", "webviewupdate"],
        )
        parsed_webview = parse_webview_package(webview.stdout)
        if webview.returncode != 0 or parsed_webview is None:
            return {
                **base,
                "status": "webview_missing",
                "next_step": "repair_android_system_webview",
            }
        return {
            **base,
            "status": "ready",
            "client_package": NATIVE_CLIENT_PACKAGE,
            "webview": parsed_webview,
            "screen": parse_screen_size(screen.stdout),
            "android_version": android.stdout.strip(),
        }

    activity = run_adb(
        adb,
        [
            "-s",
            target,
            "shell",
            "cmd",
            "package",
            "resolve-activity",
            "--brief",
            "-a",
            VIEW_ACTION,
            "-d",
            PROBE_URL,
        ],
    )
    resolved_activity = activity.stdout.strip().splitlines()[-1] if activity.stdout.strip() else ""
    if activity.returncode != 0 or "/" not in resolved_activity:
        return {**base, "status": "browser_missing", "next_step": "install_tv_browser"}

    return {
        **base,
        "status": "ready",
        "resolved_activity": resolved_activity,
        "screen": parse_screen_size(screen.stdout),
        "android_version": android.stdout.strip(),
    }


def contained_path(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
    except ValueError:
        return False
    return True


def resolve_asset(data_dir: Path, asset_kind: str, asset_ref: str) -> tuple[Path, Path]:
    if not asset_ref or "\\" in asset_ref:
        raise ValidationError("tv display asset_ref must be a relative Peter Zhou asset")
    relative = Path(asset_ref)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValidationError("tv display asset_ref must stay inside the data directory")
    if asset_kind == "dashboard":
        if relative != Path("dashboard/minecraft/index.html"):
            raise ValidationError("dashboard display only accepts dashboard/minecraft/index.html")
    elif asset_kind == "explanation":
        parts = relative.parts
        if (
            len(parts) != 4
            or parts[0] != "explanation-pages"
            or not parts[2].startswith("explanation-")
            or parts[3] != "index.html"
        ):
            raise ValidationError("explanation display requires a generated ExplanationPage")
    elif asset_kind == "knowledge_courseware":
        parts = relative.parts
        if (
            len(parts) != 4
            or parts[0] != "knowledge-modules"
            or not parts[2].startswith("topic-")
            or parts[3] != "courseware.html"
        ):
            raise ValidationError(
                "knowledge courseware display requires a generated topic courseware.html"
            )
    else:
        raise ValidationError(
            "tv display asset_kind must be dashboard, explanation, or knowledge_courseware"
        )
    root = data_dir.expanduser().resolve()
    source = (root / relative).resolve()
    if not contained_path(root, source) or not source.is_file():
        raise ValidationError(f"tv display asset not found: {asset_ref}")
    if asset_kind == "knowledge_courseware":
        metadata_path = source.parent / "courseware-metadata.json"
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValidationError("knowledge courseware metadata is missing or invalid") from exc
        if (
            not isinstance(metadata, dict)
            or metadata.get("status") != "rendered_and_validated"
            or metadata.get("html_ref") != relative.as_posix()
        ):
            raise ValidationError(
                "knowledge courseware must be rendered_and_validated with a matching html_ref"
            )
    return source, relative


VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


OKLCH_PATTERN = re.compile(
    r"oklch\(\s*(?P<lightness>[0-9]*\.?[0-9]+)\s+"
    r"(?P<chroma>[0-9]*\.?[0-9]+)\s+"
    r"(?P<hue>[0-9]*\.?[0-9]+)(?:deg)?\s*\)",
    flags=re.IGNORECASE,
)


def replace_oklch_colors(stylesheet: str) -> str:
    def convert(match: re.Match[str]) -> str:
        lightness = float(match.group("lightness"))
        chroma = float(match.group("chroma"))
        hue = math.radians(float(match.group("hue")))
        a = chroma * math.cos(hue)
        b = chroma * math.sin(hue)
        l_root = lightness + 0.3963377774 * a + 0.2158037573 * b
        m_root = lightness - 0.1055613458 * a - 0.0638541728 * b
        s_root = lightness - 0.0894841775 * a - 1.2914855480 * b
        l_value = l_root**3
        m_value = m_root**3
        s_value = s_root**3
        channels = (
            4.0767416621 * l_value - 3.3077115913 * m_value + 0.2309699292 * s_value,
            -1.2684380046 * l_value + 2.6097574011 * m_value - 0.3413193965 * s_value,
            -0.0041960863 * l_value - 0.7034186147 * m_value + 1.7076147010 * s_value,
        )

        def encode(channel: float) -> int:
            channel = max(0.0, min(1.0, channel))
            encoded = (
                12.92 * channel
                if channel <= 0.0031308
                else 1.055 * channel ** (1 / 2.4) - 0.055
            )
            return round(encoded * 255)

        return "#{:02x}{:02x}{:02x}".format(*(encode(channel) for channel in channels))

    return OKLCH_PATTERN.sub(convert, stylesheet)


class ProjectionContext:
    def __init__(
        self,
        data_dir: Path,
        public_dir: Path,
        *,
        public_prefix: str,
        math_runtime_url: str | None = None,
        supported_asset_suffixes: frozenset[str] | None = None,
    ) -> None:
        self.data_dir = data_dir.resolve()
        self.public_dir = public_dir.resolve()
        self.public_prefix = (
            public_prefix.rstrip("/") + "/" if public_prefix else ""
        )
        self.math_runtime_url = math_runtime_url
        self.supported_asset_suffixes = supported_asset_suffixes
        self.assets_dir = self.public_dir / "assets"
        self.mapping: dict[Path, str] = {}

    def rewrite_reference(
        self,
        value: str,
        *,
        source_path: Path,
        tag: str,
        attribute: str,
    ) -> str:
        if not value or value.startswith("#"):
            return value
        parsed = urlparse(value)
        if parsed.scheme == "data":
            return value
        if parsed.scheme in {"http", "https"}:
            if tag == "a" and attribute == "href":
                return value
            raise ValidationError("tv display HTML cannot depend on an external runtime asset")
        if parsed.scheme and parsed.scheme != "file":
            return "#" if attribute == "href" else ""
        if parsed.scheme == "file":
            target = Path(unquote(parsed.path)).resolve()
        else:
            target = (source_path.parent / unquote(parsed.path)).resolve()
        if not contained_path(self.data_dir, target) or not target.is_file():
            if attribute == "href":
                return "#"
            raise ValidationError(f"tv display referenced asset not found: {value}")
        if (
            self.supported_asset_suffixes is not None
            and target.suffix.lower() not in self.supported_asset_suffixes
        ):
            if tag == "a" and attribute == "href":
                return "#"
            raise ValidationError(
                f"tv display referenced asset type is unsupported: {value}"
            )
        projected_ref = self.copy_reference(target)
        suffix = f"#{parsed.fragment}" if parsed.fragment else ""
        return f"{projected_ref}{suffix}"

    def copy_reference(self, source: Path) -> str:
        source = source.resolve()
        existing = self.mapping.get(source)
        if existing:
            return existing
        relative = source.relative_to(self.data_dir).as_posix()
        digest = hashlib.sha256(relative.encode("utf-8")).hexdigest()[:12]
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", source.name) or "asset"
        file_ref = f"assets/{digest}-{safe_name}"
        projected_ref = f"{self.public_prefix}{file_ref}"
        self.mapping[source] = projected_ref
        destination = self.public_dir / file_ref
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix.lower() in {".html", ".htm"}:
            atomic_write_text(
                destination,
                project_html(
                    source.read_text(encoding="utf-8"),
                    source_path=source,
                    context=self,
                ),
            )
        elif source.suffix.lower() == ".css":
            atomic_write_text(
                destination,
                self.rewrite_css(source.read_text(encoding="utf-8"), source),
            )
        else:
            shutil.copy2(source, destination)
        return projected_ref

    def rewrite_css(self, stylesheet: str, source_path: Path) -> str:
        pattern = re.compile(
            r"url\(\s*(?P<quote>['\"]?)(?P<value>[^)'\"]+)(?P=quote)\s*\)",
            flags=re.IGNORECASE,
        )

        def replace(match: re.Match[str]) -> str:
            value = match.group("value").strip()
            rewritten = self.rewrite_reference(
                value,
                source_path=source_path,
                tag="style-resource",
                attribute="src",
            )
            return f'url("{rewritten}")'

        return replace_oklch_colors(pattern.sub(replace, stylesheet))


class TvHtmlProjector(HTMLParser):
    def __init__(self, source_path: Path, context: ProjectionContext) -> None:
        super().__init__(convert_charrefs=False)
        self.source_path = source_path
        self.context = context
        self.output: list[str] = []
        self.drop_depth = 0
        self.script_attrs: list[tuple[str, str | None]] | None = None
        self.script_parts: list[str] = []
        self.drop_script = False

    @staticmethod
    def attribute_map(attrs: list[tuple[str, str | None]]) -> dict[str, str]:
        return {name.lower(): value or "" for name, value in attrs}

    @staticmethod
    def format_start_tag(
        tag: str, attrs: list[tuple[str, str | None]], *, closed: bool = False
    ) -> str:
        rendered = []
        for name, value in attrs:
            if value is None:
                rendered.append(name)
            else:
                rendered.append(f'{name}="{html_lib.escape(value, quote=True)}"')
        suffix = " /" if closed else ""
        attributes = f" {' '.join(rendered)}" if rendered else ""
        return f"<{tag}{attributes}{suffix}>"

    def should_drop_element(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> bool:
        values = self.attribute_map(attrs)
        classes = set(values.get("class", "").split())
        knowledge_answer_classes = {
            "knowledge-practice-answer",
            "knowledge-practice-label",
            "knowledge-practice-item-actions",
            "knowledge-practice-solution",
            "knowledge-practice-submit",
        }
        return (
            tag == "textarea"
            or "practice-answer-label" in classes
            or "practice-submit-actions" in classes
            or bool(classes & knowledge_answer_classes)
            or "data-practice-download" in values
            or "data-practice-status" in values
            or "data-knowledge-practice-panel" in values
            or "data-knowledge-practice-download" in values
            or "data-submit-answer" in values
            or "data-reveal-answer" in values
        )

    def rewrite_attrs(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> list[tuple[str, str | None]]:
        rewritten = []
        for name, value in attrs:
            if value is not None and name.lower() in {"src", "href"}:
                value = self.context.rewrite_reference(
                    value,
                    source_path=self.source_path,
                    tag=tag,
                    attribute=name.lower(),
                )
            rewritten.append((name, value))
        return rewritten

    def handle_decl(self, decl: str) -> None:
        if not self.drop_depth:
            self.output.append(f"<!{decl}>")

    def handle_comment(self, data: str) -> None:
        if not self.drop_depth and self.script_attrs is None:
            self.output.append(f"<!--{data}-->")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self.drop_depth:
            if tag not in VOID_TAGS:
                self.drop_depth += 1
            return
        if self.should_drop_element(tag, attrs):
            if tag not in VOID_TAGS:
                self.drop_depth = 1
            return
        if tag == "script":
            values = self.attribute_map(attrs)
            source = values.get("src", "")
            runtime_rewritten = False
            if (
                source.startswith(("http://", "https://"))
                and "mathjax" in source.lower()
                and self.context.math_runtime_url
            ):
                attrs = [
                    (name, self.context.math_runtime_url if name.lower() == "src" else value)
                    for name, value in attrs
                ]
                source = self.context.math_runtime_url
                runtime_rewritten = True
            self.drop_script = (
                "data-practice-config" in values
                or source.startswith("http://")
                or source.startswith("https://")
            )
            self.script_attrs = (
                attrs
                if self.drop_script or runtime_rewritten
                else self.rewrite_attrs(tag, attrs)
            )
            self.script_parts = []
            return
        rewritten = self.rewrite_attrs(tag, attrs)
        self.output.append(self.format_start_tag(tag, rewritten))

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        tag = tag.lower()
        if self.drop_depth or self.should_drop_element(tag, attrs):
            return
        self.output.append(self.format_start_tag(tag, self.rewrite_attrs(tag, attrs), closed=True))

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.drop_depth:
            self.drop_depth -= 1
            return
        if tag == "script" and self.script_attrs is not None:
            content = "".join(self.script_parts)
            drop = self.drop_script or any(
                marker in content
                for marker in (
                    "data-practice-download",
                    "data-knowledge-practice-download",
                    "downloadSubmission",
                    "data-submit-answer",
                    "data-reveal-answer",
                    "answer_submission_bundle.v1",
                )
            )
            if not drop:
                self.output.append(self.format_start_tag("script", self.script_attrs))
                self.output.append(content)
                self.output.append("</script>")
            self.script_attrs = None
            self.script_parts = []
            self.drop_script = False
            return
        self.output.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self.drop_depth:
            return
        if self.script_attrs is not None:
            self.script_parts.append(data)
        else:
            self.output.append(data)

    def handle_entityref(self, name: str) -> None:
        self.handle_data(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self.handle_data(f"&#{name};")


def project_html(
    markup: str, *, source_path: Path, context: ProjectionContext
) -> str:
    parser = TvHtmlProjector(source_path, context)
    parser.feed(markup)
    parser.close()
    projected = re.sub(r"color-mix\([^;{}]*\)", "#f7fbf5", "".join(parser.output))
    projected = replace_oklch_colors(projected)
    projected = re.sub(
        r"<html(?P<attrs>[^>]*)>",
        lambda match: f'<html{match.group("attrs")} data-tv-display="true">',
        projected,
        count=1,
        flags=re.IGNORECASE,
    )
    if "</head>" not in projected.lower():
        raise ValidationError("tv display HTML must include a head element")
    projected = re.sub(
        r"</head>",
        f"{TV_COMPATIBILITY_STYLE}\n</head>",
        projected,
        count=1,
        flags=re.IGNORECASE,
    )
    return projected


def tv_root(data_dir: Path) -> Path:
    return data_dir / TV_DISPLAY_DIR


def bundle_root(data_dir: Path) -> Path:
    return tv_root(data_dir) / "bundles"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bundle_files(root: Path) -> list[dict[str, Any]]:
    files = []
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix()
        files.append(
            {
                "path": relative,
                "mime_type": mimetypes.guess_type(path.name)[0]
                or "application/octet-stream",
                "size": path.stat().st_size,
                "sha256": file_sha256(path),
            }
        )
    return files


def bundle_fingerprint(files: list[dict[str, Any]]) -> str:
    digest = hashlib.sha256()
    for item in files:
        digest.update(item["path"].encode("utf-8"))
        digest.update(b"\0")
        digest.update(item["sha256"].encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def existing_bundle_matches(bundle_dir: Path, fingerprint: str) -> bool:
    manifest_path = bundle_dir / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version") != "tv_content_bundle.v1"
        or manifest.get("source_fingerprint") != fingerprint
    ):
        return False
    files = manifest.get("files")
    if not isinstance(files, list):
        return False
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            return False
        path = (bundle_dir / item["path"]).resolve()
        if not contained_path(bundle_dir.resolve(), path) or not path.is_file():
            return False
        if path.stat().st_size != item.get("size") or file_sha256(path) != item.get("sha256"):
            return False
    return True


def content_bundle_archive(bundle_dir: Path) -> Path:
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    bundle_id = manifest["bundle_id"]
    archive_dir = bundle_dir.parent.parent / "archives"
    archive_dir.mkdir(parents=True, exist_ok=True)
    destination = archive_dir / f"{bundle_id}.zip"
    if destination.is_file():
        return destination
    staging = archive_dir / f".{bundle_id}-{secrets.token_hex(6)}.zip"
    try:
        with zipfile.ZipFile(staging, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            paths = [bundle_dir / "manifest.json"]
            paths.extend(bundle_dir / item["path"] for item in manifest["files"])
            for path in sorted(paths, key=lambda item: item.relative_to(bundle_dir).as_posix()):
                relative = path.relative_to(bundle_dir).as_posix()
                info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, path.read_bytes())
        os.replace(staging, destination)
        return destination
    finally:
        if staging.exists():
            staging.unlink()


def build_content_bundle(
    config: dict[str, Any], *, asset_kind: str, asset_ref: str
) -> dict[str, Any]:
    data_dir = Path(config["data_dir"]).expanduser().resolve()
    source, _relative = resolve_asset(data_dir, asset_kind, asset_ref)
    bundles = bundle_root(data_dir)
    bundles.mkdir(parents=True, exist_ok=True)
    staging = bundles / f".staging-{secrets.token_hex(8)}"
    staging.mkdir()
    try:
        context = ProjectionContext(
            data_dir,
            staging,
            public_prefix="/content/",
            math_runtime_url="/runtime/mathjax/tex-svg.js",
        )
        atomic_write_text(
            staging / "index.html",
            project_html(
                source.read_text(encoding="utf-8"),
                source_path=source,
                context=context,
            ),
        )
        files = bundle_files(staging)
        fingerprint = bundle_fingerprint(files)
        bundle_id = f"tv-{asset_kind.replace('_', '-')}-{fingerprint[:16]}"
        destination = bundles / bundle_id
        reused = existing_bundle_matches(destination, fingerprint)
        if reused:
            shutil.rmtree(staging)
        else:
            manifest = {
                "schema_version": "tv_content_bundle.v1",
                "bundle_id": bundle_id,
                "revision": 1,
                "source_fingerprint": fingerprint,
                "asset_kind": asset_kind,
                "source_ref": asset_ref,
                "entrypoint": "index.html",
                "files": files,
                "capabilities": {
                    "animation": True,
                    "practice_submission": False,
                    "read_only": True,
                },
                "renderer_compatibility_version": "peter-zhou-tv-webview-v1",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            atomic_write_json(staging / "manifest.json", manifest)
            if destination.exists():
                shutil.rmtree(destination)
            os.replace(staging, destination)
        return {
            "schema_version": "tv_content_bundle_result.v1",
            "status": "bundle_ready",
            "bundle_id": bundle_id,
            "bundle_dir": str(destination.resolve()),
            "asset_kind": asset_kind,
            "asset_ref": asset_ref,
            "source_fingerprint": fingerprint,
            "reused": reused,
        }
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def build_home_hub_page(
    config: dict[str, Any], *, asset_kind: str, asset_ref: str
) -> dict[str, Any]:
    data_dir = Path(config["data_dir"]).expanduser().resolve()
    source, _relative = resolve_asset(data_dir, asset_kind, asset_ref)
    pages = tv_root(data_dir) / "home-hub-pages"
    pages.mkdir(parents=True, exist_ok=True)
    staging = pages / f".staging-{secrets.token_hex(8)}"
    staging.mkdir()
    try:
        context = ProjectionContext(
            data_dir,
            staging,
            public_prefix="",
            math_runtime_url=None,
            supported_asset_suffixes=HOME_HUB_PAGE_SUFFIXES,
        )
        atomic_write_text(
            staging / "index.html",
            project_html(
                source.read_text(encoding="utf-8"),
                source_path=source,
                context=context,
            ),
        )
        files = bundle_files(staging)
        fingerprint = bundle_fingerprint(files)
        page_id = f"home-hub-{asset_kind.replace('_', '-')}-{fingerprint[:16]}"
        destination = pages / page_id
        reused = (
            destination.is_dir()
            and not (destination / "manifest.json").exists()
            and bundle_fingerprint(bundle_files(destination)) == fingerprint
        )
        if reused:
            shutil.rmtree(staging)
        else:
            if destination.exists():
                shutil.rmtree(destination)
            os.replace(staging, destination)
        return {
            "schema_version": "home_hub_page_result.v1",
            "status": "page_ready",
            "page_id": page_id,
            "page_dir": str(destination.resolve()),
            "asset_kind": asset_kind,
            "asset_ref": asset_ref,
            "source_fingerprint": fingerprint,
            "reused": reused,
        }
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def run_home_hub(binary: str, arguments: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            [binary, *arguments],
            capture_output=True,
            text=True,
            check=False,
            timeout=HOME_HUB_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValidationError("Home Hub did not respond within 20 seconds") from exc


def show_home_hub(
    config: dict[str, Any],
    *,
    asset_kind: str,
    asset_ref: str,
    home_hub_bin: Path | None,
    hub_url: str,
    device_id: str | None,
    mode: str,
) -> dict[str, Any]:
    binary = resolve_home_hub(home_hub_bin)
    if binary is None:
        raise ValidationError("Home Hub CLI is not installed")
    selected_device = device_id
    if selected_device is None:
        devices_result = run_home_hub(binary, ["devices", "--hub-url", hub_url])
        if devices_result.returncode != 0:
            raise_home_hub_error(devices_result)
        try:
            devices = json.loads(devices_result.stdout)["devices"]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValidationError("Home Hub device response is invalid") from exc
        if not isinstance(devices, list) or len(devices) != 1:
            raise ValidationError(
                "Home Hub requires exactly one online display or an explicit device id"
            )
        selected_device = devices[0].get("identity")
        if not isinstance(selected_device, str) or not selected_device:
            raise ValidationError("Home Hub device response is invalid")
    page = build_home_hub_page(
        config,
        asset_kind=asset_kind,
        asset_ref=asset_ref,
    )
    result = run_home_hub(
        binary,
        [
            "present",
            "--hub-url",
            hub_url,
            "--publisher-id",
            "peter-zhou",
            "--device-id",
            selected_device,
            "--page",
            page["page_dir"],
            "--mode",
            mode,
        ],
    )
    if result.returncode != 0:
        raise_home_hub_error(result)
    try:
        delivered = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ValidationError("Home Hub display response is invalid") from exc
    receipt = delivered.get("receipt")
    if not isinstance(receipt, dict) or receipt.get("state") != "rendered":
        raise ValidationError("Home Hub did not confirm the television render")
    session = delivered.get("session")
    if not isinstance(session, dict) or not isinstance(session.get("identity"), str):
        raise ValidationError("Home Hub display response is invalid")
    state = {
        "schema_version": "tv_display_session.v3",
        "adapter": "home_hub",
        "session_id": session["identity"],
        "publisher_id": "peter-zhou",
        "hub_url": hub_url,
        "asset_kind": asset_kind,
        "asset_ref": asset_ref,
        "page_id": page["page_id"],
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    data_dir = Path(config["data_dir"])
    atomic_write_json(state_path(data_dir), state)
    state_path(data_dir).chmod(0o600)
    return {
        "schema_version": "tv_display_result.v1",
        "status": "display_verified",
        "mode": "home_hub",
        "asset_kind": asset_kind,
        "asset_ref": asset_ref,
        "page_id": page["page_id"],
        "bundle": {"digest": (delivered.get("bundle") or {}).get("digest")},
        "session": {
            "mode": session.get("mode"),
            "foreground": session.get("foreground"),
        },
        "receipt": {"state": receipt["state"]},
    }


def raise_home_hub_error(result: subprocess.CompletedProcess[str]) -> None:
    match = re.search(r"HOME_HUB_ERROR code=([a-z0-9_]+)", result.stderr)
    code = match.group(1) if match else "operation_failed"
    raise ValidationError(f"Home Hub display failed: {code}")


def state_path(data_dir: Path) -> Path:
    return tv_root(data_dir) / STATE_FILE_NAME


def read_state(data_dir: Path) -> dict[str, Any] | None:
    path = state_path(data_dir)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError("tv display session state is invalid") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") not in {
        "tv_display_session.v1",
        "tv_display_session.v2",
        "tv_display_session.v3",
    }:
        raise ValidationError("unsupported tv display session state")
    return payload


def read_native_client_status(adb: str, target: str) -> dict[str, Any] | None:
    result = run_adb(
        adb,
        ["-s", target, "shell", "cat", f"{NATIVE_REMOTE_ROOT}/current-status.json"],
    )
    if result.returncode != 0:
        return None
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != "peter_zhou_tv_client_status.v1"
    ):
        return None
    return payload


def wait_for_native_bundle(
    adb: str, target: str, bundle_id: str, timeout: float = 5
) -> dict[str, Any] | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        payload = read_native_client_status(adb, target)
        if payload is not None and payload.get("bundle_id") == bundle_id:
            return payload
        time.sleep(0.1)
    return None


def launch_native_client(
    adb: str, target: str, bundle_id: str, session_seconds: int
) -> bool:
    launched = run_adb(
        adb,
        [
            "-s",
            target,
            "shell",
            "am",
            "start",
            "-n",
            NATIVE_CLIENT_ACTIVITY,
            "--es",
            "bundle_id",
            bundle_id,
            "--ei",
            "session_seconds",
            str(session_seconds),
        ],
    )
    return launched.returncode == 0


def native_client_is_foreground(adb: str, target: str) -> bool:
    focused = run_adb(adb, ["-s", target, "shell", "dumpsys", "window"])
    if focused.returncode != 0:
        return False
    return any(
        "mCurrentFocus" in line and NATIVE_CLIENT_PACKAGE in line
        for line in focused.stdout.splitlines()
    )


def wait_for_native_foreground(
    adb: str, target: str, *, timeout: float = 1.0, stable_checks: int = 2
) -> bool:
    deadline = time.monotonic() + timeout
    consecutive = 0
    while time.monotonic() < deadline:
        if native_client_is_foreground(adb, target):
            consecutive += 1
            if consecutive >= stable_checks:
                return True
        else:
            consecutive = 0
        time.sleep(0.2)
    return False


def show_native(
    config: dict[str, Any], *, asset_kind: str, asset_ref: str
) -> dict[str, Any]:
    settings = display_config(config)
    bundle = build_content_bundle(
        config,
        asset_kind=asset_kind,
        asset_ref=asset_ref,
    )
    bundle_id = bundle["bundle_id"]
    archive = content_bundle_archive(Path(bundle["bundle_dir"]))
    adb = resolve_adb()
    if adb is None:
        return {
            "schema_version": "tv_display_result.v1",
            "status": "missing_adb",
            "mode": "native_webview",
            "asset_kind": asset_kind,
        }
    target = f'{settings["adapter"]["host"]}:{settings["adapter"]["adb_port"]}'
    session_seconds = int(settings["session_seconds"])
    incoming_dir = f"{NATIVE_REMOTE_ROOT}/incoming"
    remote_archive = f"{incoming_dir}/{bundle_id}.zip"
    created = run_adb(adb, ["-s", target, "shell", "mkdir", "-p", incoming_dir])
    if created.returncode != 0:
        raise ValidationError("Android TV native content inbox is unavailable")
    pushed = run_adb(adb, ["-s", target, "push", str(archive), remote_archive])
    if pushed.returncode != 0:
        raise ValidationError("Android TV native content transfer failed")
    run_adb(
        adb,
        [
            "-s",
            target,
            "shell",
            "rm",
            "-f",
            f"{NATIVE_REMOTE_ROOT}/current-status.json",
        ],
    )
    if not launch_native_client(adb, target, bundle_id, session_seconds):
        raise ValidationError("Android TV native client launch failed")
    client_status = wait_for_native_bundle(adb, target, bundle_id)
    content_ready = client_status is not None and client_status.get("state") == "display_ready"
    foreground_ready = content_ready and wait_for_native_foreground(adb, target)
    if content_ready and not foreground_ready:
        foreground_ready = (
            launch_native_client(adb, target, bundle_id, session_seconds)
            and wait_for_native_foreground(adb, target)
        )
    verified = content_ready and foreground_ready
    session_id = datetime.now(timezone.utc).strftime("tv-%Y%m%d%H%M%S-") + secrets.token_hex(4)
    state = {
        "schema_version": "tv_display_session.v2",
        "adapter": "android_tv_native",
        "session_id": session_id,
        "asset_kind": asset_kind,
        "asset_ref": asset_ref,
        "bundle_id": bundle_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    data_dir = Path(config["data_dir"])
    atomic_write_json(state_path(data_dir), state)
    state_path(data_dir).chmod(0o600)
    return {
        "schema_version": "tv_display_result.v1",
        "status": "display_verified" if verified else "launch_unverified",
        "mode": "native_webview",
        "asset_kind": asset_kind,
        "asset_ref": asset_ref,
        "session_id": session_id,
        "bundle_id": bundle_id,
        "bundle_reused": bundle["reused"],
        "tv_content_verified": verified,
    }


def available_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


def local_address_for(host: str) -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect((host, 5555))
        return str(sock.getsockname()[0])
    finally:
        sock.close()


class TvSessionHandler(BaseHTTPRequestHandler):
    root: Path
    token: str
    fetch_marker: Path
    stop_requested = False

    def log_message(self, format: str, *args: object) -> None:
        return

    def send_json(self, status: int, payload: dict[str, Any]) -> None:
        content = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def requested_relative_path(self) -> Path | None:
        parsed = urlparse(self.path)
        prefix = f"/{self.token}/"
        if not parsed.path.startswith(prefix):
            return None
        raw = unquote(parsed.path[len(prefix) :])
        relative = Path(raw)
        if not raw or relative.is_absolute() or ".." in relative.parts:
            return None
        return relative

    def do_GET(self) -> None:
        relative = self.requested_relative_path()
        if relative is None:
            self.send_error(404)
            return
        if relative == Path("__status__"):
            self.send_json(200, {"status": "active"})
            return
        target = (self.root / relative).resolve()
        if not contained_path(self.root, target) or not target.is_file():
            self.send_error(404)
            return
        content = target.read_bytes()
        if relative == Path("index.html"):
            self.fetch_marker.touch()
        self.send_response(200)
        self.send_header(
            "Content-Type",
            mimetypes.guess_type(target.name)[0] or "application/octet-stream",
        )
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self) -> None:
        relative = self.requested_relative_path()
        if relative != Path("__stop__"):
            self.send_error(404)
            return
        type(self).stop_requested = True
        self.send_json(200, {"status": "stopping"})


def serve_session(root: Path, token: str, port: int, expires_at: float) -> None:
    handler = type(
        "BoundTvSessionHandler",
        (TvSessionHandler,),
        {
            "root": root.resolve(),
            "token": token,
            "fetch_marker": root.parent / FETCH_FILE_NAME,
            "stop_requested": False,
        },
    )
    server = ThreadingHTTPServer(("", port), handler)
    server.timeout = 0.25
    atomic_write_text(root.parent / READY_FILE_NAME, str(port))
    try:
        while time.time() < expires_at and not handler.stop_requested:
            server.handle_request()
    finally:
        server.server_close()


def wait_for_file(path: Path, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return True
        time.sleep(0.05)
    return path.exists()


def request_stop(state: dict[str, Any]) -> None:
    request = Request(state["stop_url"], data=b"", method="POST")
    try:
        with urlopen(request, timeout=2) as response:
            response.read()
    except (HTTPError, URLError, TimeoutError, OSError):
        return


def stop(config: dict[str, Any]) -> dict[str, Any]:
    data_dir = Path(config["data_dir"])
    state = read_state(data_dir)
    if state is None:
        return {"schema_version": "tv_display_result.v1", "status": "inactive"}
    if state.get("adapter") == "home_hub":
        binary = resolve_home_hub()
        if binary is None:
            raise ValidationError("Home Hub CLI is not installed")
        result = run_home_hub(
            binary,
            [
                "session",
                "stop",
                "--hub-url",
                state["hub_url"],
                "--publisher-id",
                state["publisher_id"],
                "--session-id",
                state["session_id"],
            ],
        )
        if result.returncode != 0:
            raise_home_hub_error(result)
        state_path(data_dir).unlink(missing_ok=True)
        return {
            "schema_version": "tv_display_result.v1",
            "status": "stopped",
            "mode": "home_hub",
            "session_id": state["session_id"],
        }
    if state.get("adapter") == "android_tv_native":
        settings = display_config(config)
        adb = resolve_adb()
        if adb is None:
            return {
                "schema_version": "tv_display_result.v1",
                "status": "missing_adb",
                "mode": "native_webview",
            }
        target = f'{settings["adapter"]["host"]}:{settings["adapter"]["adb_port"]}'
        stopped = run_adb(
            adb,
            ["-s", target, "shell", "am", "force-stop", NATIVE_CLIENT_PACKAGE],
        )
        if stopped.returncode != 0:
            raise ValidationError("Android TV native client did not stop")
        state_path(data_dir).unlink(missing_ok=True)
        return {
            "schema_version": "tv_display_result.v1",
            "status": "stopped",
            "mode": "native_webview",
            "session_id": state["session_id"],
            "bundle_id": state["bundle_id"],
        }
    request_stop(state)
    session_dir = Path(state["session_dir"])
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        try:
            with urlopen(state["status_url"], timeout=0.2):
                time.sleep(0.05)
                continue
        except (HTTPError, URLError, TimeoutError, OSError):
            break
    path = state_path(data_dir)
    if path.exists():
        path.unlink()
    if contained_path(tv_root(data_dir).resolve(), session_dir.resolve()):
        shutil.rmtree(session_dir, ignore_errors=True)
    return {
        "schema_version": "tv_display_result.v1",
        "status": "stopped",
        "session_id": state["session_id"],
    }


def status(config: dict[str, Any]) -> dict[str, Any]:
    data_dir = Path(config["data_dir"])
    state = read_state(data_dir)
    if state is None:
        return {"schema_version": "tv_display_status.v1", "status": "inactive"}
    if state.get("adapter") == "home_hub":
        binary = resolve_home_hub()
        if binary is None:
            session_status = "missing_home_hub"
        else:
            result = run_home_hub(
                binary,
                [
                    "inspect",
                    "session",
                    "--hub-url",
                    state["hub_url"],
                    "--identity",
                    state["session_id"],
                ],
            )
            if result.returncode != 0:
                session_status = "hub_unavailable"
            else:
                try:
                    session = json.loads(result.stdout).get("session")
                except json.JSONDecodeError:
                    session = None
                session_status = (
                    "active"
                    if isinstance(session, dict) and session.get("foreground") is True
                    else "stopped"
                )
        return {
            "schema_version": "tv_display_status.v1",
            "status": session_status,
            "mode": "home_hub",
            "session_id": state["session_id"],
            "asset_kind": state["asset_kind"],
            "asset_ref": state["asset_ref"],
        }
    if state.get("adapter") == "android_tv_native":
        settings = display_config(config)
        adb = resolve_adb()
        if adb is None:
            session_status = "missing_adb"
        else:
            target = f'{settings["adapter"]["host"]}:{settings["adapter"]["adb_port"]}'
            client = read_native_client_status(adb, target)
            matches_bundle = (
                client is not None
                and client.get("bundle_id") == state.get("bundle_id")
            )
            if matches_bundle and client.get("state") == "stopped":
                session_status = "stopped"
            elif (
                matches_bundle
                and client.get("state") == "display_ready"
                and native_client_is_foreground(adb, target)
            ):
                session_status = "active"
            else:
                session_status = "stale"
        return {
            "schema_version": "tv_display_status.v1",
            "status": session_status,
            "mode": "native_webview",
            "session_id": state["session_id"],
            "asset_kind": state["asset_kind"],
            "asset_ref": state["asset_ref"],
            "bundle_id": state["bundle_id"],
        }
    try:
        expires_at = datetime.fromisoformat(state["expires_at"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValidationError("tv display session expiry is invalid") from exc
    if expires_at <= datetime.now(timezone.utc):
        session_status = "expired"
    else:
        try:
            with urlopen(state["status_url"], timeout=1) as response:
                response.read()
            session_status = "active"
        except (HTTPError, URLError, TimeoutError, OSError):
            session_status = "stale"
    return {
        "schema_version": "tv_display_status.v1",
        "status": session_status,
        "session_id": state["session_id"],
        "asset_kind": state["asset_kind"],
        "asset_ref": state["asset_ref"],
        "expires_at": state["expires_at"],
    }


def show(
    config: dict[str, Any], *, asset_kind: str, asset_ref: str
) -> dict[str, Any]:
    settings = display_config(config)
    data_dir = Path(config["data_dir"])
    source, _relative = resolve_asset(data_dir, asset_kind, asset_ref)
    ready = probe(config)
    if ready["status"] != "ready":
        return {
            "schema_version": "tv_display_result.v1",
            "status": ready["status"],
            "mode": "browser_html",
            "asset_kind": asset_kind,
        }
    if settings["adapter"]["type"] == "android_tv_native":
        return show_native(
            config,
            asset_kind=asset_kind,
            asset_ref=asset_ref,
        )
    stop(config)
    session_id = datetime.now(timezone.utc).strftime("tv-%Y%m%d%H%M%S-") + secrets.token_hex(4)
    session_dir = tv_root(data_dir) / "sessions" / session_id
    public_dir = session_dir / "public"
    public_dir.mkdir(parents=True)
    token = secrets.token_urlsafe(18)
    context = ProjectionContext(
        data_dir,
        public_dir,
        public_prefix=f"/{token}/",
    )
    atomic_write_text(
        public_dir / "index.html",
        project_html(
            source.read_text(encoding="utf-8"),
            source_path=source,
            context=context,
        ),
    )
    port = available_port()
    expires = datetime.now(timezone.utc) + timedelta(seconds=settings["session_seconds"])
    host = settings["adapter"]["host"]
    local_host = local_address_for(host)
    display_url = f"http://{local_host}:{port}/{token}/index.html"
    status_url = f"http://{local_host}:{port}/{token}/__status__"
    stop_url = f"http://{local_host}:{port}/{token}/__stop__"
    process = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "_serve",
            "--root",
            str(public_dir),
            "--token",
            token,
            "--port",
            str(port),
            "--expires-at",
            str(expires.timestamp()),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    if not wait_for_file(session_dir / READY_FILE_NAME, 2):
        process.terminate()
        raise ValidationError("tv display HTTP session did not start")
    state = {
        "schema_version": "tv_display_session.v1",
        "session_id": session_id,
        "session_dir": str(session_dir.resolve()),
        "asset_kind": asset_kind,
        "asset_ref": asset_ref,
        "display_url": display_url,
        "status_url": status_url,
        "stop_url": stop_url,
        "expires_at": expires.isoformat(),
    }
    atomic_write_json(state_path(data_dir), state)
    state_path(data_dir).chmod(0o600)

    adb = resolve_adb()
    if adb is None:
        stop(config)
        return {
            "schema_version": "tv_display_result.v1",
            "status": "missing_adb",
            "mode": "browser_html",
            "asset_kind": asset_kind,
        }
    target = f'{settings["adapter"]["host"]}:{settings["adapter"]["adb_port"]}'
    launched = run_adb(
        adb,
        [
            "-s",
            target,
            "shell",
            "am",
            "start",
            "-W",
            "-a",
            VIEW_ACTION,
            "-d",
            display_url,
        ],
    )
    if launched.returncode != 0:
        stop(config)
        raise ValidationError("Android TV browser launch failed")
    tv_fetch_verified = wait_for_file(session_dir / FETCH_FILE_NAME, 5)
    return {
        "schema_version": "tv_display_result.v1",
        "status": "display_verified" if tv_fetch_verified else "launch_unverified",
        "mode": "browser_html",
        "asset_kind": asset_kind,
        "asset_ref": asset_ref,
        "session_id": session_id,
        "display_url": display_url,
        "expires_at": expires.isoformat(),
        "tv_fetch_verified": tv_fetch_verified,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Display Peter Zhou assets on a television.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    probe_parser = subparsers.add_parser("probe")
    probe_parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    probe_parser.add_argument("--json", action="store_true")
    show_parser = subparsers.add_parser("show")
    show_parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    show_parser.add_argument(
        "--asset-kind",
        choices=("dashboard", "explanation", "knowledge_courseware"),
        required=True,
    )
    show_parser.add_argument("--asset-ref", required=True)
    show_parser.add_argument("--json", action="store_true")
    bundle_parser = subparsers.add_parser("build-bundle")
    bundle_parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    bundle_parser.add_argument(
        "--asset-kind",
        choices=("dashboard", "explanation", "knowledge_courseware"),
        required=True,
    )
    bundle_parser.add_argument("--asset-ref", required=True)
    bundle_parser.add_argument("--json", action="store_true")
    home_hub_page_parser = subparsers.add_parser("build-home-hub-page")
    home_hub_page_parser.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG_PATH
    )
    home_hub_page_parser.add_argument(
        "--asset-kind",
        choices=("dashboard", "explanation", "knowledge_courseware"),
        required=True,
    )
    home_hub_page_parser.add_argument("--asset-ref", required=True)
    home_hub_page_parser.add_argument("--json", action="store_true")
    home_hub_show_parser = subparsers.add_parser("show-home-hub")
    home_hub_show_parser.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG_PATH
    )
    home_hub_show_parser.add_argument(
        "--asset-kind",
        choices=("dashboard", "explanation", "knowledge_courseware"),
        required=True,
    )
    home_hub_show_parser.add_argument("--asset-ref", required=True)
    home_hub_show_parser.add_argument("--home-hub-bin", type=Path)
    home_hub_show_parser.add_argument("--hub-url", required=True)
    home_hub_show_parser.add_argument("--device-id")
    home_hub_show_parser.add_argument(
        "--mode", choices=("replace", "temporary", "if_idle"), default="replace"
    )
    home_hub_show_parser.add_argument("--json", action="store_true")
    stop_parser = subparsers.add_parser("stop")
    stop_parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    stop_parser.add_argument("--json", action="store_true")
    status_parser = subparsers.add_parser("status")
    status_parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    status_parser.add_argument("--json", action="store_true")
    serve_parser = subparsers.add_parser("_serve", help=argparse.SUPPRESS)
    serve_parser.add_argument("--root", type=Path, required=True)
    serve_parser.add_argument("--token", required=True)
    serve_parser.add_argument("--port", type=int, required=True)
    serve_parser.add_argument("--expires-at", type=float, required=True)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "_serve":
        serve_session(args.root, args.token, args.port, args.expires_at)
        return 0
    try:
        config = load_config(args.config)
        if args.command == "probe":
            payload = probe(config)
        elif args.command == "build-bundle":
            payload = build_content_bundle(
                config,
                asset_kind=args.asset_kind,
                asset_ref=args.asset_ref,
            )
        elif args.command == "build-home-hub-page":
            payload = build_home_hub_page(
                config,
                asset_kind=args.asset_kind,
                asset_ref=args.asset_ref,
            )
        elif args.command == "show-home-hub":
            payload = show_home_hub(
                config,
                asset_kind=args.asset_kind,
                asset_ref=args.asset_ref,
                home_hub_bin=args.home_hub_bin,
                hub_url=args.hub_url,
                device_id=args.device_id,
                mode=args.mode,
            )
        elif args.command == "show":
            payload = show(
                config,
                asset_kind=args.asset_kind,
                asset_ref=args.asset_ref,
            )
        elif args.command == "stop":
            payload = stop(config)
        elif args.command == "status":
            payload = status(config)
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"tv-display: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
