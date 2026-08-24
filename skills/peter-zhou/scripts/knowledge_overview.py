#!/usr/bin/env python3
"""Generate reusable knowledge pages and on-demand overview reports."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from json_store import atomic_write_json, load_store
from mastery import is_currently_mastered, mastery_score, needs_repeat_correction
from validate_record import (
    ValidationError,
    validate_correction_paper,
    validate_raw_mistake,
    validate_source_document,
    validate_subject,
)


SKILL_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = SKILL_ROOT / "templates" / "knowledge-page.html"
KNOWLEDGE_RECOMMENDATION_THRESHOLD = 2


def normalize_tag(tag: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", tag.lower()).strip("-")
    if not normalized:
        normalized = f"tag-{hashlib.sha1(tag.encode('utf-8')).hexdigest()[:12]}"
    return normalized


def mistake_store_paths(data_dir: Path) -> list[Path]:
    mistake_dir = data_dir / "mistake-bank"
    if not mistake_dir.exists():
        return []
    return sorted(mistake_dir.glob("*.json"))


def load_all_mistakes(data_dir: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in mistake_store_paths(data_dir):
        for record in load_store(path):
            validate_raw_mistake(record)
            records.append(record)
    return records


def is_mastered(record: dict[str, Any]) -> bool:
    return is_currently_mastered(record)


def related_wrong_questions(data_dir: Path, subject: str, tag: str) -> list[dict[str, Any]]:
    normalized = normalize_tag(tag)
    related = []
    for record in load_all_mistakes(data_dir):
        if record["subject"] != subject or not record["is_wrong"]:
            continue
        if any(normalize_tag(item["tag"]) == normalized for item in record["knowledge_tags"]):
            related.append(record)
    return sorted(related, key=lambda record: record["wrong_question_id"])


def knowledge_index_path(data_dir: Path) -> Path:
    return data_dir / "knowledge-pages" / "index.json"


def load_knowledge_index(data_dir: Path) -> list[dict[str, Any]]:
    rows = []
    for item in load_store(knowledge_index_path(data_dir)):
        if not isinstance(item, dict):
            raise ValidationError("knowledge page index entries must be objects")
        validate_subject(str(item.get("subject", "")))
        for field in ["tag", "normalized_tag", "html_ref", "generated_at", "status"]:
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValidationError(f"knowledge page index {field} must be a non-empty string")
        if not isinstance(item.get("source_wrong_question_ids"), list):
            raise ValidationError("knowledge page index source_wrong_question_ids must be a list")
        rows.append(item)
    return rows


def find_index_entry(data_dir: Path, subject: str, normalized_tag: str) -> dict[str, Any] | None:
    for item in load_knowledge_index(data_dir):
        if item["subject"] == subject and item["normalized_tag"] == normalized_tag:
            return item
    return None


def upsert_knowledge_index_entry(data_dir: Path, entry: dict[str, Any]) -> Path:
    index_path = knowledge_index_path(data_dir)
    rows = load_knowledge_index(data_dir)
    updated = False
    next_rows = []
    for item in rows:
        if item["subject"] == entry["subject"] and item["normalized_tag"] == entry["normalized_tag"]:
            next_rows.append(entry)
            updated = True
        else:
            next_rows.append(item)
    if not updated:
        next_rows.append(entry)
    atomic_write_json(index_path, next_rows)
    return index_path


def render_knowledge_body(subject: str, tag: str, related: list[dict[str, Any]]) -> str:
    escaped_tag = html.escape(tag)
    if related:
        anchor = related[0]
        anchor_text = (
            f"Start from {html.escape(anchor['wrong_question_id'])} "
            f"({html.escape(anchor['question_number'])}): "
            f"{html.escape(anchor.get('original_question') or 'Original question text is unavailable.')}"
        )
    else:
        anchor_text = f"No related wrong question is available yet. Use {escaped_tag} as the anchor concept."

    related_items = "".join(
        "<li>"
        f"<strong>{html.escape(record['wrong_question_id'])}</strong> "
        f"({html.escape(record['question_number'])})"
        f"<br>question: {html.escape(record.get('original_question') or '')}"
        f"<br>student answer: {html.escape(record.get('student_answer') or '')}"
        f"<br>correct answer: {html.escape(record.get('correct_answer') or '')}"
        f"<br>mistake analysis: {html.escape(record.get('simple_mistake_analysis') or '')}"
        "</li>"
        for record in related
    ) or "<li>No related wrong questions yet.</li>"
    return f"""
    <section>
      <h2>problem-anchor</h2>
      <p>{anchor_text}</p>
    </section>
    <section>
      <h2>first-principles</h2>
      <p>Break {escaped_tag} down to the smallest ideas: what the symbols or words mean, what operation or grammar choice is allowed, and how to verify the result against the question.</p>
    </section>
    <section>
      <h2>concept-decomposition</h2>
      <ol>
        <li>Name the exact target: {escaped_tag}.</li>
        <li>Separate the surface wording from the underlying rule.</li>
        <li>Apply the rule step by step before choosing or writing the answer.</li>
        <li>Check the answer against the original wording, unit, or sentence meaning.</li>
      </ol>
    </section>
    <section>
      <h2>prerequisites</h2>
      <p>Review the vocabulary, basic facts, notation, and representation that make this rule usable without guessing.</p>
    </section>
    <section>
      <h2>common-error-diagnosis</h2>
      <ul>{related_items}</ul>
    </section>
    <section>
      <h2>scaffolded-example</h2>
      <p>Work the anchor question once with all hints visible, then cover the answer and explain the rule aloud before trying the same pattern with one changed number, word, or condition.</p>
    </section>
    <section>
      <h2>ConcepTest</h2>
      <p>Before solving, choose which principle applies and explain why a tempting shortcut would produce the wrong answer.</p>
    </section>
    <section>
      <h2>transfer-question</h2>
      <p>Create one new problem with the same rule but a different surface form. The student must write the rule used before giving the final answer.</p>
    </section>
    <section>
      <h2>related wrong questions</h2>
      <ul>{related_items}</ul>
    </section>
    """


def render_template(title: str, meta: str, body: str) -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    markup = (
        template.replace("{{title}}", html.escape(title))
        .replace("{{meta}}", html.escape(meta))
        .replace("{{body}}", body)
    )
    if "{{" in markup or "}}" in markup:
        raise ValidationError("knowledge page contains unresolved placeholders")
    return markup


def generate_knowledge_page(
    data_dir: Path,
    subject: str,
    tag: str,
    refresh: bool = False,
    now: str = "",
) -> dict[str, Any]:
    validate_subject(subject)
    normalized = normalize_tag(tag)
    generated_at = now or datetime.now(timezone.utc).isoformat()
    page_ref = f"knowledge-pages/{subject}/{normalized}/index.html"
    page_path = data_dir / page_ref
    archived = find_index_entry(data_dir, subject, normalized)
    if archived and page_path.exists() and not refresh:
        return {
            "reused": True,
            "page_ref": archived["html_ref"],
            "page_path": str(data_dir / archived["html_ref"]),
            "index_path": str(knowledge_index_path(data_dir)),
        }

    related = related_wrong_questions(data_dir, subject, tag)
    body = render_knowledge_body(subject, tag, related)
    markup = render_template(
        f"{subject} / {tag}",
        "Reusable Peter Zhou knowledge page. No learning-session tracking is created.",
        body,
    )
    page_path.parent.mkdir(parents=True, exist_ok=True)
    page_path.write_text(markup, encoding="utf-8")
    atomic_write_json(
        page_path.parent / "metadata.json",
        {
            "subject": subject,
            "tag": tag,
            "normalized_tag": normalized,
            "related_wrong_question_ids": [record["wrong_question_id"] for record in related],
        },
    )
    index_path = upsert_knowledge_index_entry(
        data_dir,
        {
            "subject": subject,
            "tag": tag,
            "normalized_tag": normalized,
            "html_ref": page_ref,
            "generated_at": generated_at,
            "source_wrong_question_ids": [record["wrong_question_id"] for record in related],
            "status": "generated",
        },
    )
    return {"reused": False, "page_ref": page_ref, "page_path": str(page_path), "index_path": str(index_path)}


def subject_breakdown(records: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    subjects: dict[str, dict[str, int]] = {}
    for record in records:
        bucket = subjects.setdefault(record["subject"], {"wrong_count": 0, "mastered_count": 0, "unmastered_count": 0})
        bucket["wrong_count"] += 1
        if is_mastered(record):
            bucket["mastered_count"] += 1
        else:
            bucket["unmastered_count"] += 1
    return subjects


def weak_tags(records: list[dict[str, Any]], top_n: int) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    display: dict[tuple[str, str], str] = {}
    for record in records:
        for item in record["knowledge_tags"]:
            key = (record["subject"], normalize_tag(item["tag"]))
            grouped.setdefault(key, []).append(record)
            display.setdefault(key, item["tag"])

    rows = []
    for (subject, normalized), tag_records in grouped.items():
        scores = [mastery_score(record) for record in tag_records]
        mastered = sum(1 for record in tag_records if is_mastered(record))
        unmastered = len(tag_records) - mastered
        rows.append(
            {
                "subject": subject,
                "tag": display[(subject, normalized)],
                "normalized_tag": normalized,
                "wrong_count": len(tag_records),
                "mastered_count": mastered,
                "unmastered_count": unmastered,
                "tag_mastery": min(1.0, sum(scores) / len(scores)) if scores else 0,
            }
        )
    return sorted(rows, key=lambda row: (-row["unmastered_count"], row["tag_mastery"], -row["wrong_count"]))[:top_n]


def correction_candidates(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for record in records:
        score = mastery_score(record)
        if is_mastered(record):
            continue
        rows.append(
            {
                "wrong_question_id": record["wrong_question_id"],
                "subject": record["subject"],
                "question_number": record["question_number"],
                "mastery_score": score,
                "needs_repeat_correction": needs_repeat_correction(record),
            }
        )
    return sorted(
        rows,
        key=lambda row: (
            0 if row["needs_repeat_correction"] else 1,
            row["mastery_score"],
            row["wrong_question_id"],
        ),
    )


def knowledge_page_recommendations(data_dir: Path, records: list[dict[str, Any]], top_n: int) -> list[dict[str, Any]]:
    recommendations = []
    for tag_row in weak_tags(records, top_n):
        if tag_row["wrong_count"] < KNOWLEDGE_RECOMMENDATION_THRESHOLD and tag_row["unmastered_count"] <= 0:
            continue
        archived = find_index_entry(data_dir, tag_row["subject"], tag_row["normalized_tag"])
        recommendations.append(
            {
                "subject": tag_row["subject"],
                "tag": tag_row["tag"],
                "normalized_tag": tag_row["normalized_tag"],
                "wrong_count": tag_row["wrong_count"],
                "unmastered_count": tag_row["unmastered_count"],
                "status": "archived" if archived else "recommended",
                "html_ref": archived["html_ref"] if archived else None,
                "confirmation_required": archived is None,
                "reason": (
                    "已有知识点系统学习页，可直接复用。"
                    if archived
                    else "该知识点出现多次或仍未掌握，建议确认后生成系统学习页。"
                ),
            }
        )
    return recommendations


def recent_sources(data_dir: Path) -> list[dict[str, Any]]:
    rows = []
    for source in load_store(data_dir / "source-documents.json"):
        validate_source_document(source)
        rows.append(source)
    return sorted(rows, key=lambda row: (row.get("processed_at") or row.get("confirmed_at") or row.get("paper_date") or ""), reverse=True)


def recent_correction_papers(data_dir: Path) -> list[dict[str, Any]]:
    rows = []
    for paper in load_store(data_dir / "correction-papers" / "index.json"):
        validate_correction_paper(paper)
        rows.append(paper)
    return sorted(rows, key=lambda row: row.get("generated_at", ""), reverse=True)


def overview_report(data_dir: Path, top_n: int) -> dict[str, Any]:
    records = [record for record in load_all_mistakes(data_dir) if record["is_wrong"]]
    total = len(records)
    mastered = sum(1 for record in records if is_mastered(record))
    unmastered = total - mastered
    return {
        "total_wrong_count": total,
        "mastered_wrong_count": mastered,
        "unmastered_wrong_count": unmastered,
        "total_mastery_score": round(sum(mastery_score(record) for record in records), 2),
        "repeat_correction_count": sum(
            1 for record in records if needs_repeat_correction(record)
        ),
        "learning_progress": mastered / total if total else 0,
        "subjects": subject_breakdown(records),
        "weak_tags": weak_tags(records, top_n),
        "knowledge_page_recommendations": knowledge_page_recommendations(data_dir, records, top_n),
        "correction_candidates": correction_candidates(records),
        "recent_sources": recent_sources(data_dir),
        "recent_correction_papers": recent_correction_papers(data_dir),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Peter Zhou knowledge pages and overview reports.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    page = subparsers.add_parser("knowledge-page", help="generate or reuse a KnowledgePage")
    page.add_argument("--data-dir", required=True, type=Path)
    page.add_argument("--subject", required=True)
    page.add_argument("--tag", required=True)
    page.add_argument("--refresh", action="store_true", help="regenerate even if an archived page exists")
    page.add_argument("--now", default="")
    page.add_argument("--json", action="store_true")

    overview = subparsers.add_parser("overview", help="compute an on-demand overview report")
    overview.add_argument("--data-dir", required=True, type=Path)
    overview.add_argument("--top-n", type=int, default=5)
    overview.add_argument("--json", action="store_true")

    args = parser.parse_args()
    try:
        if args.command == "knowledge-page":
            summary = generate_knowledge_page(args.data_dir, args.subject, args.tag, args.refresh, args.now)
        elif args.command == "overview":
            summary = overview_report(args.data_dir, args.top_n)
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"knowledge-overview: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
