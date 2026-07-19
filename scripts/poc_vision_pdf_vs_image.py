#!/usr/bin/env python3
"""POC runner for PDF-vs-image vision model inputs.

This script intentionally reads API keys only from environment variables.
It never stores or prints secret values.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PROMPT = """你是试卷批改识别助手。只根据图片中的老师批改标记识别错题。

任务：
1. 找出被老师红笔打叉或明确判错的题号。
2. 提取每道错题的学生答案。
3. 不需要推导正确答案。
4. 如果答案被红笔遮挡或不确定，标记 needs_review=true 并说明原因。

输出 JSON：
{
  "wrong_questions": [
    {
      "question_number": "",
      "student_answer": "",
      "evidence": "",
      "confidence": "high|medium|low",
      "needs_review": true
    }
  ],
  "not_wrong_or_checked": [],
  "unclear": []
}
"""


@dataclass(frozen=True)
class Provider:
    name: str
    base_url_env: str
    default_base_url: str
    key_env: str
    model_env: str
    default_model: str


PROVIDERS = [
    Provider(
        name="ark_doubao",
        base_url_env="ARK_BASE_URL",
        default_base_url="https://ark.cn-beijing.volces.com/api/v3",
        key_env="ARK_API_KEY",
        model_env="ARK_DOUBAO_MODEL",
        default_model="doubao-seed-2.0-pro",
    ),
    Provider(
        name="ark_minimax_m3",
        base_url_env="ARK_BASE_URL",
        default_base_url="https://ark.cn-beijing.volces.com/api/v3",
        key_env="ARK_API_KEY",
        model_env="ARK_MINIMAX_MODEL",
        default_model="minimax-m3",
    ),
    Provider(
        name="dashscope_qwen",
        base_url_env="DASHSCOPE_BASE_URL",
        default_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        key_env="DASHSCOPE_API_KEY",
        model_env="DASHSCOPE_MODEL",
        default_model="qwen3.6-plus",
    ),
]


def run(cmd: list[str], cwd: Path | None = None) -> str:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return proc.stdout


def render_pdf(pdf_path: Path, out_dir: Path, dpi: int) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = out_dir / "page"
    run(["pdftoppm", "-r", str(dpi), "-png", str(pdf_path), str(prefix)])
    return sorted(out_dir.glob("page-*.png"))


def data_url(path: Path, mime: str) -> str:
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def chat_payload(model: str, prompt: str, urls: list[str], mode: str, max_tokens: int) -> dict[str, Any]:
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    for url in urls:
        if mode == "pdf-as-image-url":
            content.append({"type": "image_url", "image_url": {"url": url}})
        else:
            content.append({"type": "image_url", "image_url": {"url": url}})
    return {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0,
        "max_tokens": max_tokens,
    }


def post_json(url: str, api_key: str, payload: dict[str, Any], timeout: int) -> tuple[int, str]:
    req = urllib.request.Request(
        url=url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        return 0, f"{type(exc).__name__}: {exc}"


def provider_run(
    provider: Provider,
    image_paths: list[Path],
    pdf_path: Path,
    out_dir: Path,
    timeout: int,
    dry_run: bool,
    secrets: dict[str, str],
    selected_tests: set[str],
    max_tokens: int,
) -> list[dict[str, Any]]:
    base_url = secrets.get(provider.base_url_env) or os.getenv(provider.base_url_env, provider.default_base_url)
    base_url = base_url.rstrip("/")
    model = secrets.get(provider.model_env) or os.getenv(provider.model_env, provider.default_model)
    api_key = secrets.get(provider.key_env) or os.getenv(provider.key_env)
    endpoint = f"{base_url}/chat/completions"
    records: list[dict[str, Any]] = []

    tests = [
        (
            "rendered-png-pages",
            [data_url(p, "image/png") for p in image_paths],
            "image-url",
        ),
        (
            "direct-pdf-data-url",
            [data_url(pdf_path, "application/pdf")],
            "pdf-as-image-url",
        ),
    ]

    for test_name, urls, mode in tests:
        if selected_tests and test_name not in selected_tests:
            continue
        record: dict[str, Any] = {
            "provider": provider.name,
            "test": test_name,
            "base_url": base_url,
            "model": model,
            "key_env": provider.key_env,
            "status": "skipped",
            "timestamp": int(time.time()),
        }
        if not api_key:
            record["reason"] = f"{provider.key_env} is not set"
        elif dry_run:
            record["reason"] = "dry-run"
        else:
            payload = chat_payload(model, PROMPT, urls, mode, max_tokens)
            status, text = post_json(endpoint, api_key, payload, timeout)
            record["http_status"] = status
            record["response_preview"] = text[:4000]
            record["status"] = "ok" if 200 <= status < 300 else "failed"
        records.append(record)
    return records


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", required=True, type=Path)
    parser.add_argument("--out", default=Path("tmp/poc/vision_pdf_vs_image"), type=Path)
    parser.add_argument("--dpi", default=220, type=int)
    parser.add_argument("--timeout", default=120, type=int)
    parser.add_argument("--max-tokens", default=1500, type=int)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--provider", action="append", help="Provider name to run; can be passed multiple times.")
    parser.add_argument("--test", action="append", help="Test name to run; can be passed multiple times.")
    parser.add_argument(
        "--secrets-stdin",
        action="store_true",
        help="Read a JSON object with API keys/base URLs from stdin; values are not printed or stored.",
    )
    args = parser.parse_args()

    pdf_path = args.pdf.expanduser().resolve()
    out_dir = args.out.resolve()
    image_dir = out_dir / "pages"
    result_path = out_dir / "results.jsonl"

    if not pdf_path.exists():
        print(f"PDF not found: {pdf_path}", file=sys.stderr)
        return 2

    images = render_pdf(pdf_path, image_dir, args.dpi)
    if not images:
        print("No rendered pages found", file=sys.stderr)
        return 3

    secrets: dict[str, str] = {}
    if args.secrets_stdin:
        raw = sys.stdin.readline()
        if raw.strip():
            loaded = json.loads(raw)
            if not isinstance(loaded, dict):
                print("--secrets-stdin expects a JSON object", file=sys.stderr)
                return 4
            secrets = {str(k): str(v) for k, v in loaded.items() if v}

    out_dir.mkdir(parents=True, exist_ok=True)
    selected_providers = set(args.provider or [])
    selected_tests = set(args.test or [])
    all_records: list[dict[str, Any]] = []
    for provider in PROVIDERS:
        if selected_providers and provider.name not in selected_providers:
            continue
        records = provider_run(
            provider,
            images,
            pdf_path,
            out_dir,
            args.timeout,
            args.dry_run,
            secrets,
            selected_tests,
            args.max_tokens,
        )
        all_records.extend(records)
        with result_path.open("a", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(f"Rendered pages: {len(images)}")
    for image in images:
        print(f"- {image}")
    print(f"Results: {result_path}")
    print("Secret values were not printed or stored.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
