#!/usr/bin/env python3
"""Build system-level knowledge learning contexts from mistake-bank evidence."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from graph_lesson import GraphLessonError, build_graph_lesson_blueprint
from json_store import atomic_write_json, atomic_write_text, load_store
from math_rendering import render_html_math
from validate_record import (
    ValidationError,
    validate_knowledge_module_context,
    validate_learning_profile,
    validate_raw_mistake,
    validate_subject,
)


SKILL_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = SKILL_ROOT / "templates" / "knowledge-module.html"
COURSEWARE_TEMPLATE_PATH = SKILL_ROOT / "templates" / "knowledge-module-courseware.html"
COURSEWARE_ASSET_DIR = SKILL_ROOT / "assets" / "courseware"
COURSEWARE_ASSETS = [
    "peter-zhou-section-hints.css",
    "peter-zhou-section-hints.js",
    "peter-zhou-tutor-card.css",
    "peter-zhou-tutor-card.js",
]
TEACHANY_SOURCE_DIR = SKILL_ROOT / "references" / "teachany-source"
TEACHANY_SOURCE_MANIFEST = TEACHANY_SOURCE_DIR / "manifest.json"
TEACHANY_PHASE1_PATH = TEACHANY_SOURCE_DIR / "references" / "phase1-checklist.md"
TEACHANY_COURSE_SKELETON_PATH = TEACHANY_SOURCE_DIR / "templates" / "course-skeleton-v2.html"
TEACHANY_CONTENT_TEMPLATE_PATH = TEACHANY_SOURCE_DIR / "templates" / "content-section-templates-v2.html"
KNOWLEDGE_EVIDENCE_MIN_CONFIDENCE = 0.70


def normalize_topic(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    if normalized and re.search(r"[a-z]", normalized):
        return normalized
    return f"topic-{hashlib.sha1(value.encode('utf-8')).hexdigest()[:12]}"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_teachany_source_manifest() -> dict[str, Any]:
    if not TEACHANY_SOURCE_MANIFEST.exists():
        raise ValidationError(f"missing TeachAny source manifest: {TEACHANY_SOURCE_MANIFEST}")
    try:
        manifest = json.loads(TEACHANY_SOURCE_MANIFEST.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid TeachAny source manifest JSON: {exc}") from exc
    if manifest.get("schema_version") != "teachany_source_manifest.v1":
        raise ValidationError("TeachAny source manifest schema_version must be teachany_source_manifest.v1")
    if manifest.get("license") != "MIT":
        raise ValidationError("TeachAny vendored source manifest must declare MIT license")
    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets:
        raise ValidationError("TeachAny source manifest assets must be a non-empty list")
    return manifest


def audited_teachany_source_asset(manifest_asset: dict[str, Any]) -> dict[str, Any]:
    required = ["path", "upstream_path", "role", "copy_mode", "sha256"]
    missing_fields = [field for field in required if not manifest_asset.get(field)]
    if missing_fields:
        raise ValidationError(f"TeachAny source asset is missing fields: {', '.join(missing_fields)}")
    if manifest_asset["copy_mode"] != "verbatim":
        raise ValidationError(f"TeachAny source asset must use copy_mode=verbatim: {manifest_asset['path']}")
    relative_path = Path(str(manifest_asset["path"]))
    if relative_path.is_absolute() or ".." in relative_path.parts:
        raise ValidationError(f"TeachAny source asset path must stay inside source dir: {manifest_asset['path']}")
    asset_path = (TEACHANY_SOURCE_DIR / relative_path).resolve()
    if not asset_path.is_relative_to(TEACHANY_SOURCE_DIR.resolve()):
        raise ValidationError(f"TeachAny source asset path escapes source dir: {manifest_asset['path']}")
    if not asset_path.exists():
        raise ValidationError(f"missing TeachAny source asset: {manifest_asset['path']}")
    actual_sha256 = sha256_file(asset_path)
    expected_sha256 = str(manifest_asset["sha256"])
    if actual_sha256 != expected_sha256:
        raise ValidationError(
            f"TeachAny source asset hash mismatch: {manifest_asset['path']} "
            f"expected={expected_sha256} actual={actual_sha256}"
        )
    return {
        "path": str(manifest_asset["path"]),
        "upstream_path": str(manifest_asset["upstream_path"]),
        "role": str(manifest_asset["role"]),
        "copy_mode": str(manifest_asset["copy_mode"]),
        "sha256": actual_sha256,
    }


def teachany_section_key(title: str) -> str:
    if "前测" in title:
        return "pretest"
    if "核心模块" in title:
        return "core_module"
    if "Worked Example" in title or "脚手架" in title:
        return "scaffold"
    if "ConcepTest" in title:
        return "conceptest"
    if "Canvas 主交互" in title or "主交互" in title:
        return "main_interaction"
    if "探究记录" in title:
        return "inquiry_record"
    if "自适应分支" in title:
        return "adaptive_branches"
    if "综合任务" in title:
        return "synthesis"
    if "后测" in title:
        return "posttest"
    if "小结" in title:
        return "summary"
    return normalize_topic(title)


def teachany_required_marker(section_key: str, block: str) -> str:
    marker_candidates = {
        "pretest": 'data-feedback-for="pretest"',
        "core_module": "{{MODULE_1_AND}}",
        "scaffold": "{{WORKED_EXAMPLE_FULL}}",
        "conceptest": 'data-conceptest="true"',
        "main_interaction": "wide-canvas",
        "inquiry_record": "hypothesis-input",
        "adaptive_branches": 'data-adaptive-branches="true"',
        "synthesis": "Level 1",
        "posttest": 'data-feedback-for="posttest"',
        "summary": "{{SUMMARY_ANSWER_TO_ANCHOR}}",
    }
    marker = marker_candidates.get(section_key, "")
    return marker if marker and marker in block else marker


def extract_teachany_content_section_contracts() -> list[dict[str, Any]]:
    template = TEACHANY_CONTENT_TEMPLATE_PATH.read_text(encoding="utf-8")
    parts = re.split(r"<!--\s*=+\s*\n\s*(\d+)\.\s*(.*?)\s*\n=+\s*-->", template, flags=re.S)
    contracts: list[dict[str, Any]] = []
    for index in range(1, len(parts), 3):
        number = int(parts[index])
        title = re.sub(r"\s+", " ", parts[index + 1]).strip()
        section_block = parts[index + 2].split("</section>", 1)[0] + "</section>"
        page_type_match = re.search(r'data-page-type="([^"]+)"', section_block)
        tsh_match = re.search(r'data-tsh="([^"]+)"', section_block)
        section_key = teachany_section_key(title)
        contracts.append(
            {
                "source_number": number,
                "source_title": title,
                "section_key": section_key,
                "page_type": page_type_match.group(1) if page_type_match else "",
                "required_marker": teachany_required_marker(section_key, section_block),
                "has_section_hint": bool(tsh_match),
                "required_for_review": section_key != "inquiry_record",
            }
        )
    if len(contracts) < 9:
        raise ValidationError("TeachAny content section template contracts could not be extracted")
    return contracts


def extract_teachany_source_contracts() -> dict[str, Any]:
    phase1 = TEACHANY_PHASE1_PATH.read_text(encoding="utf-8")
    skeleton = TEACHANY_COURSE_SKELETON_PATH.read_text(encoding="utf-8")
    template_version_match = re.search(r'teachany-template-version"\s+content="([^"]+)"', skeleton)
    phase1_required_fields = [
        "lesson_type",
        "learner_context",
        "abt",
        "problem_anchors",
        "main_interaction",
        "section_order",
        "bloom_coverage",
        "conceptest",
        "adaptive_branches",
    ]
    required_signals = ["课型", "ABT 三句话", "问题锚点", "核心交互", "Bloom 覆盖", "自适应四路分支"]
    missing_signals = [signal for signal in required_signals if signal not in phase1]
    if missing_signals:
        raise ValidationError(f"TeachAny Phase 1 checklist missing expected signals: {', '.join(missing_signals)}")
    return {
        "phase1": {
            "template_ref": "references/phase1-checklist.md",
            "requires_abt": "ABT 三句话" in phase1,
            "required_contract_fields": phase1_required_fields,
            "blocked_rule_count": phase1.count("- "),
        },
        "skeleton": {
            "template_ref": "templates/course-skeleton-v2.html",
            "template_version": template_version_match.group(1) if template_version_match else "",
            "requires_slide_pages": "slide-page" in skeleton,
            "requires_progress": "slide-progress" in skeleton or "progress" in skeleton,
            "supports_play_mode": "play-mode" in skeleton,
        },
        "content_sections": extract_teachany_content_section_contracts(),
    }


def audit_teachany_source_assets() -> dict[str, Any]:
    manifest = load_teachany_source_manifest()
    license_path = TEACHANY_SOURCE_DIR / "LICENSE"
    if not license_path.exists() or "MIT License" not in license_path.read_text(encoding="utf-8"):
        raise ValidationError("TeachAny vendored source LICENSE must contain MIT License")
    assets = [audited_teachany_source_asset(asset) for asset in manifest["assets"]]
    paths = [asset["path"] for asset in assets]
    duplicate_paths = sorted({path for path in paths if paths.count(path) > 1})
    if duplicate_paths:
        raise ValidationError(f"TeachAny source manifest has duplicate paths: {', '.join(duplicate_paths)}")
    return {
        "ok": True,
        "schema_version": manifest["schema_version"],
        "source": manifest.get("source", ""),
        "upstream_root": manifest.get("upstream_root", ""),
        "license": manifest["license"],
        "manifest_path": str(TEACHANY_SOURCE_MANIFEST),
        "source_dir": str(TEACHANY_SOURCE_DIR),
        "asset_count": len(assets),
        "assets": assets,
        "source_contracts": extract_teachany_source_contracts(),
        "passed_checks": [
            "manifest_schema",
            "license",
            "asset_paths",
            "copy_mode",
            "sha256",
            "source_contracts",
        ],
    }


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


def normalize_match_key(value: str) -> str:
    return re.sub(r"\s+", "", value).lower()


def related_wrong_questions(data_dir: Path, subject: str, tags: list[str], system_topic: str) -> list[dict[str, Any]]:
    tag_keys = {normalize_match_key(tag) for tag in tags}
    topic_key = normalize_match_key(system_topic)
    related = []
    for record in load_all_mistakes(data_dir):
        if record["subject"] != subject or not record["is_wrong"]:
            continue
        record_tags = {normalize_match_key(item["tag"]) for item in record["knowledge_tags"]}
        if record_tags & tag_keys:
            related.append(record)
            continue
        if not tag_keys and any(tag_key and tag_key in topic_key for tag_key in record_tags):
            related.append(record)
    return sorted(related, key=lambda record: record["wrong_question_id"])


def curated_wrong_questions(data_dir: Path, subject: str, wrong_question_ids: list[str]) -> list[dict[str, Any]]:
    records_by_id = {record["wrong_question_id"]: record for record in load_all_mistakes(data_dir)}
    selected = []
    for wrong_id in wrong_question_ids:
        record = records_by_id.get(wrong_id)
        if record is None:
            raise ValidationError(f"wrong question not found: {wrong_id}")
        if record["subject"] != subject:
            raise ValidationError(f"wrong question subject mismatch: {wrong_id}")
        if not record["is_wrong"]:
            raise ValidationError(f"wrong question is not active is_wrong=true: {wrong_id}")
        selected.append(record)
    return selected


def learning_profile_ref(data_dir: Path) -> str | None:
    path = data_dir / "learning-profile.json"
    if path.exists():
        return "learning-profile.json"
    return None


def load_learning_profile(data_dir: Path) -> dict[str, Any] | None:
    path = data_dir / "learning-profile.json"
    if not path.exists():
        return None
    profile = json.loads(path.read_text(encoding="utf-8"))
    validate_learning_profile(profile)
    return profile


def collect_common_misconceptions(records: list[dict[str, Any]], limit: int = 4) -> list[str]:
    misconceptions: list[str] = []
    for record in records:
        text = record.get("simple_mistake_analysis") or record.get("student_answer") or ""
        if text and text not in misconceptions:
            misconceptions.append(text)
    return misconceptions[:limit] or ["只记住表面做法，没有检查题目条件是否覆盖所有情况。"]


def partition_knowledge_evidence(
    records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    eligible: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for record in records:
        reasons: list[str] = []
        confidence = record.get("confidence")
        if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
            if float(confidence) < KNOWLEDGE_EVIDENCE_MIN_CONFIDENCE:
                reasons.append(f"confidence_below_{KNOWLEDGE_EVIDENCE_MIN_CONFIDENCE:.2f}")
        for field in ("original_question", "student_answer", "simple_mistake_analysis"):
            if not str(record.get(field, "")).strip():
                reasons.append(f"missing_{field}")
        if reasons:
            excluded.append(
                {
                    "wrong_question_id": str(record["wrong_question_id"]),
                    "reasons": reasons,
                }
            )
        else:
            eligible.append(record)
    return eligible, excluded


def restrict_practice_to_eligible_evidence(
    practice: dict[str, Any],
    eligible_wrong_question_ids: list[str],
) -> dict[str, Any]:
    eligible = set(eligible_wrong_question_ids)
    tasks = practice.get("student_tasks")
    if not isinstance(tasks, list):
        raise ValidationError("knowledge practice must contain student_tasks")
    restricted_tasks = []
    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            raise ValidationError(f"knowledge practice student_tasks[{index}] must be an object")
        linked = [
            str(wrong_id)
            for wrong_id in task.get("linked_wrong_question_ids", [])
            if str(wrong_id) in eligible
        ]
        if not linked:
            raise ValidationError(
                f"knowledge practice student_tasks[{index}] has no eligible wrong-question links"
            )
        restricted_tasks.append({**task, "linked_wrong_question_ids": linked})
    return {**practice, "student_tasks": restricted_tasks}


def build_knowledge_context_pack(
    subject: str,
    system_topic: str,
    tags: list[str],
    related: list[dict[str, Any]],
) -> dict[str, Any]:
    wrong_ids = [record["wrong_question_id"] for record in related]
    misconceptions = collect_common_misconceptions(related)
    source_excerpts = []
    for index, record in enumerate(related[:3], start=1):
        source_excerpts.append(
            {
                "id": f"wq-evidence-{index}",
                "text": record.get("solution_outline")
                or record.get("simple_mistake_analysis")
                or record.get("original_question", ""),
                "source": f"mistake-bank#{record['wrong_question_id']}",
            }
        )
    if is_power_equals_one_topic(system_topic):
        prerequisites = [
            "理解幂的底数、指数和幂值分别代表什么。",
            "知道零次幂成立需要底数不为 0。",
            "能判断 -1 的整数次幂与奇偶性的关系。",
        ]
        extends = [
            "指数方程中的多分支求解。",
            "含参数方程的分类讨论。",
        ]
        variant_taxonomy = [
            {
                "variant_id": "variant-001",
                "title": "底数直接使命题成立",
                "recognition_cue": "把底数表达式单独令为 1。",
                "student_risk": "只盯指数，忘记底数本身可以让幂等于 1。",
            },
            {
                "variant_id": "variant-002",
                "title": "指数为 0 的边界分支",
                "recognition_cue": "把指数表达式令为 0，同时检查底数不为 0。",
                "student_risk": "知道零次幂，但漏掉底数非零限制。",
            },
            {
                "variant_id": "variant-003",
                "title": "底数为 -1 的奇偶分支",
                "recognition_cue": "把底数表达式令为 -1，并检查指数是否为偶数。",
                "student_risk": "把 -1 的偶次幂入口漏掉，或不检查指数整数/奇偶。",
            },
        ]
        canonical_examples = [
            {
                "id": "canonical-001",
                "source": "generated_canonical",
                "stem": "若 (y-4)^{y+1}=1，求所有满足条件的 y。",
                "answer": "按三个入口分别检查：y-4=1；y+1=0 且 y-4≠0；y-4=-1 且 y+1 为偶数。",
                "teaching_purpose": "用非原错题演示同一知识系统的完整分支清单。",
            }
        ]
    elif is_algebra_structure_topic(system_topic):
        prerequisites = [
            "能准确展开整式乘法并合并同类项。",
            "熟悉完全平方公式和平方差公式的双向使用。",
            "能把重复出现的代数块当成一个整体。",
        ]
        extends = [
            "代数式求值中的整体代入。",
            "函数与方程中的结构化变形。",
        ]
        variant_taxonomy = [
            {
                "variant_id": "variant-001",
                "title": "公式结构识别",
                "recognition_cue": "看见 (a+b)^2、(a-b)^2、(a-b)(a+b) 或它们的变形。",
                "student_risk": "一上来硬展开，算到一半丢交叉项或常数项。",
            },
            {
                "variant_id": "variant-002",
                "title": "整体替换",
                "recognition_cue": "同一坨表达式反复出现，可以先命名成 A，再整体代入。",
                "student_risk": "把局部当成零散字母，漏掉括号和平方的整体结构。",
            },
            {
                "variant_id": "variant-003",
                "title": "目标式倒推",
                "recognition_cue": "从要求的式子倒看，需要凑平方、凑和差，还是凑积。",
                "student_risk": "只沿着已知条件正推，看不到目标式需要的结构。",
            },
        ]
        canonical_examples = [
            {
                "id": "canonical-001",
                "source": "generated_canonical",
                "stem": "已知 a-b=5，ab=6，求 a^2+b^2 的值。",
                "answer": "从目标倒推：a^2+b^2=(a-b)^2+2ab=25+12=37。",
                "teaching_purpose": "用非原错题演示先看目标结构，再决定使用哪个乘法公式。",
            }
        ]
    else:
        prerequisites = [
            "能说出这个知识点研究的对象。",
            "能区分事实结论和对象之间的关系。",
            "能检查题目中的时间、范围、条件和例外。",
        ]
        extends = [
            f"{system_topic} 的换皮识别。",
            f"{system_topic} 与相邻知识点的边界比较。",
        ]
        variant_taxonomy = [
            {
                "variant_id": "variant-001",
                "title": "对象换皮",
                "recognition_cue": "题目换了说法，但研究对象或范围仍然相同。",
                "student_risk": "只看关键词，没看对象是否真的一致。",
            },
            {
                "variant_id": "variant-002",
                "title": "关系换皮",
                "recognition_cue": "题目换了材料，但对象之间的因果、对比或制约关系没变。",
                "student_risk": "背结论不解释关系，遇到新材料就不会迁移。",
            },
            {
                "variant_id": "variant-003",
                "title": "边界换皮",
                "recognition_cue": "题目改变时间、范围、条件或例外，要求判断规则是否仍适用。",
                "student_risk": "忽略边界，把正确规则用到错误场景。",
            },
        ]
        canonical_examples = [
            {
                "id": "canonical-001",
                "source": "generated_canonical",
                "stem": f"给出一个关于“{system_topic}”的换皮材料，先圈对象，再写关系，最后标边界。",
                "answer": "对象明确、关系可解释、边界条件齐全时，才能判断属于同一知识系统。",
                "teaching_purpose": "用非原错题材料演示同一系统知识的迁移判断。",
            }
        ]
    return {
        "topic": system_topic,
        "subject": subject,
        "source_tags": tags,
        "source_excerpts": source_excerpts,
        "prerequisites": prerequisites,
        "extends": extends,
        "common_errors": [
            {"id": f"err-{index:03d}", "text": text, "source": "mistake-bank"}
            for index, text in enumerate(misconceptions[:3], start=1)
        ],
        "canonical_examples": canonical_examples,
        "variant_taxonomy": variant_taxonomy,
        "linked_wrong_question_ids": wrong_ids,
        "fallback_used": False,
        "gaps": [],
    }


def build_phase1_contract(
    data_dir: Path,
    subject: str,
    system_topic: str,
    tags: list[str],
    kcp: dict[str, Any],
) -> dict[str, Any]:
    profile = load_learning_profile(data_dir)
    preferences = (profile or {}).get("learning_preferences", {})
    learner_context = {
        "source": "learning_profile" if profile else "inferred",
        "grade_level": (profile or {}).get("grade_level") or "未提供",
        "current_term": (profile or {}).get("current_term") or "",
        "explanation_style": preferences.get("explanation_style") or "先讲本质，再做分支和变式。",
        "difficulty_preference": preferences.get("difficulty_preference") or "balanced",
        "goals": (profile or {}).get("goals") or [],
        "weak_subjects": (profile or {}).get("weak_subjects") or [],
    }
    if is_algebra_structure_topic(system_topic) and not preferences.get("explanation_style"):
        learner_context["explanation_style"] = "先讲结构，再做代数变形。"
    if is_algebra_structure_topic(system_topic):
        return {
            "lesson_type": "review",
            "learner_context": learner_context,
            "big_question": f"遇到 {system_topic} 的题，怎样先看出该保留的结构，而不是把式子算散？",
            "student_gap": "你已经会记一些公式，但容易在展开、括号、整体替换和目标倒推之间选错策略。",
            "target_mastery": "能先识别公式结构和重复整体，再决定展开、分解、代入或倒推目标式。",
            "main_interaction": "结构选择器：你先判断题目属于公式结构、整体替换还是目标倒推，再看保留/排除反馈。",
            "assessment_strategy": "前测暴露硬展开冲动，ConcepTest 诊断结构误判，迁移题检查能否在新表达式里保护整体。",
            "bloom_coverage": ["understand", "apply", "analyze"],
            "adaptive_branches": {
                "review_prereq": "若乘法公式不熟，先补完全平方和平方差的来源。",
                "scaffold": "若能看出公式但漏括号，给结构框和整体命名支架。",
                "normal": "按结构识别、整体代换、目标倒推推进。",
                "challenge": "加入大数字、参数或平方求原值的正负陷阱。",
            },
            "source_tag_candidates": tags,
            "kcp_topic": kcp["topic"],
            "assumption_note": "学习档案缺失，已按错题证据推断当前学习上下文。" if profile is None else "",
        }
    if not is_power_equals_one_topic(system_topic):
        return {
            "lesson_type": "review",
            "learner_context": learner_context,
            "big_question": f"遇到 {system_topic} 的换皮题，怎样看出对象、关系和边界，而不是背表面结论？",
            "student_gap": "你容易记住局部结论，但还没有把知识点还原成可迁移结构。",
            "target_mastery": "能独立说出对象、关系、边界，并迁移到新材料或新题型。",
            "main_interaction": "结构地图：你先判断题目换的是对象、关系还是边界，再看反馈。",
            "assessment_strategy": "前测暴露表层关键词判断，ConcepTest 诊断误区，迁移题检查结构复用。",
            "bloom_coverage": ["understand", "apply", "analyze"],
            "adaptive_branches": {
                "review_prereq": "若对象和关系分不清，先补知识点基本定义。",
                "scaffold": "若能说出部分结构，给对象/关系/边界三栏支架。",
                "normal": "按知识原子和标准例题推进。",
                "challenge": "加入相邻概念比较或边界变化题。",
            },
            "source_tag_candidates": tags,
            "kcp_topic": kcp["topic"],
            "assumption_note": "学习档案缺失，已按错题证据推断当前学习上下文。" if profile is None else "",
        }
    return {
        "lesson_type": "review",
        "learner_context": learner_context,
        "big_question": f"遇到 {system_topic} 的换皮题，怎样先看出完整分支而不是只套一个熟悉入口？",
        "student_gap": "你能想起单一做法，但还没有先建立完整条件分类。",
        "target_mastery": "能独立列出成立机制、边界限制和回代检查，并迁移到新题。",
        "main_interaction": "分支树/分类卡片：你先拖出所有成立入口，再逐个检查限制条件。",
        "assessment_strategy": "前测暴露单分支直觉，ConcepTest 诊断误区，迁移题检查能否处理新表达式。",
        "bloom_coverage": ["understand", "apply", "analyze"],
        "adaptive_branches": {
            "review_prereq": "若分不清底数和指数，先补幂的结构与零次幂限制。",
            "scaffold": "若能说出部分入口，给半支架分支清单。",
            "normal": "按知识原子和标准例题推进。",
            "challenge": "加入参数或取值范围限制，做迁移挑战。",
        },
        "source_tag_candidates": tags,
        "kcp_topic": kcp["topic"],
        "assumption_note": "学习档案缺失，已按错题证据推断当前学习上下文。" if profile is None else "",
    }


def build_atoms(
    subject: str,
    system_topic: str,
    tags: list[str],
    related: list[dict[str, Any]],
    kcp: dict[str, Any],
) -> list[dict[str, Any]]:
    wrong_ids = [record["wrong_question_id"] for record in related]
    misconceptions = [item["text"] for item in kcp["common_errors"]] or collect_common_misconceptions(related)
    if is_power_equals_one_topic(system_topic):
        atom_specs = [
            (
                "成立机制",
                "A^B=1 不是一个公式入口，而是若干成立机制的集合；先列机制，再计算候选值。",
            ),
            (
                "边界限制",
                "每个机制都自带合法性条件，例如零次幂要求底数非零，-1 分支要求指数满足整数和奇偶限制。",
            ),
            (
                "迁移识别",
                "换皮题先把表达式拆成底数、指数、目标和限制，再用分支清单逐一求解并回代验证。",
            ),
        ]
    elif is_algebra_structure_topic(system_topic):
        atom_specs = [
            (
                "结构识别",
                "乘法公式不是要背的外壳，而是乘法结构的压缩写法；先看形状，决定展开、合并还是反向分解。",
            ),
            (
                "整体代换",
                "复杂代数式常把同一块反复出现；把这块先当成一个数，能保护括号和指数结构不被算散。",
            ),
            (
                "目标倒推",
                "代数求值先看目标式需要什么结构，再回到已知条件里凑平方、凑和差或凑乘积。",
            ),
        ]
    else:
        atom_specs = [
            (
                "对象边界",
                "先圈定知识点研究的对象和范围；对象变了，原规则可能就不能直接套用。",
            ),
            (
                "关系规则",
                "能迁移的不是表面关键词，而是对象之间稳定的因果、对比、包含或制约关系。",
            ),
            (
                "边界迁移",
                "出题人常通过时间、范围、条件和例外换皮；边界检查决定规则是否仍成立。",
            ),
        ]

    atoms = []
    for index, (title, first_principle) in enumerate(atom_specs, start=1):
        atoms.append(
            {
                "atom_id": f"atom-{index:03d}",
                "title": f"{system_topic}：{title}",
                "first_principle": first_principle,
                "prerequisites": kcp["prerequisites"],
                "common_misconceptions": misconceptions,
                "evidence_wrong_question_ids": wrong_ids or [],
            }
        )
    return atoms


def build_problem_anchors(related: list[dict[str, Any]]) -> list[dict[str, Any]]:
    anchors = []
    for record in related[:3]:
        anchors.append(
            {
                "wrong_question_id": record["wrong_question_id"],
                "question": record.get("original_question", ""),
                "student_answer": record.get("student_answer", ""),
                "correct_answer": record.get("correct_answer", ""),
                "mistake_analysis": record.get("simple_mistake_analysis", ""),
            }
        )
    return anchors


def build_conceptest(system_topic: str) -> dict[str, Any]:
    if is_algebra_structure_topic(system_topic):
        return {
            "question": f"遇到 {system_topic} 的变式题，第一步最应该检查什么？",
            "choices": [
                {
                    "label": "A",
                    "text": "先看目标式和已知式里有没有公式结构或重复整体。",
                    "is_correct": True,
                    "diagnosis": "正确。代数结构题先看形状和整体，再决定是否展开。",
                },
                {
                    "label": "B",
                    "text": "看到括号就马上全部展开。",
                    "is_correct": False,
                    "diagnosis": "这是常见误区：硬展开会把可保留的结构算散，容易漏项或丢括号。",
                },
                {
                    "label": "C",
                    "text": "只找最大的数字，优先把数字算出来。",
                    "is_correct": False,
                    "diagnosis": "数字大小不是核心。大数字题通常更需要平方差、完全平方或整体代换。",
                },
                {
                    "label": "D",
                    "text": "看到平方值就直接把原值写出来。",
                    "is_correct": False,
                    "diagnosis": "平方值只确定距离，求原值时要检查正负。",
                },
            ],
        }
    if not is_power_equals_one_topic(system_topic):
        return {
            "question": f"遇到 {system_topic} 的变式题，第一步最应该检查什么？",
            "choices": [
                {
                    "label": "A",
                    "text": "先判断题目中的对象、关系和边界。",
                    "is_correct": True,
                    "diagnosis": "正确。系统知识先看结构，再调用结论。",
                },
                {
                    "label": "B",
                    "text": "先找熟悉关键词，看到就直接套结论。",
                    "is_correct": False,
                    "diagnosis": "关键词只是线索，不是充分条件；还要看关系和边界。",
                },
                {
                    "label": "C",
                    "text": "只看上次错的那一种情况。",
                    "is_correct": False,
                    "diagnosis": "错因能提示重点，但系统知识要覆盖同类变体。",
                },
                {
                    "label": "D",
                    "text": "先猜答案，再看有没有被批改过。",
                    "is_correct": False,
                    "diagnosis": "批改痕迹不是解题依据，必须回到条件和目标。",
                },
            ],
        }
    return {
        "question": f"遇到 {system_topic} 的变式题，第一步最应该检查什么？",
        "choices": [
            {
                "label": "A",
                "text": "先列出所有可能让目标成立的条件分支。",
                "is_correct": True,
                "diagnosis": "正确。先找完整入口，再进入计算。",
            },
            {
                "label": "B",
                "text": "先套最熟悉的公式，算出一个答案再说。",
                "is_correct": False,
                "diagnosis": "这是常见误区：熟悉公式只覆盖一个分支，容易漏解。",
            },
            {
                "label": "C",
                "text": "只看上次错的那一种情况。",
                "is_correct": False,
                "diagnosis": "错因能提示重点，但系统知识要覆盖同类变体。",
            },
            {
                "label": "D",
                "text": "先猜答案，再看有没有被批改过。",
                "is_correct": False,
                "diagnosis": "批改痕迹不是解题依据，必须回到条件和目标。",
            },
        ],
    }


def build_teaching_illustrations(subject: str, system_topic: str) -> list[dict[str, Any]]:
    if is_algebra_structure_topic(system_topic):
        return [
            {
                "purpose": "concept_anchor",
                "linked_section": "first_principles",
                "style": "xiaohei",
                "structure_type": "multi_panel_concept_anchor",
                "core_idea": f"小黑把 {system_topic} 画成三步：先看形状、圈住整体、从目标倒推。",
                "prompt": (
                    "生成一张 16:9 原版小黑中文手绘漫画：白底、黑色实心小黑、白点眼、细腿。"
                    f"主题是 {system_topic}。四格或多格：第一格小黑看到长式子想硬展开，第二格用放大镜圈出完全平方/平方差形状，"
                    "第三格用绳子把重复子式捆成一个整体，第四格从目标式反向拉箭头到已知条件。"
                    "文字必须画在漫画里，短标签 5-8 个，不要后期外加文字。"
                ),
                "image_ref": None,
                "alt_text": f"{system_topic} 的结构识别小黑漫画计划",
                "needs_review": True,
            },
            {
                "purpose": "solution_path",
                "linked_section": "scaffolded_example",
                "style": "xiaohei",
                "structure_type": "method_path",
                "core_idea": "从看形状到圈整体、选公式、检查正负的完整路径。",
                "prompt": (
                    "生成一张 16:9 原版小黑中文手绘漫画：小黑沿着路径经过看形状、圈整体、选公式、查正负四站，"
                    "用橙色箭头串联，红色标出硬展开、漏括号、漏正负风险。文字必须在图内生成。"
                ),
                "image_ref": None,
                "alt_text": "代数结构解法路径小黑漫画计划",
                "needs_review": True,
            },
            {
                "purpose": "trap_guardrail",
                "linked_section": "trap_guardrail",
                "style": "xiaohei",
                "structure_type": "trap_guardrail",
                "core_idea": "用结构检查清单挡住硬展开、漏括号、漏正负。",
                "prompt": (
                    "生成一张 16:9 原版小黑中文手绘漫画：小黑在代数陷阱前架起检查栏杆，"
                    "栏杆上写看结构、圈整体、目标倒推、查正负。画面要有箭头和短中文标签，文字必须在图内生成。"
                ),
                "alt_text": "代数结构避错指南小黑漫画计划",
                "image_ref": None,
                "needs_review": True,
            },
        ]
    return [
        {
            "purpose": "concept_anchor",
            "linked_section": "first_principles",
            "style": "xiaohei",
            "structure_type": "multi_panel_concept_anchor",
            "core_idea": f"小黑把 {system_topic} 拆成对象、条件、目标三块，再把分支入口逐个点亮。",
            "prompt": (
                "生成一张 16:9 原版小黑中文手绘漫画：白底、黑色实心小黑、白点眼、细腿。"
                f"主题是 {system_topic} 的第一性原理，小黑把题目拆成对象、条件、目标，并用箭头展示分支入口。"
                "文字必须画在漫画里，短标签 5-8 个，不要后期外加文字。"
            ),
            "image_ref": None,
            "alt_text": f"{system_topic} 的核心知识点小黑漫画计划",
            "needs_review": True,
        },
        {
            "purpose": "solution_path",
            "linked_section": "scaffolded_example",
            "style": "xiaohei",
            "structure_type": "method_path",
            "core_idea": "从读题到分类、求解、回代检查的完整路径。",
            "prompt": (
                "生成一张 16:9 原版小黑中文手绘漫画：小黑沿着路径经过读题、分类、求解、回代检查四站，"
                "用橙色箭头串联，红色标出漏分支风险。文字必须在图内生成。"
            ),
            "image_ref": None,
            "alt_text": "核心解法路径小黑漫画计划",
            "needs_review": True,
        },
        {
            "purpose": "trap_guardrail",
            "linked_section": "trap_guardrail",
            "style": "xiaohei",
            "structure_type": "trap_guardrail",
            "core_idea": "用检查清单挡住只凭熟悉分支作答的陷阱。",
            "prompt": (
                "生成一张 16:9 原版小黑中文手绘漫画：小黑在陷阱前架起检查栏杆，栏杆上写完整分类、限制条件、回代检查。"
                "画面要有箭头和短中文标签，文字必须在图内生成。"
            ),
            "image_ref": None,
            "alt_text": "避错指南小黑漫画计划",
            "needs_review": True,
        },
    ]


def build_five_lens(system_topic: str, kcp: dict[str, Any]) -> list[dict[str, Any]]:
    variants = kcp["variant_taxonomy"]
    variant_titles = "、".join(variant["title"] for variant in variants[:3])
    if is_algebra_structure_topic(system_topic):
        return [
            {
                "lens_key": "see",
                "label": "看见它",
                "student_task": f"先把 {system_topic} 看成一堆可识别的形状，而不是一串要硬算的符号。",
                "teacher_move": f"把 {variant_titles} 三类形状摆在题目旁边，你先匹配结构。",
                "evidence_of_learning": "你能在展开前说出这题像哪个公式或哪个整体。",
            },
            {
                "lens_key": "decompose",
                "label": "拆开它",
                "student_task": "圈出重复整体、目标式、已知式和需要凑出的中间结构。",
                "teacher_move": "每圈一块就问：这块应保持整体，还是可以展开？",
                "evidence_of_learning": "你能解释为什么某一块要加括号、为什么不能直接拆散。",
            },
            {
                "lens_key": "explain",
                "label": "解释它",
                "student_task": "解释乘法公式来自乘法分配和面积结构，而不是凭记忆套壳。",
                "teacher_move": "用 (a+b)^2 的四块面积、(a-b)(a+b) 的抵消关系解释公式。",
                "evidence_of_learning": "你能说出交叉项为什么出现或抵消。",
            },
            {
                "lens_key": "compare",
                "label": "比较它",
                "student_task": "比较硬展开和看结构两种做法，判断哪一种更稳。",
                "teacher_move": "并排展示算散后的长式和保留整体后的短式。",
                "evidence_of_learning": "你能指出自己原来错在算散、漏括号还是没倒推目标。",
            },
            {
                "lens_key": "transfer",
                "label": "迁移它",
                "student_task": "换一个表达式，还能先找结构，再选择公式或整体代换。",
                "teacher_move": "把数字换大、字母换名、条件换位置，只保留结构不变。",
                "evidence_of_learning": "你能独立处理一题新代数式求值并写出结构判断。",
            },
        ]
    if not is_power_equals_one_topic(system_topic):
        return [
            {
                "lens_key": "see",
                "label": "看见它",
                "student_task": f"先把 {system_topic} 看成对象、关系和边界组成的系统。",
                "teacher_move": f"把 {variant_titles} 三类换皮方式摆出来，你先判断题目换在哪里。",
                "evidence_of_learning": "你能在作答前说出对象、关系和边界。",
            },
            {
                "lens_key": "decompose",
                "label": "拆开它",
                "student_task": "把题面拆成研究对象、核心关系、限制条件三块。",
                "teacher_move": "每拆一块就问：这块变了会不会改变结论？",
                "evidence_of_learning": "你能指出题目中的关键限制，而不是只划关键词。",
            },
            {
                "lens_key": "explain",
                "label": "解释它",
                "student_task": "解释这个知识点为什么成立，而不是只背结论。",
                "teacher_move": "用对象之间的关系复述知识点。",
                "evidence_of_learning": "你能用自己的话解释规则适用原因。",
            },
            {
                "lens_key": "compare",
                "label": "比较它",
                "student_task": "比较两个相近材料，判断它们是不是同一知识系统。",
                "teacher_move": "把相同对象、不同边界、不同关系分别标出来。",
                "evidence_of_learning": "你能说出相似题之间的真正差异。",
            },
            {
                "lens_key": "transfer",
                "label": "迁移它",
                "student_task": "换一个材料，还能复用对象、关系、边界的判断框架。",
                "teacher_move": "擦掉表面关键词，只保留结构框架来迁移。",
                "evidence_of_learning": "你能独立处理一题新材料并说明归因。",
            },
        ]
    return [
        {
            "lens_key": "see",
            "label": "看见它",
            "student_task": f"先把 {system_topic} 看成一张分支地图，而不是一道要立刻计算的题。",
            "teacher_move": f"把目标值 1 放在中间，周围摆出 {variant_titles} 三条入口。",
            "evidence_of_learning": "你能在算数前说出至少三条可能入口。",
        },
        {
            "lens_key": "decompose",
            "label": "拆开它",
            "student_task": "把题面拆成底数、指数、目标值、合法限制四块。",
            "teacher_move": "每拆一块就问一次：这一块会不会制造新分支或边界条件？",
            "evidence_of_learning": "你能指出零次幂的底数非零限制和 -1 分支的奇偶限制。",
        },
        {
            "lens_key": "explain",
            "label": "解释它",
            "student_task": "解释为什么这些入口都能让幂值等于 1。",
            "teacher_move": "不用背结论，回到幂的含义：重复相乘、零次幂约定、-1 的奇偶循环。",
            "evidence_of_learning": "你能用自己的话解释每个入口成立的原因。",
        },
        {
            "lens_key": "compare",
            "label": "比较它",
            "student_task": "比较只走熟悉入口和完整开门法会得到什么不同答案。",
            "teacher_move": "把漏分支的错误解法和完整分支清单并排，找出漏掉的门。",
            "evidence_of_learning": "你能说出上一类错题到底漏了哪条入口。",
        },
        {
            "lens_key": "transfer",
            "label": "迁移它",
            "student_task": "换一个底数表达式和指数表达式，还能复用同一张分支地图。",
            "teacher_move": "把原式擦掉，只保留四块拆题框和三扇门，你自己填新题。",
            "evidence_of_learning": "你能独立处理一题新表达式并写出回代检查。",
        },
    ]


def build_main_interaction(system_topic: str, kcp: dict[str, Any]) -> dict[str, Any]:
    if is_algebra_structure_topic(system_topic):
        return {
            "interaction_type": "svg_branch_map",
            "title": "代数结构三选一",
            "student_action": "先判断题目该走公式结构、整体替换，还是目标式倒推。",
            "system_feedback": "页面点亮结构入口，并提示这类入口的识别信号、保留理由和常见误区。",
            "learning_goal": f"亲手操作 {system_topic} 的结构判断，而不是把式子一行行算散。",
            "visual_tool_hint": "local_svg_canvas_first; optional algebra tiles/area model animation when generating high-cost visuals.",
        }
    if not is_power_equals_one_topic(system_topic):
        return {
            "interaction_type": "svg_branch_map",
            "title": "三层结构地图",
            "student_action": "先选对象、关系或边界，再判断题目换皮到底换在哪里。",
            "system_feedback": "页面点亮结构层，提示这层的识别信号和常见误区。",
            "learning_goal": f"亲手拆开 {system_topic} 的底层结构，而不是背一段结论。",
            "visual_tool_hint": "local_svg_canvas_first; optional timeline/map only when the topic needs domain-specific visualization.",
        }
    return {
        "interaction_type": "svg_branch_map",
        "title": "三扇门分支地图",
        "student_action": "先选择一个成立入口，再补上这条入口的限制条件。",
        "system_feedback": "页面点亮开门、查限制、回代验三个步骤，并显示该分支的常见漏点。",
        "learning_goal": f"亲手操作 {system_topic} 的完整分类，而不是只读结论。",
        "visual_tool_hint": "local_svg_canvas_first; optional GeoGebra/Desmos only when the topic needs graph exploration.",
    }


def is_power_equals_one_topic(system_topic: str) -> bool:
    normalized = system_topic.replace(" ", "").lower()
    return "幂" in normalized and ("等于1" in normalized or "=1" in normalized or "为1" in normalized)


def is_algebra_structure_topic(system_topic: str) -> bool:
    normalized = system_topic.replace(" ", "").lower()
    keywords = ["整式", "乘法公式", "完全平方", "平方差", "整体代换", "整体代入", "代数式"]
    return any(keyword in normalized for keyword in keywords)


def is_case_analysis_topic(system_topic: str) -> bool:
    normalized = system_topic.replace(" ", "").lower()
    keywords = ["分类讨论", "完整解集", "漏解", "边界检查", "分类检查"]
    return any(keyword in normalized for keyword in keywords)


def build_first_principles_model(system_topic: str) -> dict[str, Any]:
    if is_power_equals_one_topic(system_topic):
        return {
            "model_id": "power_equals_one",
            "title": "为什么 A^B 会回到 1",
            "core_question": "一个幂等于 1，究竟是哪个机制把它送回 1？",
            "student_hook": "把 1 看成乘法世界的回城点：有的表达式天生站在 1，有的是乘法次数被清空，有的是 -1 走偶数步又绕回 1。",
            "mechanisms": [
                {
                    "mechanism_id": "identity_base",
                    "label": "乘法单位元",
                    "first_principle": "1 是乘法单位元；不管合法指数怎么变化，1 连乘仍然是 1。",
                    "condition": "A=1",
                    "candidate_prompt": "先令底数表达式等于 1。",
                    "keep_rule": "底数为 1 时，候选值通常保留，再检查题目额外限制。",
                    "trap": "不要只盯指数，底数本身就可能已经把幂值固定为 1。",
                },
                {
                    "mechanism_id": "zero_exponent",
                    "label": "零次幂",
                    "first_principle": "A^0=1 来自乘除抵消后的约定，但 A 不能等于 0；0^0 不在初中常规规则内直接使用。",
                    "condition": "B=0 且 A≠0",
                    "candidate_prompt": "令指数表达式等于 0，再检查底数不是 0。",
                    "keep_rule": "指数为 0 且底数非零时保留。",
                    "trap": "只写 B=0 会漏掉 A≠0 这个门票条件。",
                },
                {
                    "mechanism_id": "negative_one_parity",
                    "label": "-1 奇偶循环",
                    "first_principle": "-1 连乘会在 -1 和 1 之间来回跳；偶数次落在 1，奇数次落在 -1。",
                    "condition": "A=-1 且 B 为偶数整数",
                    "candidate_prompt": "令底数表达式等于 -1，再检查指数是偶数整数。",
                    "keep_rule": "底数为 -1 且指数为偶数整数时保留。",
                    "trap": "不能只看到 -1，还要检查指数是不是合法的偶数整数。",
                },
            ],
            "candidate_tests": [
                {
                    "candidate": "底数表达式 = 1",
                    "branch": "A=1",
                    "test": "代入后看底数是否真的变成乘法单位元 1。",
                    "verdict": "保留",
                    "reason": "乘法单位元分支成立，继续检查原题限制。",
                },
                {
                    "candidate": "指数表达式 = 0",
                    "branch": "B=0",
                    "test": "同时代入底数表达式，确认底数不是 0。",
                    "verdict": "保留",
                    "reason": "零次幂分支成立，但底数非零是必要门票。",
                },
                {
                    "candidate": "底数表达式 = -1",
                    "branch": "A=-1",
                    "test": "代入指数表达式，确认指数是偶数整数。",
                    "verdict": "保留",
                    "reason": "-1 的偶数次幂回到 1。",
                },
                {
                    "candidate": "底数 = 0 且指数 = 0",
                    "branch": "0^0",
                    "test": "检查是否落入初中规则不直接定义的边界。",
                    "verdict": "排除",
                    "reason": "这不是可直接使用的零次幂入口。",
                },
            ],
            "exam_checklist": [
                "先拆出 A、B 和目标值 1。",
                "按 A=1、B=0 且 A≠0、A=-1 且 B 为偶数整数三扇门逐个试。",
                "每个候选值都回代原式，尤其检查 0^0 和奇偶限制。",
            ],
            "scope_note": f"本模型适用于 {system_topic} 中目标值为 1 的幂结构；遇到新题先识别 A 和 B，再判断是否仍在这个模型内。",
        }
    if is_case_analysis_topic(system_topic):
        return {
            "model_id": "complete_solution_case_analysis",
            "title": "分类讨论不是分开算，是保证答案全集",
            "core_question": "哪些不同入口都能让目标成立，哪些入口又有自己的门票条件？",
            "student_hook": "把答案看成一张地图：每条路都可能到终点，但每条路都有门票、禁区和验票口。",
            "mechanisms": [
                {
                    "mechanism_id": "entry_enumeration",
                    "label": "成立入口枚举",
                    "first_principle": "目标成立往往不止一个入口；先列全“可能让目标成立”的机制，再分别求值。",
                    "condition": "同一目标有多个成立机制",
                    "simple_example": "小例子：A^B=1 可能来自 A=1、B=0 且 A≠0、A=-1 且 B 为偶数。",
                    "micro_steps": ["写出目标", "列出所有成立入口", "给每个入口编号"],
                    "animation_kind": "branch_tree",
                    "candidate_prompt": "先问：除了我最熟的一条路，还有哪条路也能到终点？",
                    "keep_rule": "入口来自定义、公式或目标条件时保留，进入下一步合法性检查。",
                    "trap": "只抓最熟悉的一支，答案会变成真子集。",
                },
                {
                    "mechanism_id": "branch_legality",
                    "label": "分支合法性",
                    "first_principle": "每个分支都有使用条件；候选值必须满足该分支的门票条件和原题限制。",
                    "condition": "非零、奇偶、正负、整数、范围等限制",
                    "simple_example": "小例子：指数为 0 可让 A^0=1，但必须补上 A≠0；平方等于 25 时要保留 ±5。",
                    "micro_steps": ["求出候选值", "检查本分支门票", "检查原题限制"],
                    "animation_kind": "gate_check",
                    "candidate_prompt": "每算出一个候选，就问它有没有缺门票。",
                    "keep_rule": "候选同时通过分支条件和原题限制才保留。",
                    "trap": "算出候选就直接写答案，容易留下不合法值或漏掉正负。",
                },
                {
                    "mechanism_id": "union_verification",
                    "label": "回代汇总",
                    "first_principle": "最终答案是所有合法分支的并集；回代验证能发现漏解、错解和重复值。",
                    "condition": "逐支回代、去重、按题目要求表达",
                    "simple_example": "小例子：完全平方式 x^2+kx+16 可来自 (x+4)^2 或 (x-4)^2，最后 k=±8。",
                    "micro_steps": ["把合法候选合并", "去掉重复", "逐个回代目标式"],
                    "animation_kind": "merge_and_verify",
                    "candidate_prompt": "最后答案不是第一支结果，而是所有合法分支的并集。",
                    "keep_rule": "回代能让目标成立、且没有违反限制的值进入最终答案。",
                    "trap": "把一个分支的结果当成全集，或把平方值直接当成原式值。",
                },
            ],
            "candidate_tests": [
                {
                    "candidate": "只令最熟悉的条件成立",
                    "branch": "单支答案",
                    "test": "检查有没有其他定义、公式或特殊值也能让目标成立。",
                    "verdict": "排除",
                    "reason": "没有证明全集，只是找到一个子集。",
                },
                {
                    "candidate": "列出所有成立入口",
                    "branch": "入口枚举",
                    "test": "看入口是否来自目标本身、定义或公式，而不是随意猜测。",
                    "verdict": "保留",
                    "reason": "入口清单决定是否会漏解。",
                },
                {
                    "candidate": "每支都补限制",
                    "branch": "合法性检查",
                    "test": "检查非零、奇偶、正负、整数、范围等门票条件。",
                    "verdict": "保留",
                    "reason": "限制条件决定候选能否进入最终答案。",
                },
                {
                    "candidate": "回代并集去重",
                    "branch": "最终验票",
                    "test": "把所有候选代回目标式，并按题目要求汇总。",
                    "verdict": "保留",
                    "reason": "回代是防漏解和防错解的最后一道门。",
                },
            ],
            "exam_checklist": [
                "先写目标：这题要让什么成立？",
                "再列入口：哪些不同机制都能让目标成立？",
                "逐支求解：每一支都补门票条件。",
                "最后汇总：回代、去重、按题目要求写全集。",
            ],
            "scope_note": f"本模型用于 {system_topic}，特别适合幂等于 1、完全平方式、平方值求原式值、参数范围等容易漏分支的题。",
        }
    if is_algebra_structure_topic(system_topic):
        return {
            "model_id": "algebraic_structure_substitution",
            "title": "代数不是硬展开，是看结构",
            "core_question": "这道题到底要展开、保留整体，还是从目标式倒推？",
            "student_hook": "把代数式当成积木：有些积木要拆开，有些积木必须整块搬走，关键是先看形状再动手。",
            "mechanisms": [
                {
                    "mechanism_id": "formula_structure",
                    "label": "结构识别",
                    "first_principle": "完全平方、平方差都来自乘法分配；公式是结构的压缩，不是孤立口诀。",
                    "condition": "(a±b)^2 或 (a-b)(a+b)",
                    "simple_example": "小例子：(a+b)^2+(a-b)^2，交叉项一正一负，+2ab 和 -2ab 会抵消，最后只剩 2a^2+2b^2。",
                    "micro_steps": ["先认出两个同形平方", "标出交叉项 +2ab 与 -2ab", "让抵消后的主干留下来"],
                    "animation_kind": "cancel_terms",
                    "candidate_prompt": "先看题目像完全平方、平方差，还是两个式子相加后交叉项抵消。",
                    "keep_rule": "能匹配到稳定公式结构时保留结构，再决定展开或分解。",
                    "trap": "直接硬展开容易漏交叉项、符号和常数项。",
                },
                {
                    "mechanism_id": "whole_substitution",
                    "label": "整体代换",
                    "first_principle": "同一代数块反复出现时，把它当成一个数，能保住括号、指数和乘积关系。",
                    "condition": "重复子式 = 整体",
                    "simple_example": "小例子：若 x=3^m+2，就先把 3^m 整块换成 x-2；9^m=(3^m)^2，所以 y=(x-2)^2。",
                    "micro_steps": ["圈住反复出现的 3^m", "整块替换成 x-2", "带着括号整体平方"],
                    "animation_kind": "whole_box",
                    "candidate_prompt": "圈出反复出现的一坨，例如 3^m、m-n、x-2。",
                    "keep_rule": "整体能让目标式变短、已知式能直接代入时保留。",
                    "trap": "把整体拆散会丢括号，平方后常出现 x^2-4 这类错误。",
                },
                {
                    "mechanism_id": "target_backtracking",
                    "label": "目标倒推",
                    "first_principle": "代数求值不是从已知一路乱推，而是从目标式倒看需要哪个平方、和差或乘积。",
                    "condition": "目标式决定变形方向",
                    "simple_example": "小例子：要求 m+n，看到 m^2-n^2=(m-n)(m+n)，再用已知 m-n=5 把目标接上。",
                    "micro_steps": ["先盯目标 m+n", "倒找含 m+n 的结构", "把已知整体代进去"],
                    "animation_kind": "target_backtracking",
                    "candidate_prompt": "先问目标式需要凑 a^2+b^2、(a-b)^2，还是 (a-b)(a+b)。",
                    "keep_rule": "变形能把目标式连接到已知条件时保留。",
                    "trap": "只盯已知条件会错过目标式真正要的结构。",
                },
            ],
            "candidate_tests": [
                {
                    "candidate": "看到平方就全部展开",
                    "branch": "硬算",
                    "test": "检查展开后是否更长、更容易漏项。",
                    "verdict": "排除",
                    "reason": "硬展开不是错，但不是优先策略；结构题先看能否保留形状。",
                },
                {
                    "candidate": "匹配完全平方或平方差",
                    "branch": "结构识别",
                    "test": "检查是否能写成 (a±b)^2 或 (a-b)(a+b)。",
                    "verdict": "保留",
                    "reason": "公式结构能减少计算量，也能暴露交叉项和抵消关系。",
                },
                {
                    "candidate": "把重复子式当整体",
                    "branch": "整体代换",
                    "test": "检查这个整体是否出现在已知和目标里。",
                    "verdict": "保留",
                    "reason": "整体代换能保护括号和指数结构。",
                },
                {
                    "candidate": "平方值直接当原值",
                    "branch": "漏正负",
                    "test": "检查是否从 u^2 得到 u 时漏掉 ±。",
                    "verdict": "排除",
                    "reason": "平方值确定的是距离，不一定确定方向。",
                },
            ],
            "exam_checklist": [
                "先看目标式像哪个结构。",
                "圈出重复出现的整体，先别拆散。",
                "决定展开、分解、代入之前，先问这样做会让式子变短还是变长。",
                "遇到平方求原值，检查正负。",
            ],
            "scope_note": f"本模型适用于 {system_topic}：重点不是背公式，而是判断什么时候展开、什么时候保留整体、什么时候倒推目标。",
        }
    if not is_power_equals_one_topic(system_topic):
        return {
            "model_id": "system_knowledge_structure",
            "title": f"{system_topic} 的底层结构",
            "core_question": "这个知识点背后稳定不变的对象、关系和边界是什么？",
            "student_hook": "不要先背结论。先找对象，再看对象之间怎么连接，最后问边界条件在哪里变形。",
            "mechanisms": [
                {
                    "mechanism_id": "object_boundary",
                    "label": "对象边界",
                    "first_principle": "任何系统知识都先有研究对象；对象没圈清，后面的规则就会套错位置。",
                    "condition": "先确定对象",
                    "candidate_prompt": "题目到底在问谁？对象的范围有没有变化？",
                    "keep_rule": "对象和范围明确时保留。",
                    "trap": "把相似对象混成一个，会把规则套错。",
                },
                {
                    "mechanism_id": "relationship_rule",
                    "label": "关系规则",
                    "first_principle": "真正可迁移的是对象之间的关系，而不是某一道题的表面说法。",
                    "condition": "再确定关系",
                    "candidate_prompt": "对象之间是因果、包含、对比、制约，还是数量关系？",
                    "keep_rule": "关系能解释多个变式时保留。",
                    "trap": "只记关键词，不解释关系，换题就失效。",
                },
                {
                    "mechanism_id": "boundary_transfer",
                    "label": "边界迁移",
                    "first_principle": "出题人常把边界条件换个说法；能抓住边界，才能判断规则何时适用、何时失效。",
                    "condition": "最后检查边界",
                    "candidate_prompt": "题目有没有时间、范围、条件、例外或限制？",
                    "keep_rule": "能说清适用边界时保留。",
                    "trap": "忽略边界会把正确规则用到错误场景。",
                },
            ],
            "candidate_tests": [
                {
                    "candidate": "只背一个结论",
                    "branch": "表层记忆",
                    "test": "看它能不能解释对象、关系和边界。",
                    "verdict": "排除",
                    "reason": "不能迁移到换皮题，说明还停在表层。",
                },
                {
                    "candidate": "先圈研究对象",
                    "branch": "对象边界",
                    "test": "检查对象和范围是否明确。",
                    "verdict": "保留",
                    "reason": "对象明确后，规则才有落点。",
                },
                {
                    "candidate": "说清对象关系",
                    "branch": "关系规则",
                    "test": "检查它是否能解释多个相似变式。",
                    "verdict": "保留",
                    "reason": "关系是迁移的核心。",
                },
                {
                    "candidate": "补上适用边界",
                    "branch": "边界迁移",
                    "test": "检查时间、范围、例外和限制是否齐全。",
                    "verdict": "保留",
                    "reason": "边界决定规则能不能用。",
                },
            ],
            "exam_checklist": [
                "先圈对象和范围。",
                "再说对象之间的关系。",
                "最后检查边界、例外和题目换皮方式。",
            ],
            "scope_note": f"本模型用于把 {system_topic} 从零散结论还原成可迁移的系统知识。",
        }
    raise AssertionError("unreachable first-principles model branch")


def build_research_pack(subject: str, system_topic: str) -> dict[str, Any]:
    if subject == "math":
        sources = [
            {
                "source_id": "openstax-math",
                "title": "OpenStax Mathematics Open Textbooks",
                "url": "https://openstax.org/subjects/math",
                "source_type": "open_textbook",
                "usable_idea": "用严谨定义和例题链条校准知识点边界，避免只凭模型记忆拆解。",
            },
            {
                "source_id": "mathigon-polypad",
                "title": "Mathigon Interactive Mathematics",
                "url": "https://mathigon.org/",
                "source_type": "interactive_textbook",
                "usable_idea": "把抽象结构变成可拖动、可观察的对象，让学生先看见关系再套公式。",
            },
            {
                "source_id": "geogebra",
                "title": "GeoGebra Interactive Math Resources",
                "url": "https://www.geogebra.org/",
                "source_type": "interactive_simulation",
                "usable_idea": "用可操作图形或代数对象展示变量变化和结构不变量。",
            },
            {
                "source_id": "desmos-classroom",
                "title": "Desmos Classroom Activities",
                "url": "https://teacher.desmos.com/",
                "source_type": "interactive_activity",
                "usable_idea": "用短任务、即时反馈和对比样例引导学生主动发现规律。",
            },
        ]
    else:
        sources = [
            {
                "source_id": "open-education-reference",
                "title": "Open education references for student-friendly concept teaching",
                "url": "https://www.oercommons.org/",
                "source_type": "open_education",
                "usable_idea": "先用公开教育资源校准概念边界，再生成本地化讲解。",
            },
            {
                "source_id": "interactive-learning-patterns",
                "title": "Interactive learning activity patterns",
                "url": "https://www.oercommons.org/",
                "source_type": "interactive_activity",
                "usable_idea": "把概念理解拆成选择、匹配、排序、解释和迁移任务。",
            },
            {
                "source_id": "teachany-vendored-source",
                "title": "本地教学设计契约",
                "url": "local:skills/peter-zhou/references/source-contracts",
                "source_type": "local_reference",
                "usable_idea": "复用 Phase 1、ConcepTest、Bloom 层级和互动课件质量门槛。",
            },
        ]
    return {
        "research_status": "agent_seeded_research_pack",
        "topic": system_topic,
        "subject": subject,
        "sources": sources,
        "teaching_distillation": [
            "先给出核心知识卡片，再用形象比喻降低抽象门槛。",
            "每个知识点至少配一个最小例子和一个换皮例子。",
            "把常见误区做成反例或干扰目标，而不是只在文字里提醒。",
        ],
        "misconception_signals": [
            "学生能背结论但不能解释为什么成立。",
            "学生看到熟悉符号就直接套公式，忽略对象、整体或边界。",
            "学生在变式题中无法识别不变结构。",
        ],
        "animation_game_affordances": [
            "把核心结构变成可点亮、可拖动、可射击的目标。",
            "正确关键点和错误干扰点同时出现，迫使学生区分本质与陷阱。",
            "命中后给出短反馈，把游戏动作连接回第一性原理。",
        ],
        "production_note": "生产生成时由 agent 先联网调研并替换/补充 sources；脚本负责校验与渲染，不直接联网写库。",
    }


def default_metaphor_for_mechanism(mechanism: dict[str, Any]) -> str:
    if mechanism.get("metaphor"):
        return str(mechanism["metaphor"])
    mechanism_id = mechanism.get("mechanism_id")
    if mechanism_id == "formula_structure":
        return "像看 Minecraft 方块纹理：先认出这是一组固定结构，再决定要不要敲碎。"
    if mechanism_id == "whole_substitution":
        return "像把重复出现的矿石装进箱子搬运：箱子不能拆开，否则里面的括号和指数会掉出来。"
    if mechanism_id == "target_backtracking":
        return "像从终点往回铺轨道：先看目标站在哪里，再找哪条已知铁轨能接上。"
    if mechanism_id == "identity_base":
        return "像出生点回城：底数已经是 1，走多少合法步都还在 1。"
    if mechanism_id == "zero_exponent":
        return "像把乘除步数清零：指数归零能回到 1，但底数不能是 0 这个塌方点。"
    if mechanism_id == "negative_one_parity":
        return "像红黑开关来回切换：-1 走偶数步回到 1，走奇数步停在 -1。"
    return "像拆机关：先找对象，再看连接关系，最后检查边界条件。"


def default_variant_example_for_mechanism(mechanism: dict[str, Any]) -> str:
    if mechanism.get("variant_example"):
        return str(mechanism["variant_example"])
    mechanism_id = mechanism.get("mechanism_id")
    if mechanism_id == "formula_structure":
        return "变式：(p+3)^2-(p-3)^2，先看成 A^2-B^2，再让结构帮你简化。"
    if mechanism_id == "whole_substitution":
        return "变式：若 a=t+1，求 (t+1)^2 时先把 t+1 当整体 a，再整体平方。"
    if mechanism_id == "target_backtracking":
        return "变式：已知 p-q=6，p^2-q^2=48，求 p+q，要从目标 p+q 倒看平方差。"
    if mechanism_id == "identity_base":
        return "变式：(x-2)^5=1 先看 x-2 是否能等于 1。"
    if mechanism_id == "zero_exponent":
        return "变式：(x+1)^(x-3)=1 不能只令指数为 0，还要检查底数非零。"
    if mechanism_id == "negative_one_parity":
        return "变式：(x-4)^6=1 可检查 x-4=-1 且指数为偶数。"
    return "变式：换一组材料后，仍按对象、关系、边界三步判断。"


def build_core_teaching_cards(first_principles_model: dict[str, Any]) -> list[dict[str, Any]]:
    cards = []
    for index, mechanism in enumerate(first_principles_model["mechanisms"], start=1):
        keep_rule = mechanism.get("keep_rule", "")
        misconception = mechanism.get("trap", "")
        cards.append(
            {
                "card_id": f"core-card-{index:03d}",
                "mechanism_id": mechanism["mechanism_id"],
                "title": mechanism["label"],
                "first_principle": mechanism["first_principle"],
                "metaphor": default_metaphor_for_mechanism(mechanism),
                "minimal_example": mechanism.get("simple_example") or mechanism.get("candidate_prompt", ""),
                "variant_example": default_variant_example_for_mechanism(mechanism),
                "misconception": misconception,
                "animation_idea": mechanism.get("animation_kind", "generic"),
                "correct_targets": [mechanism["label"], keep_rule, mechanism["condition"]],
                "decoy_targets": [misconception, mechanism.get("candidate_prompt", "")],
            }
        )
    return cards


def build_review_game_spec(system_topic: str, core_cards: list[dict[str, Any]]) -> dict[str, Any]:
    waves = []
    for index, card in enumerate(core_cards, start=1):
        waves.append(
            {
                "wave_id": f"wave-{index:03d}",
                "source_card_id": card["card_id"],
                "title": f"第 {index} 波：{card['title']} 靶场",
                "mission": f"射落属于“{card['title']}”的正确靶标，避开误区靶标。",
                "correct_targets": [
                    {"label": "正确靶标", "text": card["title"], "feedback": card["first_principle"]},
                    {"label": "正确靶标", "text": card["correct_targets"][1], "feedback": "命中关键判断：这就是本关要保留的动作。"},
                ],
                "decoy_targets": [
                    {"label": "干扰靶标", "text": card["misconception"], "feedback": "这是本关要避开的误区。"},
                    {"label": "干扰靶标", "text": card["decoy_targets"][1], "feedback": "先想清核心结构，再决定是否这样做。"},
                ],
            }
        )
    return {
        "game_type": "minecraft_xfps_target_range",
        "scene_theme": "voxel_knowledge_range",
        "title": f"{system_topic} 像素靶场",
        "goal": "用射击清除正确关键点、避开常见误区，完成一次快速复习巩固。",
        "control_hint": "点击正确靶标会点亮关键点；点到干扰靶标会看到误区提醒。",
        "pass_condition": "每一波至少命中全部正确靶标，且不命中干扰靶标。",
        "waves": waves,
    }


def fallback_k12_reference(subject: str, system_topic: str) -> dict[str, Any]:
    return {
        "source": "built_in_fallback",
        "id": "",
        "canonical_name": system_topic,
        "title": system_topic,
        "subject": subject,
        "grade_band": "初中",
        "curriculum_system": "",
        "confidence": 0,
        "aliases": [],
        "learning_objectives": [],
        "prerequisites": [],
        "misconceptions": [],
    }


def build_student_lesson_pack(
    subject: str,
    system_topic: str,
    source_tags: list[str],
    k12_reference: dict[str, Any] | None,
    first_principles_model: dict[str, Any],
) -> dict[str, Any]:
    reference = k12_reference or fallback_k12_reference(subject, system_topic)
    if is_algebra_structure_topic(system_topic):
        return {
            "pack_id": "student-lesson-pack-v1",
            "estimated_minutes": 7,
            "reference": reference,
            "core_move": "先看形状，别急着展开。",
            "core_insight": "完全平方不是一串要背的字母，它是一种结构：两头是平方，中间必须是两倍乘积。",
            "student_slogan": "两头平方先站好，中间两倍看符号。",
            "life_analogy": {
                "scene": "像夹心饼干",
                "one_sentence": "两片饼干是 a^2 和 b^2，中间那层夹心必须是 ±2ab，少一层或符号不对，就不是同一块饼。",
                "mapping": ["a^2 和 b^2 是两头平方", "±2ab 是中间夹心", "括号里的正负决定夹心符号"],
                "why_it_helps": "这样遇到 (4m+n)^2、(y-1/2)^2、(-2x+5)^2 时，先检查结构，不会只凭表面符号乱判。",
            },
            "wrong_vs_right": {
                "wrong_label": "错法",
                "wrong": "看到平方或括号就硬展开，算到中间容易丢 2ab、丢负号，或者把三项随便当成完全平方。",
                "right_label": "正法",
                "right": "先把两块看成 a 和 b，再查中间项是不是 ±2ab；查完结构，再决定展开、分解或整体代换。",
                "missing_check": "最后专门查一次：两头有没有平方，中间是不是两倍乘积，符号有没有跟括号一致。",
            },
            "micro_steps": [
                "圈出可能当 a 和 b 的两块。",
                "检查两头能不能分别平方。",
                "计算 2ab，并和中间项对照。",
                "根据中间项符号决定是 (a+b)^2 还是 (a-b)^2。",
                "如果题目还有整体代换或目标式，再决定保留结构还是展开。",
            ],
            "method_card": {
                "title": "方法口诀",
                "mnemonic": "两头平方先站好，中间两倍看符号。",
                "exam_checklist": [
                    "两头是不是平方？",
                    "中间是不是 2ab？",
                    "符号是不是对应 + 或 -？",
                    "括号、分数、负号有没有整块保留？",
                ],
            },
            "quick_checks": [
                {
                    "question": "判断 (4m+n)^2 展开时中间项是什么。",
                    "expected_answer": "2·4m·n=8mn，所以中间项是 +8mn。",
                    "feedback": "先认 a=4m、b=n，再看 + 号。",
                },
                {
                    "question": "判断 (-2x+5)^2 能不能看成完全平方结构。",
                    "expected_answer": "能。可以看成 (5-2x)^2，也可以把 a=-2x、b=5 整体处理。",
                    "feedback": "首项为负不代表不能用结构，关键看整块。",
                },
                {
                    "question": "判断 a+b+c 是否能直接当成 (a+b)^2。",
                    "expected_answer": "不能。三项不是二项式平方，除非题目明确把其中一坨先合成整体再平方。",
                    "feedback": "完全平方先看二项式结构，不能见三项就硬套。",
                },
            ],
            "source_tags": source_tags,
        }
    if is_power_equals_one_topic(system_topic):
        return {
            "pack_id": "student-lesson-pack-v1",
            "estimated_minutes": 7,
            "reference": reference,
            "core_move": "先列入口，再求数。",
            "core_insight": "幂等于 1 不是只有指数为 0，一共有几条路能到 1，就要几条路都验票。",
            "student_slogan": "三扇门：底数 1、指数 0、底数 -1 配偶数。",
            "life_analogy": {
                "scene": "像进城验票",
                "one_sentence": "A=1、B=0、A=-1 且 B 为偶数是三张不同门票，少验一张就可能漏人。",
                "mapping": ["A=1 是直达门", "B=0 要验 A≠0", "A=-1 要验 B 为偶数整数"],
                "why_it_helps": "把“算一个答案”变成“列三张票”，漏解会少很多。",
            },
            "wrong_vs_right": {
                "wrong_label": "错法",
                "wrong": "只令指数等于 0，写出一个答案就收工。",
                "right_label": "正法",
                "right": "把三个成立入口都列出来，每个入口求候选，再回代排除不合法值。",
                "missing_check": "指数为 0 一定要查底数非零；底数为 -1 一定要查指数是否偶数整数。",
            },
            "micro_steps": [
                "写出底数 A 和指数 B。",
                "检查 A=1。",
                "检查 B=0 且 A≠0。",
                "检查 A=-1 且 B 为偶数整数。",
                "所有候选回代、去重、合并。",
            ],
            "method_card": {
                "title": "方法口诀",
                "mnemonic": "先列三门，再逐个验票。",
                "exam_checklist": ["A=1 是否成立？", "B=0 时 A 是否非零？", "A=-1 时 B 是否偶数整数？", "候选是否全部回代？"],
            },
            "quick_checks": [
                {
                    "question": "若 (x-2)^3=1，先走哪扇门？",
                    "expected_answer": "A=1，所以 x-2=1，x=3。",
                    "feedback": "指数不是 0，也能因为底数为 1 成立。",
                },
                {
                    "question": "若 (x+1)^(x-3)=1，x=3 是否一定保留？",
                    "expected_answer": "要先查底数 x+1=4≠0，所以 x=3 可以保留。",
                    "feedback": "指数为 0 的门票是底数非零。",
                },
                {
                    "question": "若底数是 -1，指数要满足什么？",
                    "expected_answer": "指数必须是偶数整数。",
                    "feedback": "-1 偶次幂才回到 1。",
                },
            ],
            "source_tags": source_tags,
        }
    mechanisms = first_principles_model.get("mechanisms", [])
    mechanism_labels = [str(item.get("label", "")) for item in mechanisms if item.get("label")]
    return {
        "pack_id": "student-lesson-pack-v1",
        "estimated_minutes": 7,
        "reference": reference,
        "core_move": "先找对象，再看关系，最后查边界。",
        "core_insight": f"{system_topic} 的本质不是一句结论，而是对象、关系、边界三件事怎样配合。",
        "student_slogan": "对象圈清，关系说准，边界查完。",
        "life_analogy": {
            "scene": "像看地图",
            "one_sentence": "先确认你站在哪块区域，再看道路怎么连，最后看哪里不能通行。",
            "mapping": ["对象是区域", "关系是道路", "边界是禁行线"],
            "why_it_helps": "题目换材料时，只要地图结构不变，做法就能迁移。",
        },
        "wrong_vs_right": {
            "wrong_label": "错法",
            "wrong": "只抓关键词或熟悉句子，没看对象和边界有没有变。",
            "right_label": "正法",
            "right": "先圈对象，再写对象之间的关系，最后检查条件、范围和例外。",
            "missing_check": "每次换题都问：对象变了吗？关系变了吗？边界变了吗？",
        },
        "micro_steps": [
            "圈研究对象。",
            "写对象之间的核心关系。",
            "标出适用边界。",
            "用一个最小例子试运行。",
            "换一个材料再迁移。",
        ],
        "method_card": {
            "title": "方法口诀",
            "mnemonic": "对象、关系、边界，三步不跳。",
            "exam_checklist": mechanism_labels[:3] or ["对象", "关系", "边界"],
        },
        "quick_checks": [
            {
                "question": f"用一句话说清 {system_topic} 研究的对象。",
                "expected_answer": "能说出对象和范围，不只背关键词。",
                "feedback": "对象不清，关系就会套错。",
            },
            {
                "question": "这个知识点最容易换皮的地方在哪里？",
                "expected_answer": "能指出对象、关系或边界中的一个变化点。",
                "feedback": "换皮题通常不是换词，而是换结构中的一块。",
            },
            {
                "question": "给一个反例，说明规则什么时候不能用。",
                "expected_answer": "反例要能触碰边界条件。",
                "feedback": "能说反例，说明你真懂边界。",
            },
        ],
        "source_tags": source_tags,
    }


def build_section_hints(system_topic: str) -> dict[str, str]:
    if is_algebra_structure_topic(system_topic):
        return {
            "stage-problem-anchor": "先选一个最常见的卡点：算散、漏括号，还是不知道从目标倒推。",
            "stage-pretest": "不要急着展开。前测只看你会不会先找结构。",
            "stage-student-lesson-pack": "用 7 分钟先抓住本质：口诀、比喻、错法和正法都在这一页。",
            "stage-core-model": f"这一页只抓 {system_topic} 的本质：先看形状，再决定是否展开。",
            "stage-five-lens": "五个镜头帮你从看见形状走到迁移新式子。",
            "stage-main-interaction": "点一个结构入口，再判断这个候选策略该保留还是排除。",
            "stage-scaffold": "先照着结构框走一遍，下一遍要自己圈整体。",
            "stage-conceptest": "每个错误选项都对应一个真实代数误区，重点看诊断。",
            "stage-adaptive": "根据卡点选路：补公式、补括号、正常推进或挑战正负陷阱。",
            "stage-transfer": "三道练习按层级递进：会看形、会代入、会防正负漏解。",
            "stage-posttest": "后测检查你能不能在新式子里先看结构。",
            "stage-summary": "最后把方法压成考场里的 10 秒结构检查。",
        }
    return {
        "stage-problem-anchor": "先选一个你最想解决的问题，后面的提示会沿着这个问题走。",
        "stage-pretest": "不要急着求答案。前测只看你会不会先找分支。",
        "stage-student-lesson-pack": "用 7 分钟先抓住本质：口诀、比喻、错法和正法都在这一页。",
        "stage-core-model": f"这一页只抓 {system_topic} 的本质：先列成立机制，再计算。",
        "stage-five-lens": "五个镜头不是装饰，它们帮你从看见结构走到迁移新题。",
        "stage-main-interaction": "点一扇门，再说清楚这扇门的门票条件。",
        "stage-scaffold": "先照着完整支架走一遍，下一遍要逐步撤掉支架。",
        "stage-conceptest": "每个错误选项都对应一个真实误区，重点看诊断。",
        "stage-adaptive": "根据你刚才的表现选下一条路：补前置、加支架、正常推进或挑战。",
        "stage-transfer": "三道练习按层级递进：会认、会用、会迁移。",
        "stage-posttest": "后测检查你能不能在新题里复用同一张地图。",
        "stage-summary": "最后把方法压成考场里的 10 秒检查表。",
    }


def build_levelled_practice(system_topic: str) -> list[dict[str, Any]]:
    if is_algebra_structure_topic(system_topic):
        return [
            {
                "level": 1,
                "title": "基础巩固",
                "bloom_level": "understand",
                "question": "计算：(p+3)^2-(p-3)^2，并说明为什么不需要全部硬展开。",
                "success_criteria": "能看出平方差结构，得到 12p，并说明中间项/平方项抵消。",
                "feedback_hint": "把 (p+3)^2-(p-3)^2 看成 A^2-B^2，其中 A=p+3，B=p-3。",
            },
            {
                "level": 2,
                "title": "能力应用",
                "bloom_level": "apply",
                "question": "已知 m^2-n^2=35，m-n=5，求 m+n。",
                "success_criteria": "能把 m^2-n^2 分解成 (m-n)(m+n)，再整体代入 m-n=5。",
                "feedback_hint": "目标是 m+n，已知 m^2-n^2 正好能拆成含 m+n 的乘积。",
            },
            {
                "level": 3,
                "title": "迁移挑战",
                "bloom_level": "analyze",
                "question": "已知 x^2+y^2=25，xy=12，求 x-y 的值，并说明为什么答案有两个。",
                "success_criteria": "能从 (x-y)^2=x^2+y^2-2xy 得到 1，再保留 x-y=±1。",
                "feedback_hint": "平方值只告诉你距离，开方时不要漏掉正负。",
            },
        ]
    if not is_power_equals_one_topic(system_topic):
        return [
            {
                "level": 1,
                "title": "基础巩固",
                "bloom_level": "understand",
                "question": f"围绕“{system_topic}”，写出研究对象、核心关系、适用边界各一条。",
                "success_criteria": "答案能区分对象、关系和边界，而不是只写一个结论。",
                "feedback_hint": "先问“这条知识到底在研究谁”，再问“它们之间怎样变化或制约”。",
            },
            {
                "level": 2,
                "title": "能力应用",
                "bloom_level": "apply",
                "question": f"给一个关于“{system_topic}”的换皮表述，判断它是否仍属于同一知识系统，并说明理由。",
                "success_criteria": "能用对象、关系、边界三步判断是否同类。",
                "feedback_hint": "如果只凭关键词判断，说明还没有抓住底层关系。",
            },
            {
                "level": 3,
                "title": "迁移挑战",
                "bloom_level": "analyze",
                "question": f"设计一道“{system_topic}”的易错变式，并写出出题人利用了哪个边界或例外。",
                "success_criteria": "变式要能诱发真实误区，分析要指出边界变化。",
                "feedback_hint": "好变式不是改几个词，而是让对象、关系或边界发生可检查的变化。",
            },
        ]
    return [
        {
            "level": 1,
            "title": "基础巩固",
            "bloom_level": "understand",
            "question": "若 (x-2)^3=1，求 x，并写出你用了哪一扇门。",
            "success_criteria": "能识别 A=1 分支，得到 x=3，并说明底数为 1 时幂值为 1。",
            "feedback_hint": "先找底数表达式 x-2，让它等于 1。",
        },
        {
            "level": 2,
            "title": "能力应用",
            "bloom_level": "apply",
            "question": "若 (2y+1)^(y-4)=1，求所有满足条件的 y。",
            "success_criteria": "能分别检查 A=1、B=0 且 A≠0、A=-1 且 B 为偶数整数三类入口。",
            "feedback_hint": "列三行：2y+1=1；y-4=0 且 2y+1≠0；2y+1=-1 且 y-4 为偶数整数。",
        },
        {
            "level": 3,
            "title": "迁移挑战",
            "bloom_level": "analyze",
            "question": "同学说 (t-3)^(2t+1)=1 只要 t=4。判断是否漏解，并说明每个候选值为什么保留或排除。",
            "success_criteria": "能从 t-3=1、2t+1=0、t-3=-1 三条路判断候选，并解释限制条件。",
            "feedback_hint": "不要只看 t=4；指数为 0 是否给出整数 t？底数为 -1 时指数是否为偶数整数？",
        },
    ]


def load_generation_contract(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise ValidationError(f"missing {label}: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid {label} JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValidationError(f"{label} must be an object")
    return payload


def apply_source_backed_knowledge(
    context: dict[str, Any],
    selection: dict[str, Any],
    practice: dict[str, Any] | None,
) -> dict[str, Any]:
    if selection.get("schema_version") != "knowledge_subgraph_selection.v1":
        raise ValidationError("knowledge selection must use knowledge_subgraph_selection.v1")
    selected_nodes = selection.get("nodes")
    selected_edges = selection.get("edges")
    teaching_groups = selection.get("teaching_groups")
    if not isinstance(selected_nodes, list) or not isinstance(selected_edges, list):
        raise ValidationError("knowledge selection nodes and edges must be lists")
    if not isinstance(teaching_groups, list) or len(teaching_groups) < 3:
        raise ValidationError("knowledge selection must contain at least 3 reviewed teaching groups")
    node_by_id = {
        str(node.get("node_id")): node
        for node in selected_nodes
        if isinstance(node, dict) and node.get("node_id")
    }
    micro_nodes = [
        node
        for node in selected_nodes
        if isinstance(node, dict)
        and str(node.get("node_id", "")).startswith("pz.")
        and node.get("review_status") == "reviewed"
    ]
    if len(micro_nodes) < 3:
        raise ValidationError("knowledge selection must contain reviewed Peter Zhou micro nodes")

    incoming_hard: dict[str, list[str]] = {}
    source_prerequisite_ids: list[str] = []
    for edge in selected_edges:
        if not isinstance(edge, dict):
            continue
        if edge.get("relation") != "prerequisite_of" or edge.get("strength") != "hard":
            continue
        source_id = str(edge.get("source_node_id", ""))
        target_id = str(edge.get("target_node_id", ""))
        incoming_hard.setdefault(target_id, []).append(source_id)
        if source_id.startswith("k12.") and target_id.startswith("pz."):
            source_prerequisite_ids.append(source_id)

    evidence_by_node: dict[str, list[str]] = {}
    for mapping in selection.get("wrong_question_mappings", []):
        if not isinstance(mapping, dict):
            continue
        wrong_id = str(mapping.get("wrong_question_id", ""))
        if wrong_id not in context["linked_wrong_question_ids"]:
            continue
        for ref in mapping.get("knowledge_refs", []):
            if isinstance(ref, dict) and ref.get("node_id"):
                evidence_by_node.setdefault(str(ref["node_id"]), []).append(wrong_id)

    fallback_evidence = context["linked_wrong_question_ids"][:1]
    global_prerequisite_names = [
        str(node_by_id[node_id].get("canonical_name", node_id))
        for node_id in sorted(set(source_prerequisite_ids))
        if node_id in node_by_id
    ]
    atoms = []
    for index, node in enumerate(sorted(micro_nodes, key=lambda item: item["node_id"]), start=1):
        node_id = str(node["node_id"])
        prerequisite_names = [
            str(node_by_id[source_id].get("canonical_name", source_id))
            for source_id in incoming_hard.get(node_id, [])
            if source_id in node_by_id
        ]
        atoms.append(
            {
                "atom_id": f"graph-atom-{index:03d}",
                "source_node_id": node_id,
                "title": str(node.get("canonical_name", node_id)),
                "first_principle": str(node.get("first_principle", "")),
                "prerequisites": prerequisite_names or global_prerequisite_names,
                "common_misconceptions": [str(item) for item in node.get("misconceptions", [])],
                "evidence_wrong_question_ids": sorted(set(evidence_by_node.get(node_id) or fallback_evidence)),
            }
        )

    mechanisms = []
    for group in teaching_groups:
        if not isinstance(group, dict):
            continue
        core_node_id = str(group.get("core_node_id", ""))
        core_node = node_by_id.get(core_node_id)
        if core_node is None:
            raise ValidationError(f"teaching group core node is not selected: {core_node_id}")
        examples = core_node.get("examples") if isinstance(core_node.get("examples"), list) else []
        evidence = (
            core_node.get("mastery_evidence")
            if isinstance(core_node.get("mastery_evidence"), list)
            else []
        )
        misconceptions = (
            core_node.get("misconceptions") if isinstance(core_node.get("misconceptions"), list) else []
        )
        mechanisms.append(
            {
                "mechanism_id": str(group["group_id"]),
                "label": str(group["title"]),
                "first_principle": str(core_node["first_principle"]),
                "condition": str(group["learning_goal"]),
                "simple_example": str(examples[0] if examples else core_node.get("formula", "")),
                "micro_steps": [str(item) for item in group.get("storyboard", [])],
                "animation_kind": str(group["animation_kind"]),
                "candidate_prompt": str(core_node.get("assessment_prompt", "")),
                "keep_rule": str(evidence[0] if evidence else group["learning_goal"]),
                "trap": str(misconceptions[0] if misconceptions else "只记表面公式，不检查结构。"),
                "metaphor": str(group.get("metaphor", "")),
                "variant_example": str(group.get("variant_example", "")),
                "source_node_ids": [str(item) for item in group.get("member_node_ids", [])],
            }
        )

    first_principles_model = {
        "model_id": "source_backed_complete_square",
        "title": "完全平方是一张结构地图",
        "core_question": "交叉项从哪里来，什么时候正用、逆用、组合或配方？",
        "student_hook": "先看见平方结构怎样长出来，再决定该展开、压缩、换整体，还是从平方返回正负。",
        "mechanisms": mechanisms,
        "candidate_tests": [
            {
                "candidate": mechanism["label"],
                "branch": mechanism["mechanism_id"],
                "test": mechanism["candidate_prompt"],
                "verdict": "保留",
                "reason": mechanism["condition"],
            }
            for mechanism in mechanisms
        ],
        "exam_checklist": [str(group["learning_goal"]) for group in teaching_groups],
        "scope_note": "覆盖完全平方公式来源、正向展开、逆向识别、正负分支、公式组合、整体代换、开方正负和配方最值。",
        "source_graph_version": selection.get("graph_version", ""),
    }

    context["knowledge_graph_selection"] = selection
    context["knowledge_atoms"] = atoms
    context["first_principles_model"] = first_principles_model
    context["core_teaching_cards"] = build_core_teaching_cards(first_principles_model)
    context["review_game_spec"] = build_review_game_spec(
        context["system_topic"],
        context["core_teaching_cards"],
    )
    context["knowledge_context_pack"]["graph_version"] = selection.get("graph_version", "")
    context["knowledge_context_pack"]["selected_node_ids"] = selection.get("selected_node_ids", [])
    context["knowledge_context_pack"]["prerequisites"] = [
        str(node_by_id[node_id].get("canonical_name", node_id))
        for node_id in sorted(set(source_prerequisite_ids))
        if node_id in node_by_id
    ]
    context["knowledge_context_pack"]["variant_taxonomy"] = [
        {
            "variant_id": f"graph-variant-{index:03d}",
            "title": mechanism["label"],
            "recognition_cue": mechanism["condition"],
            "student_risk": mechanism["trap"],
        }
        for index, mechanism in enumerate(mechanisms, start=1)
    ]
    context["main_interaction"] = {
        "interaction_type": "source_backed_structure_map",
        "title": "完全平方结构选择器",
        "student_action": "先判断当前任务属于公式来源、逆向分支、公式组合还是平方返回，再选择对应结构。",
        "system_feedback": "页面显示所选教学组的节点、公式变化、常见误区和检查动作。",
        "learning_goal": "根据目标选择结构，不再把所有题都硬展开。",
        "visual_tool_hint": "local_svg_formula_storyboard",
    }
    context["dynamic_visual_plan"] = {
        "status": "planned",
        "confirmation_required": True,
        "visual_kind": "source_backed_formula_storyboards",
        "summary": "四个教学组分别演示交叉项来源、逆向双分支、公式组合与平方返回。",
        "steps": [step for group in teaching_groups for step in group.get("storyboard", [])],
    }

    if practice is not None:
        if practice.get("schema_version") != "knowledge_practice_selection.v1":
            raise ValidationError("knowledge practice must use knowledge_practice_selection.v1")
        student_tasks = practice.get("student_tasks")
        if not isinstance(student_tasks, list) or len(student_tasks) != 3:
            raise ValidationError("knowledge practice must contain exactly 3 student tasks")
        role_contract = {
            "prerequisite": (1, "基础巩固", "understand"),
            "core": (2, "能力应用", "apply"),
            "transfer": (3, "迁移挑战", "analyze"),
        }
        levelled_practice = []
        transfer_tasks = []
        for task in student_tasks:
            role = str(task.get("practice_role", ""))
            if role not in role_contract:
                raise ValidationError(f"knowledge practice has unsupported role: {role}")
            level, title, bloom = role_contract[role]
            target_ids = [str(item) for item in task.get("target_node_ids", [])]
            target = next(
                (
                    node_by_id[node_id]
                    for node_id in target_ids
                    if node_id in node_by_id and node_by_id[node_id].get("first_principle")
                ),
                None,
            )
            hint = (
                str(target.get("first_principle", ""))
                if target is not None
                else "先判断结构，再写出关键中间步骤。"
            )
            levelled_practice.append(
                {
                    "task_id": str(task["task_id"]),
                    "level": level,
                    "title": title,
                    "bloom_level": bloom,
                    "question": str(task["question"]),
                    "success_criteria": "答案正确，并能写出与目标知识节点一致的关键结构。",
                    "feedback_hint": hint,
                    "source_exercise_ref": str(task.get("source_exercise_ref", "")),
                    "target_node_ids": target_ids,
                    "linked_wrong_question_ids": [
                        str(item) for item in task.get("linked_wrong_question_ids", [])
                    ],
                }
            )
            transfer_tasks.append(
                {
                    "task_id": str(task["task_id"]),
                    "bloom_level": bloom,
                    "question": str(task["question"]),
                    "success_criteria": "答案正确，并能说明使用了哪个结构。",
                    "source_exercise_ref": str(task.get("source_exercise_ref", "")),
                }
            )
        context["knowledge_practice_selection"] = practice
        context["levelled_practice"] = sorted(levelled_practice, key=lambda item: item["level"])
        context["transfer_tasks"] = sorted(transfer_tasks, key=lambda item: item["bloom_level"])
    return context


def build_context(data_dir: Path, subject: str, system_topic: str, tags: list[str], now: str = "") -> dict[str, Any]:
    return build_context_from_scope(data_dir, subject, system_topic, tags, [], now)


def build_context_from_scope(
    data_dir: Path,
    subject: str,
    system_topic: str,
    tags: list[str],
    wrong_question_ids: list[str],
    now: str = "",
    knowledge_selection_path: Path | None = None,
    knowledge_practice_path: Path | None = None,
    teaching_draft_path: Path | None = None,
) -> dict[str, Any]:
    validate_subject(subject)
    if not system_topic.strip():
        raise ValidationError("system_topic must be a non-empty string")
    source_tags = [tag for tag in tags if tag.strip()]
    curated_ids = [wrong_id for wrong_id in wrong_question_ids if wrong_id.strip()]
    if not source_tags and not curated_ids:
        raise ValidationError("at least one --tag or --wrong-question-id is required to ground the system topic")

    normalized_topic = normalize_topic(system_topic)
    if curated_ids:
        related = curated_wrong_questions(data_dir, subject, curated_ids)
    else:
        related = related_wrong_questions(data_dir, subject, source_tags, system_topic)
    if not related:
        raise ValidationError("no related wrong questions found for the requested subject/tags")
    related, excluded_evidence = partition_knowledge_evidence(related)
    if not related:
        excluded_ids = ", ".join(item["wrong_question_id"] for item in excluded_evidence)
        raise ValidationError(
            "no eligible wrong-question evidence remains after scripted quality checks"
            + (f": {excluded_ids}" if excluded_ids else "")
        )
    if not source_tags:
        seen_tags = []
        for record in related:
            for item in record["knowledge_tags"]:
                tag = item["tag"]
                if tag not in seen_tags:
                    seen_tags.append(tag)
        source_tags = seen_tags[:6] or [system_topic]

    generated_at = now or datetime.now(timezone.utc).isoformat()
    wrong_ids = [record["wrong_question_id"] for record in related]
    kcp = build_knowledge_context_pack(subject, system_topic, source_tags, related)
    atoms = build_atoms(subject, system_topic, source_tags, related, kcp)
    phase1_contract = build_phase1_contract(data_dir, subject, system_topic, source_tags, kcp)
    five_lens = build_five_lens(system_topic, kcp)
    main_interaction = build_main_interaction(system_topic, kcp)
    first_principles_model = build_first_principles_model(system_topic)
    student_lesson_pack = build_student_lesson_pack(
        subject,
        system_topic,
        source_tags,
        None,
        first_principles_model,
    )
    research_pack = build_research_pack(subject, system_topic)
    core_teaching_cards = build_core_teaching_cards(first_principles_model)
    review_game_spec = build_review_game_spec(system_topic, core_teaching_cards)
    levelled_practice = build_levelled_practice(system_topic)
    if is_algebra_structure_topic(system_topic):
        misconception_cluster = {
            "cluster_id": "misconception-001",
            "title": "先硬展开，算散结构",
            "root_cause": collect_common_misconceptions(related)[0],
            "repair_check": "动笔前先问：这题有没有公式形状、重复整体或目标式倒推入口？",
            "evidence_wrong_question_ids": wrong_ids,
        }
        abt = {
            "and": f"学生已经见过 {', '.join(source_tags)}，并能做部分公式计算。",
            "but": "错题证据显示学生常把可保留的结构算散，或漏掉括号、交叉项、正负。",
            "therefore": f"本模块要把 {system_topic} 训练成先看结构、再选变形策略的代数方法。",
        }
        pretest = [
            {
                "question": "先不计算，圈出题目中最应该保留的整体或公式形状。",
                "expected_answer": "能圈出完全平方、平方差、重复子式或目标式需要的结构。",
                "purpose": "检查是否会先看结构，而不是直接硬展开。",
            },
            {
                "question": "写出一个硬展开会变复杂、看结构会变简单的例子。",
                "expected_answer": "例子应能体现公式结构或整体代换能减少计算。",
                "purpose": "检查是否理解结构识别的价值。",
            },
        ]
        scaffold = {
            "anchor_wrong_question_id": wrong_ids[0],
            "teaching_goal": "用真实错题演示从看形状到保留整体的过程。",
            "visible_steps": ["圈目标式", "找公式形状", "命名重复整体", "选择展开/分解/代入", "检查括号和正负"],
            "fade_out_plan": "第二遍遮住公式名称，只保留“看形状、圈整体、倒推目标”的检查问题。",
        }
        transfer_tasks = [
            {
                "task_id": "transfer-001",
                "bloom_level": "understand",
                "question": "判断 (a+4)^2-(a-4)^2 应该硬展开还是看结构，并说明理由。",
                "success_criteria": "能说出它是平方差结构，适合先用 A^2-B^2。",
            },
            {
                "task_id": "transfer-002",
                "bloom_level": "apply",
                "question": "已知 p-q=6，p^2-q^2=48，求 p+q。",
                "success_criteria": "能用平方差公式整体代入。",
            },
            {
                "task_id": "transfer-003",
                "bloom_level": "analyze",
                "question": "同学把 x^2+y^2=25，xy=12 直接推出 x-y=1。判断是否严谨。",
                "success_criteria": "能指出应先求 (x-y)^2，再保留 x-y=±1。",
            },
        ]
        posttest = [
            {
                "question": "独立完成一道新代数结构题，并标出公式结构或整体代换入口。",
                "expected_answer": "答案包含结构判断、变形过程和括号/正负检查。",
            },
            {
                "question": "解释什么时候应该保留整体，什么时候才展开。",
                "expected_answer": "能从目标式是否变短、已知条件能否代入来判断。",
            },
        ]
        dynamic_visual_plan = {
            "status": "planned",
            "confirmation_required": True,
            "visual_kind": "staged_reveal",
            "summary": "用代数积木动态展示：先保留整体，再选择公式，最后把目标式接到已知条件。",
            "steps": ["显示目标式", "圈出公式形状", "把重复子式合成整体", "选择变形策略", "检查括号和正负"],
        }
    else:
        misconception_cluster = {
            "cluster_id": "misconception-001",
            "title": "只抓熟悉入口，漏掉完整分类",
            "root_cause": collect_common_misconceptions(related)[0],
            "repair_check": "写答案前必须问：还有没有其他条件也能让目标成立？",
            "evidence_wrong_question_ids": wrong_ids,
        }
        abt = {
            "and": f"学生已经见过 {', '.join(source_tags)}，并能在单一套路中求解。",
            "but": "错题证据显示学生容易把熟悉入口当成全部，漏掉条件边界和特殊分支。",
            "therefore": f"本模块要把 {system_topic} 还原成可迁移的分类检查框架。",
        }
        pretest = [
            {
                "question": "先不计算，写出题目中哪些条件可能产生不同分支。",
                "expected_answer": "列出对象、目标、限制，并标出会改变取值范围的条件。",
                "purpose": "检查是否会从条件出发，而不是从熟悉公式出发。",
            },
            {
                "question": "给出一个只按单一公式会漏解的反例。",
                "expected_answer": "能说明另一个分支也能满足目标。",
                "purpose": "检查是否理解分类讨论的必要性。",
            },
        ]
        scaffold = {
            "anchor_wrong_question_id": wrong_ids[0],
            "teaching_goal": "用真实错题演示从题面到分支清单的过程。",
            "visible_steps": ["圈出目标", "列出成立入口", "逐个求解", "回代排除不合法答案"],
            "fade_out_plan": "第二遍遮住分支清单，只保留检查问题，你自己补完整。",
        }
        transfer_tasks = [
            {
                "task_id": "transfer-001",
                "bloom_level": "understand",
                "question": f"用一句话说明 {system_topic} 为什么不能只记一个公式。",
                "success_criteria": "能说出变式题背后的完整条件边界。",
            },
            {
                "task_id": "transfer-002",
                "bloom_level": "apply",
                "question": "仿照错题，设计一道有两个以上分支入口的小题并写出答案。",
                "success_criteria": "题目和答案都体现多分支检查。",
            },
            {
                "task_id": "transfer-003",
                "bloom_level": "analyze",
                "question": "判断一个同学的单一答案是否漏解，并说明漏掉哪一类。",
                "success_criteria": "能定位错误分支，而不是只给最终答案。",
            },
        ]
        posttest = [
            {
                "question": "独立完成一道新变式题，并写出分支清单。",
                "expected_answer": "答案完整，且每个分支有合法性检查。",
            },
            {
                "question": "解释如何在考试中识别同一系统知识的换皮题。",
                "expected_answer": "能从对象、条件、目标和限制四项识别本质。",
            },
        ]
        dynamic_visual_plan = {
            "status": "planned",
            "confirmation_required": True,
            "visual_kind": "staged_reveal",
            "summary": "用分支树动态展示从题面条件到完整解集的展开过程。",
            "steps": ["显示题目目标", "逐个点亮成立条件", "展开每个分支", "回代检查并汇总"],
        }
    context = {
        "schema_version": "knowledge_module_context.v1",
        "module_id": f"knowledge-module-{subject}-{normalized_topic}",
        "subject": subject,
        "system_topic": system_topic,
        "normalized_topic": normalized_topic,
        "generated_at": generated_at,
        "source_tag_candidates": source_tags,
        "linked_wrong_question_ids": wrong_ids,
        "anchor_wrong_question_ids": wrong_ids[:2],
        "excluded_wrong_question_evidence": excluded_evidence,
        "learner_profile_ref": learning_profile_ref(data_dir),
        "knowledge_context_pack": kcp,
        "phase1_contract": phase1_contract,
        "first_principles_model": first_principles_model,
        "student_lesson_pack": student_lesson_pack,
        "research_pack": research_pack,
        "core_teaching_cards": core_teaching_cards,
        "review_game_spec": review_game_spec,
        "five_lens": five_lens,
        "main_interaction": main_interaction,
        "section_hints": build_section_hints(system_topic),
        "problem_anchors": build_problem_anchors(related),
        "knowledge_atoms": atoms,
        "misconception_clusters": [misconception_cluster],
        "abt": abt,
        "pretest": pretest,
        "conceptest": build_conceptest(system_topic),
        "scaffolded_examples": [scaffold],
        "transfer_tasks": transfer_tasks,
        "levelled_practice": levelled_practice,
        "posttest": posttest,
        "teaching_illustrations": build_teaching_illustrations(subject, system_topic),
        "dynamic_visual_plan": dynamic_visual_plan,
        "html_style": "peter-zhou-pixel-world",
        "gaps": [],
    }
    if knowledge_selection_path is not None:
        selection = load_generation_contract(knowledge_selection_path, "knowledge graph selection")
        practice = (
            load_generation_contract(knowledge_practice_path, "knowledge practice selection")
            if knowledge_practice_path is not None
            else None
        )
        if practice is None or teaching_draft_path is None:
            raise ValidationError(
                "graph-backed knowledge learning requires --knowledge-practice and --teaching-draft"
            )
        practice = restrict_practice_to_eligible_evidence(
            practice,
            context["linked_wrong_question_ids"],
        )
        context = apply_source_backed_knowledge(context, selection, practice)
        teaching_draft = load_generation_contract(teaching_draft_path, "graph teaching draft")
        try:
            context["lesson_blueprint"] = build_graph_lesson_blueprint(
                selection,
                practice,
                teaching_draft,
                context["linked_wrong_question_ids"],
            )
        except GraphLessonError as exc:
            raise ValidationError(str(exc)) from exc
        context["teaching_draft"] = teaching_draft
    elif knowledge_practice_path is not None:
        raise ValidationError("--knowledge-practice requires --knowledge-selection")
    elif teaching_draft_path is not None:
        raise ValidationError("--teaching-draft requires --knowledge-selection")
    validate_knowledge_module_context(context)
    return context


def write_context(data_dir: Path, context: dict[str, Any]) -> Path:
    context_ref = f"knowledge-modules/{context['subject']}/{context['normalized_topic']}/context.json"
    path = data_dir / context_ref
    atomic_write_json(path, context)
    return path


def load_context(path: Path) -> dict[str, Any]:
    try:
        context = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid KnowledgeModuleContext JSON: {exc}") from exc
    context.setdefault("first_principles_model", build_first_principles_model(context["system_topic"]))
    if "student_lesson_pack" not in context:
        source_tags = context.get("source_tag_candidates") or []
        context["student_lesson_pack"] = build_student_lesson_pack(
            context["subject"],
            context["system_topic"],
            source_tags,
            None,
            context["first_principles_model"],
        )
    if "lesson_blueprint" in context:
        selection = context.get("knowledge_graph_selection")
        practice = context.get("knowledge_practice_selection")
        teaching_draft = context.get("teaching_draft")
        if not all(isinstance(item, dict) for item in (selection, practice, teaching_draft)):
            raise ValidationError(
                "lesson blueprint requires archived graph selection, practice, and teaching draft"
            )
        try:
            expected_blueprint = build_graph_lesson_blueprint(
                selection,
                practice,
                teaching_draft,
                [str(item) for item in context.get("linked_wrong_question_ids", [])],
            )
        except GraphLessonError as exc:
            raise ValidationError(str(exc)) from exc
        if context["lesson_blueprint"] != expected_blueprint:
            raise ValidationError(
                "lesson blueprint does not match its archived graph, practice, and teaching draft"
            )
    validate_knowledge_module_context(context)
    return context


def load_research_pack(path: Path) -> dict[str, Any]:
    try:
        pack = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid research_pack JSON: {exc}") from exc
    if not isinstance(pack, dict):
        raise ValidationError("research_pack candidate must be an object")
    if pack.get("research_status") == "agent_seeded_research_pack":
        raise ValidationError("apply-research-pack requires a live agent-researched pack, not the seeded fallback pack")
    return pack


def apply_research_pack(data_dir: Path, context_path: Path, research_pack_path: Path) -> dict[str, Any]:
    data_root = data_dir.resolve()
    resolved_context = context_path.resolve()
    if not resolved_context.is_relative_to(data_root):
        raise ValidationError("context must stay inside data_dir")

    context = load_context(context_path)
    pack = load_research_pack(research_pack_path)
    if pack.get("subject") != context["subject"]:
        raise ValidationError("research_pack.subject must match context.subject")
    if str(pack.get("topic", "")).strip() != context["system_topic"]:
        raise ValidationError("research_pack.topic must match context.system_topic")

    updated = dict(context)
    updated["research_pack"] = pack
    validate_knowledge_module_context(updated)
    atomic_write_json(context_path, updated)
    return {
        "context_path": str(context_path),
        "research_status": pack["research_status"],
        "source_count": len(pack["sources"]),
    }


def render_math_text(raw: str) -> str:
    return render_html_math(raw, stacked_fractions=True)


def render_list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{render_math_text(item)}</li>" for item in items) + "</ul>"


def render_student_facing_list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{render_math_text(student_facing_text(item))}</li>" for item in items) + "</ul>"


def compact_text(raw: str, limit: int = 96) -> str:
    text = re.sub(r"\s+", " ", str(raw)).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip("，。；;、 ") + "…"


def plain_text(raw: str) -> str:
    return re.sub(r"\s+", " ", str(raw)).strip()


def student_facing_text(raw: str) -> str:
    text = plain_text(raw)
    replacements = [
        ("学生答案", "你当时的答案"),
        ("学生画像", "你的学习设置"),
        ("学生档案缺失", "学习档案缺失"),
        ("学生档案", "学习设置"),
        ("学生已经", "你已经"),
        ("学生会", "你会"),
        ("学生容易", "你容易"),
        ("学生能", "你能"),
        ("学生自己", "你自己"),
        ("学生上次", "你上次"),
        ("让学生", "让你"),
        ("学生", "你"),
        ("一个同学的", "一种"),
        ("同学把", "把"),
        ("同学", "解法"),
        ("老师批改", "批改"),
        ("被老师批改过", "被批改过"),
        ("老师怎么带", "你怎么做"),
        ("老师", "这一步"),
        ("教师", "学习引导"),
        ("家长", ""),
        ("教学资源", "学习资源"),
        ("教学", "学习"),
        ("本模块", "这一关"),
    ]
    for old, new in replacements:
        text = text.replace(old, new)
    return re.sub(r"\s+", " ", text).strip()


def render_problem_anchors(context: dict[str, Any]) -> str:
    cards = []
    for anchor in context["problem_anchors"]:
        cards.append(
            '<article class="flash-card">'
            f'<p class="small-label">{html.escape(anchor["wrong_question_id"])}</p>'
            f'<h3>{render_math_text(anchor["question"])}</h3>'
            '<div class="answer-line">'
            f'<p><strong>你当时的答案</strong>{render_math_text(anchor["student_answer"])}</p>'
            f'<p><strong>正确答案</strong>{render_math_text(anchor["correct_answer"])}</p>'
            f'<p><strong>错因线索</strong>{render_math_text(student_facing_text(anchor["mistake_analysis"]))}</p>'
            "</div>"
            "</article>"
        )
    return "".join(cards)


def render_knowledge_atoms(context: dict[str, Any]) -> str:
    cards = []
    for atom in context["knowledge_atoms"]:
        cards.append(
            '<article class="flash-card concept-card">'
            f'<p class="small-label">{html.escape(atom["atom_id"])}</p>'
            f'<h3>{render_math_text(student_facing_text(atom["title"]))}</h3>'
            f'<p>{render_math_text(student_facing_text(atom["first_principle"]))}</p>'
            "<details><summary>前置能力</summary>"
            f"{render_student_facing_list(atom['prerequisites'])}"
            "</details>"
            "<details><summary>常见误区</summary>"
            f"{render_student_facing_list(atom['common_misconceptions'])}"
            "</details>"
            "</article>"
        )
    return "".join(cards)


def render_phase1_contract(context: dict[str, Any]) -> str:
    contract = context["phase1_contract"]
    learner = contract["learner_context"]
    return (
        '<div class="analysis-grid">'
        '<article class="flash-card concept-card">'
        '<span class="flash-kicker">大问题</span>'
        f'<p class="big-idea">{render_math_text(contract["big_question"])}</p>'
        f'<p>{render_math_text(student_facing_text(contract["student_gap"]))}</p>'
        '<div class="answer-line">'
        f'<p><strong>学到什么程度</strong>{render_math_text(contract["target_mastery"])}</p>'
        "</div>"
        "</article>"
        '<article class="flash-card practice-card">'
        '<span class="flash-kicker">你的学习设置</span>'
        f'<p><strong>年级/阶段</strong> {render_math_text(learner["grade_level"])} {render_math_text(learner["current_term"])}</p>'
        f'<p><strong>讲解偏好</strong> {render_math_text(learner["explanation_style"])}</p>'
        f'<p><strong>怎么练</strong> {render_math_text(student_facing_text(contract["main_interaction"]))}</p>'
        "</article>"
        "</div>"
    )


def render_variant_taxonomy(context: dict[str, Any]) -> str:
    cards = []
    for variant in context["knowledge_context_pack"]["variant_taxonomy"]:
        cards.append(
            '<article class="flash-card">'
            f'<p class="small-label">{html.escape(variant["variant_id"])}</p>'
            f'<h3>{render_math_text(variant["title"])}</h3>'
            f'<p>{render_math_text(variant["recognition_cue"])}</p>'
            '<div class="answer-line">'
            f'<p><strong>容易掉坑</strong>{render_math_text(student_facing_text(variant["student_risk"]))}</p>'
            "</div>"
            "</article>"
        )
    return "".join(cards)


def render_conceptest(context: dict[str, Any]) -> str:
    choices = []
    for choice in context["conceptest"]["choices"]:
        choices.append(
            '<article class="choice">'
            f'<p><strong>{html.escape(choice["label"])}</strong> {render_math_text(choice["text"])}</p>'
            "<details><summary>诊断反馈</summary>"
            f'<p>{render_math_text(choice["diagnosis"])}</p>'
            "</details>"
            "</article>"
        )
    return (
        '<article class="wide-card practice-card">'
        '<h3>ConcepTest：先判断本质，再计算</h3>'
        f'<p>{render_math_text(context["conceptest"]["question"])}</p>'
        '<div class="choice-list">'
        + "".join(choices)
        + "</div>"
        "</article>"
    )


def render_dynamic_plan(context: dict[str, Any]) -> str:
    plan = context["dynamic_visual_plan"]
    steps = "".join(f'<article class="step-box"><p>{render_math_text(step)}</p></article>' for step in plan["steps"])
    return (
        '<article class="wide-card">'
        '<h3>动态演示骨架 <span class="section-key">dynamic_visual_plan</span></h3>'
        f'<p>{render_math_text(plan["summary"])}</p>'
        '<div class="step-list">'
        + steps
        + "</div>"
        "<details><summary>怎么用这张动态图</summary>"
        "<p>先看路径，再遮住提示自己复述一遍。</p>"
        "</details>"
        "</article>"
    )


def render_scaffolded_examples(context: dict[str, Any]) -> str:
    cards = []
    for example in context["scaffolded_examples"]:
        cards.append(
            '<article class="wide-card">'
            f'<h3>跟着做一题 <span class="section-key">{html.escape(example["anchor_wrong_question_id"])}</span></h3>'
            f'<p>{render_math_text(student_facing_text(example["teaching_goal"]))}</p>'
            f'{render_list(example["visible_steps"])}'
            "<details><summary>逐步撤架</summary>"
            f'<p>{render_math_text(student_facing_text(example["fade_out_plan"]))}</p>'
            "</details>"
            "</article>"
        )
    return "".join(cards)


def render_xiaohei_plans(context: dict[str, Any], data_dir: Path, page_path: Path) -> str:
    cards = []
    for item in context["teaching_illustrations"]:
        if not item.get("image_ref"):
            continue
        image_path = data_dir / item["image_ref"]
        relative_ref = os.path.relpath(image_path, start=page_path.parent)
        image = (
            f'<img class="xiaohei-image" src="{html.escape(relative_ref, quote=True)}" '
            f'alt="{html.escape(student_facing_text(item.get("alt_text", "小黑学习漫画")), quote=True)}">'
        )
        cards.append(
            '<article class="flash-card comic-card">'
            f'<p class="small-label">{html.escape(item["purpose"])}</p>'
            f'<h3>{render_math_text(student_facing_text(item["core_idea"]))}</h3>'
            f"{image}"
            "</article>"
        )
    return "".join(cards)


def render_xiaohei_plan_section(context: dict[str, Any], data_dir: Path, page_path: Path) -> str:
    plans = render_xiaohei_plans(context, data_dir, page_path)
    if not plans:
        return ""
    return (
        '<article class="wide-card">'
        "<h3>小黑漫画</h3>"
        f'<div class="atom-grid">{plans}</div>'
        "</article>"
    )


def render_transfer_tasks(context: dict[str, Any]) -> str:
    cards = []
    for task in context["transfer_tasks"]:
        cards.append(
            '<article class="flash-card practice-card">'
            f'<p class="small-label">{html.escape(task["bloom_level"])}</p>'
            f'<h3>{render_math_text(task["question"])}</h3>'
            "<details><summary>达标标准</summary>"
            f'<p>{render_math_text(task["success_criteria"])}</p>'
            "</details>"
            "</article>"
        )
    return "".join(cards)


def render_pre_post(context: dict[str, Any]) -> str:
    def render_check_items(items: list[dict[str, Any]]) -> str:
        return "".join(
            '<article class="flash-card">'
            f'<h3>{render_math_text(item["question"])}</h3>'
            "<details><summary>参考判断</summary>"
            f'<p>{render_math_text(item.get("expected_answer", item.get("purpose", "")))}</p>'
            "</details>"
            "</article>"
            for item in items
        )

    return (
        '<div class="trap-practice-grid">'
        '<section class="method-stack">'
        '<h3>进入前先测</h3>'
        + render_check_items(context["pretest"])
        + "</section>"
        '<section class="method-stack">'
        '<h3>学完后自查</h3>'
        + render_check_items(context["posttest"])
        + "</section>"
        "</div>"
    )


def render_module_body(context: dict[str, Any], data_dir: Path, page_path: Path) -> str:
    return f"""
    <section id="stage-analysis" class="lesson-stage">
      <h2>大问题 <span>phase 1 contract</span></h2>
      {render_phase1_contract(context)}
    </section>
    <section id="stage-atoms" class="lesson-stage">
      <h2>知识地图 <span>KCP + atomic decomposition</span></h2>
      <article class="wide-card">
        <h3>变式分类</h3>
        <div class="atom-grid">{render_variant_taxonomy(context)}</div>
      </article>
      <article class="wide-card">
        <h3>知识原子</h3>
        <div class="atom-grid">{render_knowledge_atoms(context)}</div>
      </article>
    </section>
    <section id="stage-method" class="lesson-stage">
      <h2>搭方法 <span>scaffold + dynamic</span></h2>
      <div class="method-stack">
        {render_dynamic_plan(context)}
        {render_scaffolded_examples(context)}
        {render_xiaohei_plan_section(context, data_dir, page_path)}
      </div>
    </section>
    <section id="stage-practice" class="lesson-stage">
      <h2>练迁移 <span>checks + transfer</span></h2>
      <div class="method-stack">
        {render_conceptest(context)}
        {render_pre_post(context)}
        <div class="atom-grid">{render_transfer_tasks(context)}</div>
      </div>
    </section>
    <section id="stage-evidence" class="lesson-stage">
      <h2>错题证据 <span>supporting evidence</span></h2>
      <div class="evidence-grid">{render_problem_anchors(context)}</div>
    </section>
    """


def render_module_page(data_dir: Path, context_path: Path) -> dict[str, Any]:
    context = load_context(context_path)
    html_ref = f"knowledge-modules/{context['subject']}/{context['normalized_topic']}/index.html"
    html_path = data_dir / html_ref
    title = f"系统学习：{context['system_topic']}"
    meta = (
        f"{context['subject']} · {len(context['linked_wrong_question_ids'])} 道错题证据 · "
        f"{context['generated_at']}"
    )
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    markup = (
        template.replace("{{title}}", html.escape(title))
        .replace("{{meta}}", html.escape(meta))
        .replace("{{body}}", render_module_body(context, data_dir, html_path))
    )
    if "{{" in markup or "}}" in markup:
        raise ValidationError("knowledge module page contains unresolved placeholders")
    html_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(html_path, markup)
    metadata = {
        "module_id": context["module_id"],
        "subject": context["subject"],
        "system_topic": context["system_topic"],
        "context_ref": str(context_path.relative_to(data_dir)) if context_path.is_relative_to(data_dir) else str(context_path),
        "html_ref": html_ref,
        "linked_wrong_question_ids": context["linked_wrong_question_ids"],
        "generated_at": context["generated_at"],
        "status": "rendered",
    }
    atomic_write_json(html_path.parent / "metadata.json", metadata)
    return {"html_ref": html_ref, "html_path": str(html_path), "metadata_path": str(html_path.parent / "metadata.json")}


def render_courseware_slide(
    index: int,
    page_type: str,
    title: str,
    body: str,
    kicker: str = "",
    *,
    slide_id: str = "",
    hint: str = "",
    extra_attrs: str = "",
) -> str:
    safe_title = html.escape(title, quote=True)
    kicker_html = f'<span class="kicker">{html.escape(kicker)}</span>' if kicker else ""
    id_attr = f' id="{html.escape(slide_id, quote=True)}"' if slide_id else ""
    hint_attr = f' data-tsh="{html.escape(hint, quote=True)}"' if hint else ""
    attrs = f" {extra_attrs.strip()}" if extra_attrs.strip() else ""
    motion_kind = courseware_card_motion_kind(page_type, title)
    motion_strip = (
        ""
        if 'data-course-role="mechanism"' in extra_attrs or "data-blueprint-card" in extra_attrs
        else render_card_motion_strip(motion_kind, title) + "\n"
    )
    return (
        f'      <section class="dynamic-card"{id_attr} data-dynamic-card="true" '
        f'data-card-motion="{html.escape(motion_kind, quote=True)}" '
        f'data-page-type="{html.escape(page_type, quote=True)}" data-page-index="{index}" '
        f'data-title="{safe_title}"{hint_attr}{attrs}>\n'
        '        <div class="dynamic-card-inner">\n'
        f"{motion_strip}"
        f"          {kicker_html}\n"
        f"          <h2>{render_math_text(title)}</h2>\n"
        f"{body}\n"
        "        </div>\n"
        "      </section>"
    )


def courseware_hint(context: dict[str, Any], slide_id: str) -> str:
    return context.get("section_hints", {}).get(slide_id, "")


def courseware_card_motion_kind(page_type: str, title: str) -> str:
    if "靶场" in title:
        return "target"
    if "核心" in title or "本质" in title or "公式" in title:
        return "formula"
    if page_type == "quiz" or "测" in title or "ConcepTest" in title:
        return "choice"
    if page_type == "interactive" or "交互" in title or "分支" in title:
        return "branch"
    if page_type == "cover":
        return "map"
    return "pulse"


def render_card_motion_strip(motion_kind: str, title: str) -> str:
    strips = {
        "formula": [
            ("看形", f"先看 {title} 里的结构信号。"),
            ("圈整体", "把重复出现的一坨式子圈成整体。"),
            ("变形", "只做能让目标更短的变形。"),
            ("验算", "最后查括号、符号和正负。"),
        ],
        "branch": [
            ("点入口", "先选一个可能成立的入口。"),
            ("亮路径", "沿着入口看条件怎么走。"),
            ("查限制", "每一步都要查门票条件。"),
            ("回代", "把候选放回原题验一遍。"),
        ],
        "choice": [
            ("先判断", "先判断题目在考哪个本质。"),
            ("再选择", "带着理由选择，不靠感觉。"),
            ("看反馈", "看反馈定位错在哪一层。"),
            ("改策略", "把下一次的检查动作补上。"),
        ],
        "target": [
            ("瞄关键", "先瞄准真正的关键点。"),
            ("避干扰", "把像答案但不合法的干扰项排掉。"),
            ("命中", "命中以后说出为什么保留。"),
            ("复盘", "把本轮规则收进检查表。"),
        ],
        "map": [
            ("大问题", "先知道这节课要解决什么。"),
            ("核心卡", "再抓住最底层的知识卡。"),
            ("动态演示", "看结构如何一步步变形。"),
            ("练迁移", "最后换材料也能做。"),
        ],
        "pulse": [
            ("看见", "先看见对象。"),
            ("拆开", "再拆出关系。"),
            ("解释", "说清为什么这样做。"),
            ("迁移", "换题后复用同一套动作。"),
        ],
    }
    blocks = strips.get(motion_kind, strips["pulse"])
    frames = "".join(
        '<article class="animation-frame' + (" is-active" if index == 1 else "") + '" '
        f'data-animation-frame data-frame-index="{index}">'
        '<div class="compact-frame-row">'
        f'<span class="motion-block motion-{index}">{html.escape(label)}</span>'
        f'<span class="motion-arrow">→</span>'
        f'<strong>{render_math_text(caption)}</strong>'
        "</div>"
        f'<p class="animation-caption" data-animation-caption>{render_math_text(caption)}</p>'
        "</article>"
        for index, (label, caption) in enumerate(blocks, start=1)
    )
    return (
        '<div class="card-motion-rail explain-animation card-storyboard" data-card-motion-stage="true" '
        'data-explain-animation="true" data-video-like-animation="true" '
        f'aria-label="{html.escape(title, quote=True)} 动态路径">'
        f'<div class="animation-stage compact-animation-stage" data-animation-stage>{frames}</div>'
        f"{render_animation_controls()}"
        + "</div>"
    )


def render_animation_controls() -> str:
    return (
        '<div class="animation-controls">'
        '<button class="animation-play" type="button" data-play-animation>播放</button>'
        '<div class="animation-timeline" aria-hidden="true" data-animation-timeline>'
        '<span class="animation-progress" data-animation-progress></span>'
        "</div>"
        "</div>"
    )


def render_formula_frame(index: int, visual: str, caption: str) -> str:
    return (
        '<article class="animation-frame' + (" is-active" if index == 1 else "") + '" '
        f'data-animation-frame data-frame-index="{index}">'
        f"{visual}"
        f'<p class="animation-caption" data-animation-caption>{render_math_text(caption)}</p>'
        "</article>"
    )


def render_courseware_cover(index: int, context: dict[str, Any]) -> str:
    phase1 = context["phase1_contract"]
    topic = context["system_topic"]
    if is_algebra_structure_topic(topic):
        ores = ["形状", "整体", "目标", "检查"]
        chain = ["先看形", "圈整体", "倒推目标", "再计算"]
    elif is_power_equals_one_topic(topic):
        ores = ["底数", "指数", "目标", "限制"]
        chain = ["先拆题", "列入口", "查门票", "回代验"]
    else:
        ores = ["对象", "关系", "边界", "迁移"]
        chain = ["圈对象", "看关系", "查边界", "再迁移"]
    body = (
        '<div class="cover-grid">'
        '<div class="stack">'
        f'<h1>系统学习：{render_math_text(topic)}</h1>'
        f'<p class="core-line">{render_math_text(phase1["big_question"])}</p>'
        f'<p class="muted">{render_math_text(phase1["target_mastery"])}</p>'
        "</div>"
        '<div class="hero-map" aria-label="minecraft knowledge map">'
        '<div class="hero-row">'
        + "".join(f'<div class="ore">{html.escape(item)}</div>' for item in ores)
        + "</div>"
        + '<div class="arrow-chain">'
        + "".join(f'<span>{html.escape(item)}</span>' for item in chain)
        + "</div>"
        + f'<p class="muted">{render_math_text(student_facing_text(context["abt"]["therefore"]))}</p>'
        + "</div>"
        "</div>"
    )
    return render_courseware_slide(
        index,
        "cover",
        "学习地图",
        body,
        "",
        slide_id="stage-cover",
        hint=courseware_hint(context, "stage-problem-anchor"),
    )


def render_courseware_entry(index: int, context: dict[str, Any]) -> str:
    phase1 = context["phase1_contract"]
    pack = context["student_lesson_pack"]
    diagnostic = context["pretest"][0] if context.get("pretest") else None
    diagnostic_html = ""
    if diagnostic is not None:
        diagnostic_html = (
            '<article class="entry-diagnostic" data-pretest="integrated">'
            '<p class="small-label">先判断，不急着算</p>'
            f'<h3>{render_math_text(diagnostic["question"])}</h3>'
            '<p class="muted">先在心里说出你看见的结构，再进入下一张卡。</p>'
            "</article>"
        )
    body = (
        '<div class="entry-board" data-problem-anchor="integrated" '
        'data-student-lesson-pack="true">'
        '<section class="entry-main">'
        f'<h1>{render_math_text(context["system_topic"])}</h1>'
        f'<p class="core-line">{render_math_text(phase1["big_question"])}</p>'
        f'<p>{render_math_text(compact_text(student_facing_text(phase1["student_gap"]), 110))}</p>'
        f'<p class="slogan">{render_math_text(pack["student_slogan"])}</p>'
        "</section>"
        '<aside class="entry-target">'
        '<p class="small-label">这次真正要带走</p>'
        f'<h3>{render_math_text(pack["core_move"])}</h3>'
        f'<p>{render_math_text(pack["core_insight"])}</p>'
        f"{diagnostic_html}"
        "</aside>"
        "</div>"
    )
    return render_courseware_slide(
        index,
        "cover",
        "这次要打通什么",
        body,
        "Start",
        slide_id="stage-entry",
        hint=courseware_hint(context, "stage-problem-anchor"),
        extra_attrs='data-course-role="entry"',
    )


def render_graph_mechanism_animation(mechanism: dict[str, Any]) -> str:
    mechanism_id = str(mechanism.get("mechanism_id", ""))
    if mechanism_id == "formula-origin":
        frames = [
            ("(a+b)(a+b)", "平方先还原成两个相同括号相乘。"),
            ("a^2+ab+ba+b^2", "分配律产生两次交叉相乘。"),
            ("a^2+2ab+b^2", "ab 与 ba 是同类项，合成 2ab。"),
            ("(a+b)^2=a^2+2ab+b^2", "公式只是把完整乘法过程压缩起来。"),
        ]
    elif mechanism_id == "reverse-and-branches":
        frames = [
            ("x^2+kx+16", "先由首末项锁定 x 和 4。"),
            ("2·x·4=8x", "中间项必须是两倍乘积。"),
            ("(x+4)^2 / (x-4)^2", "同样的首末项对应正负两条分支。"),
            ("k=8 或 k=-8", "平方结构完整，两个参数都要保留。"),
        ]
    elif mechanism_id == "formula-strategy":
        frames = [
            ("(a+b)^2+(a-b)^2", "先看整体，不要立刻把所有项算散。"),
            ("a^2+2ab+b^2+a^2-2ab+b^2", "展开后把同类结构排到一起。"),
            ("+2ab-2ab=0", "相反的交叉项自动抵消。"),
            ("2a^2+2b^2", "目标变短后再停止变形。"),
        ]
    elif mechanism_id == "return-and-extrema":
        frames = [
            ("(x-3y)^2+(y+1)^2-10", "先把变化部分配成平方。"),
            ("两个平方都 ≥ 0", "平方项只能把结果向上抬。"),
            ("x-3y=0 且 y+1=0", "要取最低点，平方项必须同时为零。"),
            ("最小值=-10；开平方仍要保留 ±", "最后保留常数和平方返回时的两个方向。"),
        ]
    else:
        return render_mini_animation(str(mechanism.get("animation_kind") or "generic"))
    return render_video_like_animation(
        str(mechanism.get("animation_kind") or mechanism_id),
        [
            (
                '<div class="formula-track">'
                f'<span class="formula-chip result">{render_math_text(formula)}</span>'
                "</div>",
                caption,
            )
            for formula, caption in frames
        ],
    )


def render_blueprint_area_model(step: dict[str, Any]) -> str:
    visible = set(str(item) for item in step.get("visible_parts", []))
    highlighted = set(str(item) for item in step.get("highlight_parts", []))

    def part(part_id: str, x: int, y: int, width: int, height: int, label: str, fill: str) -> str:
        classes = ["area-part"]
        if part_id in visible:
            classes.append("is-visible")
        if part_id in highlighted:
            classes.append("is-highlighted")
        return (
            f'<g class="{" ".join(classes)}" data-area-part="{html.escape(part_id, quote=True)}">'
            f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="{fill}"></rect>'
            f'<text x="{x + width / 2}" y="{y + height / 2}" text-anchor="middle" dominant-baseline="middle">{html.escape(label)}</text>'
            "</g>"
        )

    return (
        '<svg class="area-model" viewBox="0 0 260 260" role="img" '
        'aria-label="边长 a+b 的正方形面积拆分">'
        + part("a2", 20, 20, 160, 160, "a²", "#bfe5a7")
        + part("ab-top", 180, 20, 60, 160, "ab", "#9fd1f4")
        + part("ab-side", 20, 180, 160, 60, "ab", "#9fd1f4")
        + part("b2", 180, 180, 60, 60, "b²", "#f4d86d")
        + '<rect class="area-outline" x="20" y="20" width="220" height="220"></rect>'
        "</svg>"
    )


def render_blueprint_state_items(
    step: dict[str, Any],
    items: list[tuple[str, str]],
    css_class: str,
) -> str:
    visible = set(str(item) for item in step.get("visible_parts", []))
    highlighted = set(str(item) for item in step.get("highlight_parts", []))
    rendered = []
    for item_id, label in items:
        classes = [f"{css_class}-item"]
        if item_id in visible:
            classes.append("is-visible")
        if item_id in highlighted:
            classes.append("is-highlighted")
        rendered.append(
            f'<span class="{" ".join(classes)}" data-visual-part="{html.escape(item_id, quote=True)}">'
            f"{render_math_text(label)}</span>"
        )
    return f'<div class="{css_class}" aria-hidden="true">' + "".join(rendered) + "</div>"


def render_blueprint_step_visual(spec: dict[str, Any], step: dict[str, Any]) -> str:
    visual_kind = str(spec.get("visual_kind", "formula_trace"))
    if visual_kind == "area_model":
        visual = render_blueprint_area_model(step)
    elif visual_kind == "branch_compare":
        visible = set(str(item) for item in step.get("visible_parts", []))
        visual = (
            '<div class="branch-compare" aria-hidden="true">'
            f'<span class="branch-node {"is-visible" if "stem" in visible else ""}">首末项</span>'
            '<span class="branch-arrow">→</span>'
            f'<span class="branch-node {"is-visible" if "positive-branch" in visible else ""}">+2ab</span>'
            f'<span class="branch-node {"is-visible" if "negative-branch" in visible else ""}">-2ab</span>'
            "</div>"
        )
    elif visual_kind == "three_entry_model":
        visual = render_blueprint_state_items(
            step,
            [
                ("base-one", "A=1"),
                ("negative-one", "A=-1，B为偶整数"),
                ("zero-exponent", "B=0，A≠0"),
            ],
            "three-entry-model",
        )
    elif visual_kind == "negative_pairing":
        visual = render_blueprint_state_items(
            step,
            [("n1", "-1"), ("n2", "-1"), ("n3", "-1"), ("n4", "-1")],
            "negative-pairing",
        )
    elif visual_kind == "candidate_filter":
        visual = render_blueprint_state_items(
            step,
            [
                ("branches", "列三分支"),
                ("candidates", "求候选"),
                ("checks", "条件+回代"),
                ("final", "最终答案"),
            ],
            "candidate-filter",
        )
    else:
        visual = '<div class="formula-trace-mark" aria-hidden="true">符号追踪</div>'
    return (
        '<div class="blueprint-visual">'
        + visual
        + f'<div class="blueprint-formula">{render_math_text(str(step["formula"]))}</div>'
        + "</div>"
    )


def render_blueprint_animation(spec: dict[str, Any]) -> str:
    steps = list(spec["steps"])
    frames = []
    for index, step in enumerate(steps):
        history = "".join(
            '<li class="history-step' + (" is-current" if history_index == index else "") + '">'
            f'<span>{history_index + 1}</span>{render_math_text(str(history_step["formula"]))}'
            "</li>"
            for history_index, history_step in enumerate(steps[: index + 1])
        )
        frames.append(
            '<article class="animation-frame' + (" is-active" if index == 0 else "") + '" '
            f'data-animation-frame data-frame-index="{index + 1}">'
            '<div class="blueprint-animation-layout">'
            + render_blueprint_step_visual(spec, step)
            + '<div class="blueprint-narration">'
            f'<p class="animation-caption" data-animation-caption>{render_math_text(str(step["caption"]))}</p>'
            f'<ol class="animation-history">{history}</ol>'
            "</div></div></article>"
        )
    return (
        '<div class="blueprint-animation explain-animation" data-explain-animation="true" '
        'data-blueprint-animation="true" data-animation-autoplay="false" '
        f'data-animation-kind="{html.escape(str(spec["visual_kind"]), quote=True)}">'
        f'<p class="animation-goal">先看什么：{render_math_text(str(spec["goal"]))}</p>'
        f'<div class="animation-stage blueprint-animation-stage" data-animation-stage>{"".join(frames)}</div>'
        '<div class="animation-controls blueprint-animation-controls">'
        '<button type="button" data-animation-prev aria-label="上一步">←</button>'
        '<button type="button" data-play-animation>自动播放</button>'
        '<button type="button" data-animation-next aria-label="下一步">→</button>'
        '<button type="button" data-animation-replay>重播</button>'
        f'<span class="animation-step-count" data-animation-step-count>1 / {len(steps)}</span>'
        '<div class="animation-timeline" aria-hidden="true" data-animation-timeline>'
        f'<span class="animation-progress" data-animation-progress style="transform:scaleX({1 / len(steps):.4f})"></span>'
        "</div></div></div>"
    )


def render_blueprint_entry(index: int, context: dict[str, Any], card: dict[str, Any]) -> str:
    unit = context["lesson_blueprint"]["active_learning_unit"]
    body = (
        '<div class="blueprint-entry">'
        '<article class="blueprint-question">'
        f'<p class="small-label">{render_math_text(str(unit["title"]))}</p>'
        f'<p class="core-line">{render_math_text(str(card["big_question"]))}</p>'
        f'<p>{render_math_text(str(unit["learning_goal"]))}</p>'
        "</article>"
        '<article class="entry-diagnostic">'
        '<p class="small-label">先判断，不急着算</p>'
        f'<h3>{render_math_text(str(card["diagnostic_question"]))}</h3>'
        f'<p class="muted">{render_math_text(str(card["diagnostic_hint"]))}</p>'
        "</article>"
        + render_blueprint_evidence(context)
        + "</div>"
    )
    return render_courseware_slide(
        index,
        "cover",
        str(card["title"]),
        body,
        "Start",
        slide_id="stage-entry",
        extra_attrs='data-course-role="entry" data-blueprint-card="true"',
    )


def render_blueprint_evidence(context: dict[str, Any]) -> str:
    anchors_by_id = {
        str(anchor.get("wrong_question_id")): anchor
        for anchor in context.get("problem_anchors", [])
        if isinstance(anchor, dict) and anchor.get("wrong_question_id")
    }
    cards = []
    for wrong_id in context.get("anchor_wrong_question_ids", []):
        anchor = anchors_by_id.get(str(wrong_id))
        if anchor is None:
            raise ValidationError(f"missing problem anchor for visible evidence: {wrong_id}")
        cards.append(
            '<article class="blueprint-evidence-card" data-wrong-question-evidence="true" '
            f'data-wrong-question-id="{html.escape(str(wrong_id), quote=True)}">'
            f'<p class="small-label">{html.escape(str(wrong_id))}</p>'
            '<p data-evidence-field="question"><strong>原题：</strong>'
            f'{render_math_text(str(anchor["question"]))}</p>'
            '<p data-evidence-field="student_answer"><strong>你当时的答案：</strong>'
            f'{render_math_text(str(anchor["student_answer"]))}</p>'
            '<p data-evidence-field="mistake_analysis"><strong>错因：</strong>'
            f'{render_math_text(student_facing_text(str(anchor["mistake_analysis"])))}</p>'
            "</article>"
        )
    if not cards:
        return ""
    return (
        '<section class="blueprint-evidence" data-visible-mistake-evidence="true">'
        '<h3>这节课为什么为你推荐</h3>'
        '<div class="blueprint-evidence-grid">'
        + "".join(cards)
        + "</div></section>"
    )


def render_blueprint_mechanism(index: int, card: dict[str, Any]) -> str:
    source_ids = ",".join(str(item) for item in card["source_node_ids"])
    body = (
        '<article class="blueprint-mechanism" data-core-card>'
        f'<p class="first-principle-line">{render_math_text(str(card["core_sentence"]))}</p>'
        f'<p class="friendly-explanation">{render_math_text(str(card["explanation"]))}</p>'
        + render_blueprint_animation(card["animation_spec"])
        + '<div class="blueprint-notes">'
        f'<p><strong>打个比方</strong>{render_math_text(str(card["analogy"]))}</p>'
        f'<p><strong>看个小例子</strong>{render_math_text(str(card["worked_example"]))}</p>'
        f'<p class="trap-line"><strong>容易掉坑</strong>{render_math_text(str(card["misconception"]))}</p>'
        "</div>"
        '<div class="blueprint-check">'
        f'<strong>轮到你：</strong>{render_math_text(str(card["check"]))}'
        "</div></article>"
    )
    return render_courseware_slide(
        index,
        "concept",
        str(card["title"]),
        body,
        f"0{index}",
        slide_id=f'stage-{html.escape(str(card["card_id"]), quote=True)}',
        extra_attrs=(
            'data-course-role="mechanism" data-blueprint-card="true" '
            f'data-source-node-ids="{html.escape(source_ids, quote=True)}"'
        ),
    )


def render_blueprint_summary(index: int, card: dict[str, Any]) -> str:
    body = (
        '<article class="blueprint-summary">'
        "<ol>"
        + "".join(f"<li>{render_math_text(str(item))}</li>" for item in card["checklist"])
        + "</ol>"
        f'<p class="core-line">{render_math_text(str(card["final_sentence"]))}</p>'
        "</article>"
    )
    return render_courseware_slide(
        index,
        "concept",
        str(card["title"]),
        body,
        "Summary",
        slide_id="stage-summary",
        extra_attrs='data-course-role="summary" data-blueprint-card="true"',
    )


def render_courseware_mechanism_cards(
    start_index: int, context: dict[str, Any]
) -> list[str]:
    mechanisms = list(context["first_principles_model"]["mechanisms"])
    if len(mechanisms) < 3:
        raise ValidationError("courseware requires at least three teaching mechanisms")
    groups = [[mechanisms[0]], [mechanisms[1]], mechanisms[2:]]
    titles = ["核心原理", "关键分支", "组合与迁移"]
    slides = []
    for offset, (title, group) in enumerate(zip(titles, groups)):
        blocks = []
        for mechanism in group:
            source_ids = ",".join(str(item) for item in mechanism.get("source_node_ids", []))
            blocks.append(
                '<article class="mechanism-block" data-core-card data-core-teaching-card '
                f'data-knowledge-node-ids="{html.escape(source_ids, quote=True)}">'
                f'<h3>{render_math_text(mechanism["label"])}</h3>'
                f'<p class="first-principle-line">{render_math_text(mechanism["first_principle"])}</p>'
                f'{render_graph_mechanism_animation(mechanism)}'
                '<div class="mechanism-notes">'
                f'<p><strong>形象比喻</strong>{render_math_text(mechanism.get("metaphor", mechanism["first_principle"]))}</p>'
                f'<p><strong>换一个例子</strong>{render_math_text(mechanism.get("variant_example", mechanism.get("simple_example", "")))}</p>'
                f'<p class="trap-line"><strong>最容易错</strong>{render_math_text(mechanism.get("trap", mechanism.get("keep_rule", "")))}</p>'
                "</div>"
                "</article>"
            )
        body = (
            '<div class="mechanism-stage" data-first-principles-model="true">'
            + "".join(blocks)
            + "</div>"
        )
        slides.append(
            render_courseware_slide(
                start_index + offset,
                "concept",
                title,
                body,
                f"0{offset + 1}",
                slide_id=f"stage-mechanism-{offset + 1}",
                hint=courseware_hint(context, "stage-core-model"),
                extra_attrs=(
                    'data-course-role="mechanism" data-scaffold="integrated" '
                    'data-main-interaction="integrated"'
                ),
            )
        )
    return slides


def render_courseware_problem_anchor(index: int, context: dict[str, Any]) -> str:
    phase1 = context["phase1_contract"]
    if is_algebra_structure_topic(context["system_topic"]):
        choices = [
            {
                "label": "为什么我一展开就容易漏项？",
                "feedback": "后面会先训练看公式形状，避免把交叉项、符号和常数项算丢。",
            },
            {
                "label": "什么时候该把一坨式子当整体？",
                "feedback": "后面会重点圈重复整体，保护括号和指数结构。",
            },
            {
                "label": "怎么从目标式倒推已知条件？",
                "feedback": "后面会先看目标需要凑平方、和差还是乘积，再回到已知条件。",
            },
        ]
    else:
        choices = [
            {
                "label": "为什么我明明会一个入口，还是会漏答案？",
                "feedback": "后面会重点盯住“漏掉的门”：每次计算前先问还有没有别的成立入口。",
            },
            {
                "label": "怎么判断题目到底在考公式，还是在考完整分类？",
                "feedback": "后面会把题目拆成对象、条件、目标、限制，训练你先看结构再动手。",
            },
            {
                "label": "怎样把这类题迁移到新表达式？",
                "feedback": "后面会用同一张分支地图迁移到新表达式，而不是背原题。",
            },
        ]
    buttons = "".join(
        '<button class="choice" type="button" '
        f'data-anchor-choice="{html.escape(choice["label"], quote=True)}" '
        f'data-feedback="{html.escape(choice["feedback"], quote=True)}">'
        f'{render_math_text(choice["label"])}'
        "</button>"
        for choice in choices
    )
    body = (
        '<div class="summary-board">'
        '<article class="card summary-card">'
        '<h3>先选今天要攻克的矿洞</h3>'
        '<div class="stack" data-choice-group>'
        f"{buttons}"
        '<p class="feedback">点一张卡，把学习目标聚焦到一个真实问题。</p>'
        "</div>"
        "</article>"
        '<article class="card">'
        '<h3>出题人真正想看什么</h3>'
        f'<p class="core-line">{render_math_text(compact_text(student_facing_text(phase1["student_gap"]), 88))}</p>'
        f'<p class="muted">{render_math_text(compact_text(student_facing_text(context["abt"]["but"]), 100))}</p>'
        '<p class="anchor-output">当前关注：<span data-anchor-output>还没选择。先点左边一张卡。</span></p>'
        "</article>"
        "</div>"
    )
    return render_courseware_slide(
        index,
        "interactive",
        "问题锚点",
        body,
        "Problem Anchor",
        slide_id="stage-problem-anchor",
        hint=courseware_hint(context, "stage-problem-anchor"),
    )


def render_courseware_objectives(index: int, context: dict[str, Any]) -> str:
    contract = context["phase1_contract"]
    learner = contract["learner_context"]
    if is_algebra_structure_topic(context["system_topic"]):
        goals = [
            contract["target_mastery"],
            "看到新式子时，先判断公式形状、重复整体和目标式方向。",
            "能用括号、交叉项、正负三项检查常见代数错误。",
        ]
    elif is_power_equals_one_topic(context["system_topic"]):
        goals = [
            contract["target_mastery"],
            "看到换皮题时，先拆底数、指数、目标值，再进入计算。",
            "能用完整分支检查漏解、错解和边界条件。",
        ]
    else:
        goals = [
            contract["target_mastery"],
            "看到换皮题时，先拆对象、关系、边界，再进入判断。",
            "能用结构检查误判、漏判和适用边界。",
        ]
    body = (
        '<div class="two-grid">'
        f'<article class="card"><h3>本节课通关标准</h3>{render_list(goals)}</article>'
        '<article class="card"><h3>按你的情况调节</h3>'
        f'<p><strong>阶段：</strong>{render_math_text(learner["grade_level"])} {render_math_text(learner["current_term"])}</p>'
        f'<p><strong>讲法：</strong>{render_math_text(learner["explanation_style"])}</p>'
        f'<p><strong>节奏：</strong>{render_math_text(contract["assessment_strategy"])}</p>'
        "</article>"
        "</div>"
    )
    return render_courseware_slide(index, "concept", "学习目标", body, "Objectives", slide_id="stage-objectives")


def render_courseware_check_page(
    index: int,
    title: str,
    items: list[dict[str, Any]],
    page_type: str,
    *,
    slide_id: str = "",
    hint: str = "",
) -> str:
    cards = []
    for item in items:
        cards.append(
            '<article class="mini-card">'
            f'<h3>{render_math_text(item["question"])}</h3>'
            "<details><summary>参考判断</summary>"
            f'<p>{render_math_text(item.get("expected_answer", item.get("purpose", "")))}</p>'
            "</details>"
            "</article>"
        )
    body = '<div class="grid-2">' + "".join(cards) + "</div>"
    return render_courseware_slide(index, page_type, title, body, "Check", slide_id=slide_id, hint=hint)


def render_mini_animation(animation_kind: str) -> str:
    if animation_kind == "cancel_terms":
        return render_video_like_animation(
            "cancel_terms",
            [
                (
                    '<div class="formula-track">'
                    f'<span class="formula-chip">{render_math_text("(a+b)^2+(a-b)^2")}</span>'
                    "</div>",
                    "先不要硬算，先看见：这是两个完全平方相加。",
                ),
                (
                    '<div class="formula-track">'
                    f'<span class="formula-chip stable">{render_math_text("a^2+2ab+b^2")}</span>'
                    '<span class="formula-chip stable">+</span>'
                    f'<span class="formula-chip stable">{render_math_text("a^2-2ab+b^2")}</span>'
                    "</div>",
                    "展开后按同类项排队，交叉项一正一负站在一起。",
                ),
                (
                    '<div class="formula-track">'
                    '<span class="formula-chip cancel">+2ab</span>'
                    '<span class="flow-arrow">抵消</span>'
                    '<span class="formula-chip cancel">-2ab</span>'
                    "</div>",
                    "关键动作：+2ab 和 -2ab 抵消，不是凭感觉删项。",
                ),
                (
                    '<div class="formula-track">'
                    f'<span class="formula-chip result">{render_math_text("2a^2+2b^2")}</span>'
                    "</div>",
                    "剩下两组平方项，所以结果变成 2a^2+2b^2。",
                ),
            ],
        )
    if animation_kind == "whole_box":
        return render_video_like_animation(
            "whole_box",
            [
                (
                    '<div class="box-flow">'
                    f'<span class="formula-chip whole-box">{render_math_text("3^m")}</span>'
                    "</div>",
                    "先把 3^m 当成一个完整箱子，不急着拆。",
                ),
                (
                    '<div class="box-flow">'
                    f'<span class="formula-chip whole-box">{render_math_text("3^m")}</span>'
                    '<span class="flow-arrow">=</span>'
                    f'<span class="formula-chip result">{render_math_text("x-2")}</span>'
                    "</div>",
                    "如果已知 3^m=x-2，就把整箱贴上 x-2 的标签。",
                ),
                (
                    '<div class="box-flow">'
                    f'<span class="formula-chip whole-box">{render_math_text("9^m")}</span>'
                    '<span class="flow-arrow">=</span>'
                    f'<span class="formula-chip stable">{render_math_text("(3^m)^2")}</span>'
                    "</div>",
                    "看到 9^m，要先改写成 (3^m)^2，别把箱子拆散。",
                ),
                (
                    '<div class="box-flow">'
                    f'<span class="formula-chip stable">{render_math_text("(3^m)^2")}</span>'
                    '<span class="flow-arrow">=</span>'
                    f'<span class="formula-chip result">{render_math_text("(x-2)^2")}</span>'
                    "</div>",
                    "整箱代入后必须保留括号，平方的是整个 x-2。",
                ),
            ],
        )
    if animation_kind == "target_backtracking":
        return render_video_like_animation(
            "target_backtracking",
            [
                (
                    '<div class="target-map">'
                    f'<span class="formula-chip result target">{render_math_text("目标：m+n")}</span>'
                    "</div>",
                    "先盯目标：题目真正要的是 m+n。",
                ),
                (
                    '<div class="target-map">'
                    f'<span class="formula-chip result target">{render_math_text("m+n")}</span>'
                    '<span class="flow-arrow back">藏在</span>'
                    f'<span class="formula-chip whole-box">{render_math_text("(m-n)(m+n)")}</span>'
                    "</div>",
                    "m+n 常藏在平方差分解后的乘积里。",
                ),
                (
                    '<div class="target-map">'
                    f'<span class="formula-chip stable">{render_math_text("m^2-n^2")}</span>'
                    '<span class="flow-arrow">=</span>'
                    f'<span class="formula-chip whole-box">{render_math_text("(m-n)(m+n)")}</span>'
                    "</div>",
                    "把已知的 m^2-n^2 变成能接住目标的接口。",
                ),
                (
                    '<div class="target-map">'
                    f'<span class="formula-chip clue">{render_math_text("已知 m-n")}</span>'
                    '<span class="flow-arrow">推出</span>'
                    f'<span class="formula-chip result">{render_math_text("m+n")}</span>'
                    "</div>",
                    "再把已知的 m-n 插进去，目标就被解出来。",
                ),
            ],
        )
    return render_video_like_animation(
        "generic",
        [
            ('<div class="box-flow"><span class="formula-chip whole-box">对象</span></div>', "先圈出题目真正研究的对象。"),
            (
                '<div class="box-flow"><span class="formula-chip whole-box">对象</span>'
                '<span class="flow-arrow">→</span><span class="formula-chip stable">关系</span></div>',
                "再看对象之间有什么稳定关系。",
            ),
            (
                '<div class="box-flow"><span class="formula-chip stable">关系</span>'
                '<span class="flow-arrow">→</span><span class="formula-chip result">边界</span></div>',
                "最后检查这个关系在哪些边界下成立。",
            ),
            ('<div class="box-flow"><span class="formula-chip result">可迁移规则</span></div>', "把对象、关系、边界合成可迁移的规则。"),
        ],
    )


def render_video_like_animation(animation_kind: str, frames: list[tuple[str, str]]) -> str:
    frame_html = "".join(
        render_formula_frame(index, visual, caption)
        for index, (visual, caption) in enumerate(frames, start=1)
    )
    return (
        '<div class="mini-animation explain-animation" data-mini-animation data-formula-morph="true" '
        'data-explain-animation="true" data-video-like-animation="true" '
        f'data-animation-kind="{html.escape(animation_kind, quote=True)}">'
        f'<div class="animation-stage" data-animation-stage>{frame_html}</div>'
        f"{render_animation_controls()}"
        "</div>"
    )


def render_courseware_core_model(index: int, context: dict[str, Any]) -> str:
    model = context["first_principles_model"]
    mechanism_cards = []
    teaching_cards = context.get("core_teaching_cards", [])
    teaching_by_id = {str(card.get("mechanism_id", "")): card for card in teaching_cards}
    for mechanism_index, mechanism in enumerate(model["mechanisms"]):
        animation_kind = str(mechanism.get("animation_kind") or "generic")
        simple_example = mechanism.get("simple_example") or f"小例子：{mechanism['candidate_prompt']}"
        teaching = teaching_by_id.get(str(mechanism.get("mechanism_id", "")))
        if teaching is None and mechanism_index < len(teaching_cards):
            teaching = teaching_cards[mechanism_index]
        metaphor = student_facing_text(str((teaching or {}).get("metaphor") or mechanism["first_principle"]))
        variant_example = student_facing_text(str((teaching or {}).get("variant_example") or simple_example))
        misconception = student_facing_text(str((teaching or {}).get("misconception") or mechanism["keep_rule"]))
        teaching_chips = (
            '<div class="teaching-chip-grid">'
            f'<p><strong>形象比喻</strong>{render_math_text(compact_text(metaphor, 42))}</p>'
            f'<p><strong>换皮例子</strong>{render_math_text(compact_text(variant_example, 42))}</p>'
            f'<p><strong>误区</strong>{render_math_text(compact_text(misconception, 42))}</p>'
            "</div>"
        )
        mechanism_cards.append(
            f'<article class="principle-tile" data-core-card data-core-teaching-card data-animation-kind="{html.escape(animation_kind, quote=True)}">'
            '<div class="core-card-head">'
            f'<p class="small-label">{html.escape(mechanism["condition"])}</p>'
            f'<h3>{render_math_text(mechanism["label"])}</h3>'
            "</div>"
            f'<p class="first-principle-line">{render_math_text(compact_text(mechanism["first_principle"], 58))}</p>'
            f'<p class="small-label">小例子动态：{render_math_text(compact_text(simple_example.replace("小例子：", "", 1), 38))}</p>'
            + render_mini_animation(animation_kind)
            + teaching_chips
            + "</article>"
        )
    body = (
        '<div class="principle-board" data-first-principles-model="true">'
        '<article class="card principle-hero">'
        f'<h3>{render_math_text(model["title"])}</h3>'
        f'<p class="core-line">{render_math_text(model["student_hook"])}</p>'
        f'<p class="anchor-output">沿着你的问题看：<span data-anchor-output>{render_math_text(model["core_question"])}</span></p>'
        "</article>"
        '<div class="principle-grid">'
        + "".join(mechanism_cards)
        + "</div>"
        "</div>"
    )
    return render_courseware_slide(
        index,
        "concept",
        "核心模型",
        body,
        "First Principle",
        slide_id="stage-core-model",
        hint=courseware_hint(context, "stage-core-model"),
    )


def render_courseware_research_pack(index: int, context: dict[str, Any]) -> str:
    pack = context["research_pack"]
    source_cards = []
    for source in pack["sources"][:4]:
        source_url = source["url"]
        if source_url.startswith(("http://", "https://")):
            title_markup = f'<a href="{html.escape(source_url, quote=True)}" target="_blank" rel="noreferrer">{render_math_text(student_facing_text(source["title"]))}</a>'
            link_markup = f'<a href="{html.escape(source_url, quote=True)}" target="_blank" rel="noreferrer">打开来源</a>'
        else:
            title_markup = render_math_text(student_facing_text(source["title"]))
            link_markup = render_math_text(student_facing_text(source_url))
        source_cards.append(
            '<article class="mini-card research-source">'
            f'<p class="small-label">{html.escape(student_facing_text(source["source_type"]))}</p>'
            f"<h3>{title_markup}</h3>"
            f'<p>{render_math_text(student_facing_text(source["usable_idea"]))}</p>'
            f'<p class="muted">{link_markup}</p>'
            "</article>"
        )
    body = (
        '<div class="stack" data-research-pack="true">'
        '<article class="card">'
        '<h3>这个方法从哪里来</h3>'
        '<p class="core-line">这些中文学习资料都指向同一件事：分类讨论不是多写几行，而是把所有可能入口列全，再逐个查条件。</p>'
        "</article>"
        '<div class="grid-4">'
        + "".join(source_cards)
        + "</div>"
        "</div>"
    )
    return render_courseware_slide(index, "concept", "调研依据：方法不是凭感觉", body, "Research", slide_id="stage-research")


def render_courseware_student_lesson_pack(index: int, context: dict[str, Any]) -> str:
    pack = context["student_lesson_pack"]
    reference = pack["reference"]
    reference_title = reference.get("canonical_name") or context["system_topic"]
    steps_html = "".join(
        f"<li>{render_math_text(student_facing_text(step))}</li>"
        for step in pack["micro_steps"]
    )
    checklist_html = "".join(
        f"<li>{render_math_text(student_facing_text(item))}</li>"
        for item in pack["method_card"]["exam_checklist"]
    )
    mapping_html = "".join(
        f"<li>{render_math_text(student_facing_text(item))}</li>"
        for item in pack["life_analogy"]["mapping"]
    )
    lens_html = "".join(
        '<span class="lens-chip">'
        f'<strong>{render_math_text(lens["label"])}</strong>'
        f'<small>{render_math_text(student_facing_text(lens["student_task"]))}</small>'
        "</span>"
        for lens in context.get("five_lens", [])
    )
    body = (
        '<div class="student-speed-path" data-student-lesson-pack="true">'
        '<section class="speed-hero">'
        '<div>'
        f'<p class="speed-tag">{html.escape(str(reference.get("grade_band") or "初中"))} · {render_math_text(reference_title)}</p>'
        f'<h3>{render_math_text(pack["core_move"])}</h3>'
        f'<p class="core-line">{render_math_text(pack["core_insight"])}</p>'
        f'<p class="slogan">{render_math_text(pack["student_slogan"])}</p>'
        "</div>"
        "</section>"
        '<section class="speed-grid">'
        '<article class="speed-block analogy-block">'
        '<p class="small-label">生活化比喻</p>'
        f'<h4>{render_math_text(pack["life_analogy"]["scene"])}</h4>'
        f'<p>{render_math_text(pack["life_analogy"]["one_sentence"])}</p>'
        f"<ul>{mapping_html}</ul>"
        "</article>"
        '<article class="speed-block wrong-right-block">'
        '<p class="small-label">错法 / 正法</p>'
        f'<h4>{render_math_text(pack["wrong_vs_right"]["wrong_label"])}</h4>'
        f'<p>{render_math_text(student_facing_text(pack["wrong_vs_right"]["wrong"]))}</p>'
        f'<h4>{render_math_text(pack["wrong_vs_right"]["right_label"])}</h4>'
        f'<p>{render_math_text(student_facing_text(pack["wrong_vs_right"]["right"]))}</p>'
        f'<p class="check-line">{render_math_text(student_facing_text(pack["wrong_vs_right"]["missing_check"]))}</p>'
        "</article>"
        '<article class="speed-block method-block">'
        '<p class="small-label">方法口诀</p>'
        f'<h4>{render_math_text(pack["method_card"]["mnemonic"])}</h4>'
        f"<ol>{checklist_html}</ol>"
        "</article>"
        "</section>"
        '<section class="lens-chip-row" data-five-lens="true">'
        f"{lens_html}"
        "</section>"
        '<section class="speed-steps">'
        "<h4>照这 5 步做一遍</h4>"
        f"<ol>{steps_html}</ol>"
        "</section>"
        "</div>"
    )
    return render_courseware_slide(
        index,
        "concept",
        "7分钟抓住本质",
        body,
        "7-Min",
        slide_id="stage-student-lesson-pack",
        hint=courseware_hint(context, "stage-student-lesson-pack"),
    )


def render_courseware_core_teaching_cards(index: int, context: dict[str, Any]) -> str:
    cards = []
    for card in context["core_teaching_cards"]:
        cards.append(
            '<article class="teaching-card" data-core-teaching-card>'
            f'<p class="small-label">{html.escape(card["mechanism_id"])}</p>'
            f'<h3>{render_math_text(card["title"])}</h3>'
            f'<p class="first-principle-line">{render_math_text(card["first_principle"])}</p>'
            f'<p><strong>形象比喻：</strong>{render_math_text(card["metaphor"])}</p>'
            f'<p><strong>最小例子：</strong>{render_math_text(card["minimal_example"])}</p>'
            f'<p><strong>换皮例子：</strong>{render_math_text(card["variant_example"])}</p>'
            f'<p class="trap-line"><strong>易错反例</strong>{render_math_text(card["misconception"])}</p>'
            "</article>"
        )
    body = (
        '<div class="stack">'
        '<article class="card"><p class="core-line">核心卡片是你真正要带走的东西：第一性原理 + 形象比喻 + 两个例子 + 一个误区。</p></article>'
        '<div class="grid-3">'
        + "".join(cards)
        + "</div></div>"
    )
    return render_courseware_slide(index, "concept", "核心知识卡：讲人话、给例子", body, "Cards", slide_id="stage-core-cards")


def render_courseware_knowledge_map(index: int, context: dict[str, Any]) -> str:
    atom_cards = []
    for atom in context["knowledge_atoms"]:
        atom_cards.append(
            '<article class="mini-card">'
            f'<p class="small-label">{html.escape(atom["atom_id"])}</p>'
            f'<h3>{render_math_text(atom["title"])}</h3>'
            f'<p>{render_math_text(compact_text(atom["first_principle"], 90))}</p>'
            "</article>"
        )
    body = '<div class="grid-3">' + "".join(atom_cards) + "</div>"
    return render_courseware_slide(index, "concept", "知识地图", body, "Map", slide_id="stage-knowledge-map")


def render_courseware_variant_taxonomy(index: int, context: dict[str, Any]) -> str:
    cards = []
    for variant in context["knowledge_context_pack"]["variant_taxonomy"]:
        cards.append(
            '<article class="branch">'
            f'<p class="small-label">{html.escape(variant["variant_id"])}</p>'
            f'<h3>{render_math_text(variant["title"])}</h3>'
            f'<p>{render_math_text(student_facing_text(variant["recognition_cue"]))}</p>'
            f'<p class="muted">坑点：{render_math_text(student_facing_text(variant["student_risk"]))}</p>'
            "</article>"
        )
    body = '<div class="branch-board">' + "".join(cards) + "</div>"
    return render_courseware_slide(index, "concept", "变式族：题目换皮，结构不变", body, "Variants", slide_id="stage-variants")


def render_courseware_five_lens(index: int, context: dict[str, Any]) -> str:
    cards = []
    for lens in context["five_lens"]:
        cards.append(
            '<article class="mini-card lens-card">'
            f'<p class="small-label">{html.escape(lens["lens_key"])}</p>'
            f'<h3>{render_math_text(lens["label"])}</h3>'
            f'<p>{render_math_text(student_facing_text(lens["student_task"]))}</p>'
            f'<p class="muted">你怎么练：{render_math_text(student_facing_text(lens["teacher_move"]))}</p>'
            f'<details><summary>通关表现</summary><p>{render_math_text(student_facing_text(lens["evidence_of_learning"]))}</p></details>'
            "</article>"
        )
    body = (
        '<div class="stack" data-five-lens="true">'
        '<article class="card"><h3>五个镜头看同一个本质</h3>'
        '<p class="core-line">从“看见结构”到“迁移新题”，中间不能跳步。</p></article>'
        '<div class="grid-3">'
        + "".join(cards[:3])
        + "</div>"
        '<div class="grid-2">'
        + "".join(cards[3:])
        + "</div></div>"
    )
    return render_courseware_slide(
        index,
        "concept",
        "深层理解：五个镜头",
        body,
        "Five Lens",
        slide_id="stage-five-lens",
        hint=courseware_hint(context, "stage-five-lens"),
    )


def render_branch_map_svg(variants: list[dict[str, Any]], system_topic: str) -> str:
    positions = [(378, 74), (164, 250), (378, 250), (592, 250)]
    is_power_topic = is_power_equals_one_topic(system_topic)
    is_algebra_topic = is_algebra_structure_topic(system_topic)
    root_top = "目标" if is_power_topic else ("代数" if is_algebra_topic else "系统")
    root_bottom = "A^B = 1" if is_power_topic else ("看结构" if is_algebra_topic else compact_text(system_topic, 14))
    if is_power_topic:
        caption = "先开全门，再查门票，最后回代验票"
    elif is_algebra_topic:
        caption = "先看形状，再圈整体，最后决定变形"
    else:
        caption = "先圈对象，再看关系，最后查边界"
    aria_label = "幂等于一的可点击分支地图" if is_power_topic else f"{system_topic} 的可点击结构地图"
    branch_nodes = []
    branch_lines = []
    for index, variant in enumerate(variants[:3], start=1):
        x, y = positions[index]
        key = html.escape(variant["variant_id"], quote=True)
        title = html.escape(compact_text(variant["title"], 12), quote=True)
        branch_lines.append(
            f'<line class="branch-path" x1="380" y1="116" x2="{x}" y2="{y - 44}" />'
        )
        branch_nodes.append(
            '<g class="branch-node branch-toggle" tabindex="0" role="button" '
            f'aria-label="{title}" data-branch-node="{key}" data-demo-branch data-demo-key="{key}" '
            f'data-demo-title="{html.escape(student_facing_text(variant["title"]), quote=True)}" '
            f'data-demo-cue="{html.escape(student_facing_text(variant["recognition_cue"]), quote=True)}" '
            f'data-demo-risk="{html.escape(student_facing_text(variant["student_risk"]), quote=True)}">'
            f'<rect x="{x - 92}" y="{y - 40}" width="184" height="80" rx="0" />'
            f'<text x="{x}" y="{y - 6}" text-anchor="middle">{title}</text>'
            f'<text x="{x}" y="{y + 22}" text-anchor="middle">门 {index}</text>'
            "</g>"
        )
    return (
        '<svg class="branch-map-svg" data-branch-map-svg="true" viewBox="0 0 760 340" '
        f'role="img" aria-label="{html.escape(aria_label, quote=True)}">'
        '<rect class="branch-map-bg" x="18" y="18" width="724" height="304" />'
        '<g class="branch-root">'
        '<rect x="262" y="40" width="236" height="78" />'
        f'<text x="380" y="72" text-anchor="middle">{html.escape(root_top)}</text>'
        f'<text x="380" y="100" text-anchor="middle">{html.escape(root_bottom)}</text>'
        "</g>"
        + "".join(branch_lines)
        + "".join(branch_nodes)
        + f'<text class="branch-map-caption" x="380" y="318" text-anchor="middle">{html.escape(caption)}</text>'
        "</svg>"
    )


def render_courseware_main_interaction(index: int, context: dict[str, Any]) -> str:
    interaction = context["main_interaction"]
    variants = context["knowledge_context_pack"]["variant_taxonomy"]
    model = context["first_principles_model"]
    if is_algebra_structure_topic(context["system_topic"]):
        rail_root = "代数<br>结构"
        rail_steps = ["选结构", "保整体", "查正负"]
        output_title = "点一个结构入口，让这条代数路径亮起来"
        candidate_hint = "点一个策略，先判断它该保留还是排除，再看结构理由。"
    elif is_power_equals_one_topic(context["system_topic"]):
        rail_root = "目标<br>A^B=1"
        rail_steps = ["开门", "查门票", "回代验票"]
        output_title = "点一扇门，让这条路径亮起来"
        candidate_hint = "点一个候选，先判断它该保留还是排除，再看门票条件。"
    else:
        rail_root = "系统<br>结构"
        rail_steps = ["选对象", "看关系", "查边界"]
        output_title = "点一个结构入口，让这条路径亮起来"
        candidate_hint = "点一个判断，先看它该保留还是排除，再看结构理由。"
    doors = "".join(
        '<button class="choice branch-toggle" type="button" data-demo-branch '
        f'data-demo-key="{html.escape(variant["variant_id"], quote=True)}" '
        f'data-demo-title="{html.escape(student_facing_text(variant["title"]), quote=True)}" '
        f'data-demo-cue="{html.escape(student_facing_text(variant["recognition_cue"]), quote=True)}" '
        f'data-demo-risk="{html.escape(student_facing_text(variant["student_risk"]), quote=True)}">'
        f'{render_math_text(variant["title"])}'
        "</button>"
        for variant in variants
    )
    tests = "".join(
        '<button class="candidate-chip" type="button" data-candidate-value '
        f'data-candidate-branch="{html.escape(test["branch"], quote=True)}" '
        f'data-candidate-test="{html.escape(test["test"], quote=True)}" '
        f'data-candidate-verdict="{html.escape(test["verdict"], quote=True)}" '
        f'data-candidate-reason="{html.escape(test["reason"], quote=True)}">'
        f'<span>{render_math_text(test["candidate"])}</span>'
        f'<strong>{render_math_text(test["verdict"])}</strong>'
        "</button>"
        for test in model["candidate_tests"]
    )
    body = (
        '<div class="demo-machine" data-demo data-main-interaction="true">'
        '<section class="interaction-stage">'
        f'<h3>{render_math_text(interaction["title"])}</h3>'
        f'{render_branch_map_svg(variants, context["system_topic"])}'
        '<div class="demo-control-panel">'
        f"{doors}"
        "</div>"
        "</section>"
        '<article class="demo-output" data-demo-output>'
        '<div class="demo-rail">'
        f'<div class="demo-node active">{rail_root}</div>'
        f'<div class="demo-node" data-demo-stage="branch">{render_math_text(rail_steps[0])}</div>'
        f'<div class="demo-node" data-demo-stage="limit">{render_math_text(rail_steps[1])}</div>'
        f'<div class="demo-node">{render_math_text(rail_steps[2])}</div>'
        "</div>"
        '<div class="demo-result" data-branch-detail>'
        f'<h3 data-demo-display-title>{render_math_text(output_title)}</h3>'
        '<p><strong>识别信号：</strong><span data-demo-display-cue>还没选择分支。</span></p>'
        '<p><strong>最容易踩坑：</strong><span data-demo-display-risk>只开自己熟悉的门，就会漏掉别的路。</span></p>'
        "</div>"
        '<div class="candidate-test-panel" data-candidate-test="true">'
        '<h3>候选值测试台</h3>'
        f'<p class="muted">{render_math_text(candidate_hint)}</p>'
        '<div class="candidate-grid">'
        f"{tests}"
        "</div>"
        '<p class="candidate-feedback" data-candidate-output>先点候选：保留不是凭感觉，排除也必须说出规则。</p>'
        "</div>"
        "</article>"
        "</div>"
    )
    return render_courseware_slide(
        index,
        "interactive",
        "主交互：三扇门分支地图",
        body,
        "Main Interaction",
        slide_id="stage-main-interaction",
        hint=courseware_hint(context, "stage-main-interaction"),
    )


def render_courseware_dynamic_demo(index: int, context: dict[str, Any]) -> str:
    plan = context["dynamic_visual_plan"]
    variants = context["knowledge_context_pack"]["variant_taxonomy"]
    if is_algebra_structure_topic(context["system_topic"]):
        demo_title = "代数积木：先别急着拆"
        root = "代数<br>结构"
        stages = ["选结构", "保整体", "再计算"]
        anchor_text = "先选一个问题锚点，再看结构。"
        display_title = "点左边一个结构，看看这条路怎么走"
    elif is_power_equals_one_topic(context["system_topic"]):
        demo_title = "矿洞机关：三扇门都要试"
        root = "目标<br>A^B=1"
        stages = ["开门<br>选入口", "查限制", "回代验"]
        anchor_text = "先选一个问题锚点，再开门。"
        display_title = "点左边一扇门，看看这条路怎么走"
    else:
        demo_title = "结构地图：先看底层关系"
        root = "系统<br>结构"
        stages = ["选对象", "看关系", "查边界"]
        anchor_text = "先选一个问题锚点，再看结构。"
        display_title = "点左边一个结构，看看这条路怎么走"
    buttons = "".join(
        '<button class="choice branch-toggle" type="button" data-demo-branch '
        f'data-demo-title="{html.escape(student_facing_text(variant["title"]), quote=True)}" '
        f'data-demo-cue="{html.escape(student_facing_text(variant["recognition_cue"]), quote=True)}" '
        f'data-demo-risk="{html.escape(student_facing_text(variant["student_risk"]), quote=True)}">'
        f'{render_math_text(variant["title"])}'
        "</button>"
        for variant in variants
    )
    body = (
        '<div class="demo-machine" data-demo>'
        '<article class="card">'
        f'<h3>{render_math_text(demo_title)}</h3>'
        f'<p>{render_math_text(plan["summary"])}</p>'
        f'<p class="anchor-output">当前关注：<span data-anchor-output>{render_math_text(anchor_text)}</span></p>'
        '<div class="demo-control-panel">'
        f"{buttons}"
        "</div>"
        "</article>"
        '<article class="demo-output" data-demo-output>'
        '<div class="demo-rail">'
        f'<div class="demo-node active">{root}</div>'
        f'<div class="demo-node" data-demo-stage="branch">{render_math_text(stages[0])}</div>'
        f'<div class="demo-node" data-demo-stage="limit">{render_math_text(stages[1])}</div>'
        f'<div class="demo-node">{render_math_text(stages[2])}</div>'
        "</div>"
        '<div class="demo-result">'
        f'<h3 data-demo-display-title>{render_math_text(display_title)}</h3>'
        '<p><strong>识别信号：</strong><span data-demo-display-cue>还没选择分支。</span></p>'
        '<p><strong>最容易踩坑：</strong><span data-demo-display-risk>只开自己熟悉的门，就会漏掉别的路。</span></p>'
        "</div>"
        "</div>"
        "</div>"
    )
    return render_courseware_slide(index, "interactive", "动态演示：从题面挖到分支", body, "Demo", slide_id="stage-dynamic-demo")


def render_courseware_scaffold(index: int, context: dict[str, Any]) -> str:
    example = context["scaffolded_examples"][0]
    cards = "".join(
        '<article class="mini-card">'
        f'<p class="small-label">BLOCK {step_index:02d}</p>'
        f'<h3>{render_math_text(step)}</h3>'
        "</article>"
        for step_index, step in enumerate(example["visible_steps"], start=1)
    )
    body = (
        '<div class="stack">'
        f'<article class="card"><h3>{render_math_text(student_facing_text(example["teaching_goal"]))}</h3><p class="muted">{render_math_text(student_facing_text(example["fade_out_plan"]))}</p></article>'
        '<div class="grid-4">'
        f"{cards}"
        "</div>"
        "</div>"
    )
    return render_courseware_slide(
        index,
        "concept",
        "脚手架例题：先搭，再撤",
        body,
        "Scaffold",
        slide_id="stage-scaffold",
        hint=courseware_hint(context, "stage-scaffold"),
    )


def render_courseware_conceptest(index: int, context: dict[str, Any]) -> str:
    conceptest = context["conceptest"]
    if is_algebra_structure_topic(context["system_topic"]):
        checks = ["目标式像哪个结构？", "有没有重复整体要保留？", "展开或开方会不会漏括号、漏正负？"]
    elif is_power_equals_one_topic(context["system_topic"]):
        checks = ["是否列出全部入口？", "每个入口是否合法？", "候选答案有没有回代？"]
    else:
        checks = ["对象是否圈清？", "关系是否说清？", "边界是否检查？"]
    buttons = []
    for choice in conceptest["choices"]:
        buttons.append(
            '<button class="choice" type="button" '
            f'data-correct="{str(choice["is_correct"]).lower()}" '
            f'data-feedback="{html.escape(choice["diagnosis"], quote=True)}">'
            f'<strong>{html.escape(choice["label"])}</strong> {render_math_text(choice["text"])}'
            "</button>"
        )
    body = (
        '<div class="two-grid">'
        '<article class="card" data-conceptest="true">'
        f'<h3>{render_math_text(conceptest["question"])}</h3>'
        '<div class="stack" data-choice-group>'
        + "".join(buttons)
        + '<p class="feedback">先选，再看诊断。不要急着算，先判断本质。</p>'
        "</div>"
        "</article>"
        '<article class="card">'
        '<h3>检查逻辑</h3>'
        "<ol>"
        + "".join(f"<li>{render_math_text(item)}</li>" for item in checks)
        + "</ol>"
        "</article>"
        "</div>"
    )
    return render_courseware_slide(
        index,
        "quiz",
        "ConcepTest：先判断本质",
        body,
        "Quiz",
        slide_id="stage-conceptest",
        hint=courseware_hint(context, "stage-conceptest"),
    )


def render_courseware_adaptive(index: int, context: dict[str, Any]) -> str:
    branches = context["phase1_contract"]["adaptive_branches"]
    specs = [
        ("review_prereq", "补前置", branches["review_prereq"]),
        ("scaffold", "加支架", branches["scaffold"]),
        ("normal", "正常推进", branches["normal"]),
        ("challenge", "挑战拓展", branches["challenge"]),
    ]
    cards = "".join(
        '<article class="mini-card" data-branch="' + html.escape(key, quote=True) + '">'
        f'<p class="small-label">{html.escape(key)}</p>'
        f'<h3>{render_math_text(title)}</h3>'
        f'<p>{render_math_text(text)}</p>'
        "</article>"
        for key, title, text in specs
    )
    body = (
        '<div class="stack" data-adaptive-branches="true">'
        '<article class="card"><h3>按表现选路，不是一条路走到底</h3>'
        '<p class="core-line">如果卡住，先判断卡在哪一层，再换路线。</p></article>'
        '<div class="grid-4">'
        + cards
        + "</div></div>"
    )
    return render_courseware_slide(
        index,
        "interactive",
        "自适应路径：卡住时怎么走",
        body,
        "Adaptive",
        slide_id="stage-adaptive",
        hint=courseware_hint(context, "stage-adaptive"),
    )


def render_courseware_transfer(
    index: int,
    context: dict[str, Any],
    *,
    blueprint: bool = False,
) -> str:
    cards = []
    submission_items = []
    grading_by_task = {
        str(item.get("task_id")): item
        for item in context.get("knowledge_practice_selection", {}).get("grading_key", [])
        if isinstance(item, dict) and item.get("task_id")
    }
    for task in context["levelled_practice"]:
        task_id = str(task.get("task_id", task["level"]))
        safe_task_id = html.escape(task_id, quote=True)
        answer_id = f"knowledge-practice-answer-{safe_task_id}"
        submit_id = f"knowledge-practice-submit-{safe_task_id}"
        reveal_id = f"knowledge-practice-reveal-{safe_task_id}"
        status_id = f"knowledge-practice-status-{safe_task_id}"
        solution_id = f"knowledge-practice-solution-{safe_task_id}"
        submission_enabled = bool(
            task.get("task_id")
            and task.get("source_exercise_ref")
            and task.get("linked_wrong_question_ids")
        )
        answer_field = ""
        if submission_enabled:
            submission_items.append(
                {
                    "task_id": str(task["task_id"]),
                    "subject": context["subject"],
                    "linked_wrong_question_ids": [
                        str(item) for item in task["linked_wrong_question_ids"]
                    ],
                    "question_snapshot": str(task["question"]),
                    "source_exercise_ref": str(task["source_exercise_ref"]),
                    "answer_element_id": answer_id,
                    "submit_element_id": submit_id,
                    "reveal_element_id": reveal_id,
                    "status_element_id": status_id,
                    "solution_element_id": solution_id,
                }
            )
            grading = grading_by_task.get(task_id, {})
            expected_answer = str(grading.get("expected_answer", "")).strip()
            answer_field = (
                f'<label class="knowledge-practice-label" for="{answer_id}">答：</label>'
                f'<textarea id="{answer_id}" class="knowledge-practice-answer" '
                f'data-knowledge-practice-answer="{safe_task_id}"></textarea>'
                '<div class="knowledge-practice-item-actions">'
                f'<button id="{submit_id}" type="button" data-submit-answer="{safe_task_id}" disabled>'
                '提交答案</button>'
                f'<button id="{reveal_id}" type="button" data-reveal-answer="{safe_task_id}" disabled>'
                '显示答案</button>'
                f'<span id="{status_id}" data-item-submit-status>填写答案后才能提交。</span>'
                "</div>"
                f'<div id="{solution_id}" class="knowledge-practice-solution" '
                f'data-solution-panel="{safe_task_id}" hidden>'
                '<strong>正确答案</strong>'
                f'<p>{render_math_text(expected_answer)}</p>'
                "</div>"
            )
        cards.append(
            '<article class="mini-card">'
            f'<p class="small-label">Level {task["level"]} · {render_math_text(task["title"])}</p>'
            f'<h3>{render_math_text(task["question"])}</h3>'
            + answer_field
            + "</article>"
        )
    submission_panel = ""
    if submission_items:
        context_ref = (
            f'knowledge-modules/{context["subject"]}/{context["normalized_topic"]}/context.json'
        )
        html_ref = (
            f'knowledge-modules/{context["subject"]}/{context["normalized_topic"]}/courseware.html'
        )
        config = {
            "schema_version": "answer_submission_bundle.v1",
            "submission_source": "knowledge_module_html",
            "source_artifact": {
                "artifact_kind": "knowledge_module",
                "module_id": context["module_id"],
                "context_ref": context_ref,
                "html_ref": html_ref,
            },
            "items": submission_items,
        }
        config_json = json.dumps(config, ensure_ascii=False).replace("</", "<\\/")
        submission_panel = (
            '<div class="knowledge-practice-submit" data-knowledge-practice-panel>'
            '<button type="button" data-knowledge-practice-download>下载提交 JSON</button>'
            '<span data-knowledge-practice-status>草稿自动保存在当前浏览器。</span>'
            f'<script type="application/json" data-knowledge-practice-config>{config_json}</script>'
            """<script>
(function () {
  var panel = document.currentScript.closest("[data-knowledge-practice-panel]");
  var root = panel.closest(".knowledge-practice-panel");
  var config = JSON.parse(panel.querySelector("[data-knowledge-practice-config]").textContent);
  var draftKey = "peter-zhou:knowledge-practice:" + config.source_artifact.module_id;
  var submitted = {};
  var revealed = {};
  function nowIso() { return new Date().toISOString(); }
  function submissionId() {
    return "submission-" + new Date().toISOString().replace(/[-:.TZ]/g, "").slice(0, 14);
  }
  function fieldValue(id) {
    var field = document.getElementById(id);
    return field ? field.value : "";
  }
  function saveDraft() {
    try {
      var answers = {};
      config.items.forEach(function (item) { answers[item.task_id] = fieldValue(item.answer_element_id); });
      localStorage.setItem(draftKey, JSON.stringify({ saved_at: nowIso(), answers: answers, submitted: submitted, revealed: revealed }));
    } catch (error) {}
  }
  function updateItem(item) {
    var field = document.getElementById(item.answer_element_id);
    var button = document.getElementById(item.submit_element_id);
    var reveal = document.getElementById(item.reveal_element_id);
    var status = document.getElementById(item.status_element_id);
    var solution = document.getElementById(item.solution_element_id);
    var isSubmitted = submitted[item.task_id] === true;
    var isRevealed = revealed[item.task_id] === true;
    var hasAnswer = field && field.value.trim().length > 0;
    if (field) field.readOnly = isSubmitted;
    if (button) {
      button.disabled = isSubmitted || !hasAnswer;
      button.textContent = isSubmitted ? "已提交" : "提交答案";
    }
    if (reveal) {
      reveal.disabled = !isSubmitted;
      reveal.textContent = isRevealed ? "隐藏答案" : "显示答案";
    }
    if (status) status.textContent = isSubmitted ? "答案已锁定。" : (hasAnswer ? "可以提交。" : "填写答案后才能提交。");
    if (solution) solution.hidden = !isRevealed;
  }
  function restoreDraft() {
    try {
      var raw = localStorage.getItem(draftKey);
      var draft = raw ? JSON.parse(raw) : {};
      submitted = draft.submitted || {};
      revealed = draft.revealed || {};
      config.items.forEach(function (item) {
        var field = document.getElementById(item.answer_element_id);
        if (field && draft.answers && draft.answers[item.task_id]) field.value = draft.answers[item.task_id];
        updateItem(item);
      });
    } catch (error) {}
  }
  function submitItem(item) {
    var field = document.getElementById(item.answer_element_id);
    if (!field || !field.value.trim()) {
      updateItem(item);
      return;
    }
    submitted[item.task_id] = true;
    field.readOnly = true;
    saveDraft();
    updateItem(item);
  }
  function toggleSolution(item) {
    if (submitted[item.task_id] !== true) return;
    revealed[item.task_id] = revealed[item.task_id] !== true;
    saveDraft();
    updateItem(item);
  }
  function bundle() {
    var now = nowIso();
    return {
      schema_version: config.schema_version,
      submission_id: submissionId(),
      submission_source: config.submission_source,
      client_status: "submitted",
      created_at: now,
      submitted_at: now,
      source_artifact: config.source_artifact,
      items: config.items.map(function (item, index) {
        return {
          submission_item_id: "item-" + String(index + 1).padStart(4, "0"),
          target_kind: "inline_knowledge_practice",
          subject: item.subject,
          linked_wrong_question_ids: item.linked_wrong_question_ids,
          question_snapshot: item.question_snapshot,
          grading_ref: {
            artifact_kind: "knowledge_module",
            module_id: config.source_artifact.module_id,
            context_ref: config.source_artifact.context_ref,
            inline_practice_key: item.task_id,
            source_exercise_ref: item.source_exercise_ref
          },
          answer_format: "text",
          student_answer: fieldValue(item.answer_element_id),
          answered_at: now
        };
      })
    };
  }
  function downloadSubmission() {
    saveDraft();
    var payload = bundle();
    var blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = payload.submission_id + ".json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    panel.querySelector("[data-knowledge-practice-status]").textContent = "提交 JSON 已下载，请交给 Peter Zhou 批改。";
  }
  root.querySelectorAll("[data-knowledge-practice-answer]").forEach(function (field) {
    field.addEventListener("input", function () {
      saveDraft();
      var item = config.items.find(function (candidate) { return candidate.answer_element_id === field.id; });
      if (item) updateItem(item);
    });
  });
  config.items.forEach(function (item) {
    var button = document.getElementById(item.submit_element_id);
    if (button) button.addEventListener("click", function () { submitItem(item); });
    var reveal = document.getElementById(item.reveal_element_id);
    if (reveal) reveal.addEventListener("click", function () { toggleSolution(item); });
  });
  panel.querySelector("[data-knowledge-practice-download]").addEventListener("click", downloadSubmission);
  restoreDraft();
}());
</script>"""
            "</div>"
        )
    body = (
        '<div class="knowledge-practice-panel">'
        '<div class="grid-3">'
        + "".join(cards)
        + "</div>"
        + submission_panel
        + "</div>"
    )
    return render_courseware_slide(
        index,
        "interactive",
        "三题过关",
        body,
        "Practice",
        slide_id="stage-practice",
        hint="" if blueprint else courseware_hint(context, "stage-transfer"),
        extra_attrs=(
            'data-course-role="practice" data-blueprint-card="true"'
            if blueprint
            else 'data-course-role="practice" data-conceptest="integrated" '
            'data-adaptive-branches="integrated" data-posttest="integrated"'
        ),
    )


def render_courseware_review_game(index: int, context: dict[str, Any]) -> str:
    game = context["review_game_spec"]
    wave_html = []
    for wave in game["waves"]:
        targets = []
        for target in wave["correct_targets"]:
            targets.append(
                '<button class="target-block correct-target" type="button" data-game-target="correct" '
                f'data-feedback="{html.escape(target["feedback"], quote=True)}">'
                f'<span>{render_math_text(target["label"])}</span><strong>{render_math_text(target["text"])}</strong>'
                "</button>"
            )
        for target in wave["decoy_targets"]:
            targets.append(
                '<button class="target-block decoy-target" type="button" data-game-target="decoy" '
                f'data-feedback="{html.escape(target["feedback"], quote=True)}">'
                f'<span>{render_math_text(target["label"])}</span><strong>{render_math_text(target["text"])}</strong>'
                "</button>"
            )
        wave_html.append(
            '<article class="xfps-wave">'
            f'<p class="small-label">{html.escape(wave["source_card_id"])}</p>'
            f'<h3>{render_math_text(wave["title"])}</h3>'
            f'<p>{render_math_text(wave["mission"])}</p>'
            '<div class="target-grid">'
            + "".join(targets)
            + "</div>"
            "</article>"
        )
    body = (
        '<div class="xfps-range" data-review-game="true">'
        '<article class="card">'
        f'<h3>{render_math_text(game["title"])}</h3>'
        f'<p class="core-line">{render_math_text(game["goal"])}</p>'
        f'<p class="muted">{render_math_text(game["control_hint"])}</p>'
        "</article>"
        '<div class="grid-3">'
        + "".join(wave_html)
        + "</div>"
        '<p class="feedback" data-game-feedback>点击靶标开始复习：正确靶标会点亮，干扰靶标会给出误区反馈。</p>'
        "</div>"
    )
    return render_courseware_slide(index, "interactive", "像素靶场：把关键点射下来", body, "XFPS", slide_id="stage-review-game")


def render_courseware_xiaohei(index: int, context: dict[str, Any], data_dir: Path, page_path: Path) -> str:
    cards = []
    if is_algebra_structure_topic(context["system_topic"]):
        action_items = ["小黑先被“硬展开”挡住。", "再圈出整体和目标式。", "最后查括号、正负和回代。"]
    elif is_power_equals_one_topic(context["system_topic"]):
        action_items = ["小黑先只开指数为 0 的门。", "再补上底数为 1 和 -1 的门。", "最后逐个回代验票。"]
    elif is_case_analysis_topic(context["system_topic"]):
        action_items = ["小黑先只开最熟的一扇门。", "再把所有入口排成三扇门。", "最后查门票、回代、装进答案箱。"]
    else:
        action_items = ["小黑先圈对象。", "再看对象之间的关系。", "最后检查边界是否变了。"]
    action_list = "<ol>" + "".join(f"<li>{render_math_text(item)}</li>" for item in action_items) + "</ol>"
    for item in context["teaching_illustrations"][:1]:
        image = (
            '<div class="xiaohei-generation-brief">'
            '<h3>小黑怎么记住这件事</h3>'
            f'<p>{render_math_text(item["core_idea"])}</p>'
            f"{action_list}"
            "</div>"
        )
        if item.get("image_ref"):
            image_path = data_dir / item["image_ref"]
            relative_ref = os.path.relpath(image_path, start=page_path.parent)
            image = (
                f'<img class="xiaohei-image" src="{html.escape(relative_ref, quote=True)}" '
                f'alt="{html.escape(student_facing_text(item.get("alt_text", "小黑学习漫画")), quote=True)}">'
            )
        cards.append(
            '<article class="xiaohei-wide" data-xiaohei-required="true">'
            f'<p class="small-label">{html.escape(item["purpose"])}</p>'
            f"{image}"
            "</article>"
        )
    body = '<div class="stack">' + "".join(cards) + "</div>"
    return render_courseware_slide(index, "concept", "小黑漫画：把抽象结构画出来", body, "Comic", slide_id="stage-comic")


def render_courseware_evidence(index: int, context: dict[str, Any]) -> str:
    cards = []
    for anchor in context["problem_anchors"]:
        cards.append(
            '<article class="mini-card evidence-card">'
            f'<p class="small-label">{html.escape(anchor["wrong_question_id"])}</p>'
            f'<h3>{render_math_text(compact_text(anchor["question"], 90))}</h3>'
            f'<p><strong>你当时的答案：</strong>{render_math_text(anchor["student_answer"])}</p>'
            f'<p><strong>错因线索：</strong>{render_math_text(compact_text(student_facing_text(anchor["mistake_analysis"]), 90))}</p>'
            "</article>"
        )
    body = (
        '<div class="stack">'
        '<article class="card"><p class="core-line">错题只做证据，不做课堂主线。先学系统，再回头看为什么会错。</p></article>'
        '<div class="grid-2">'
        + "".join(cards)
        + "</div></div>"
    )
    return render_courseware_slide(index, "evidence", "错题证据：回到真实错误", body, "Evidence", slide_id="stage-evidence")


def render_courseware_summary(index: int, context: dict[str, Any]) -> str:
    if is_algebra_structure_topic(context["system_topic"]):
        checklist = [
            "目标式像哪个公式结构？",
            "有没有一坨式子应该整体保留？",
            "展开会变短还是变长？",
            "平方开方有没有漏正负？",
        ]
    elif is_power_equals_one_topic(context["system_topic"]):
        checklist = [
            "底数、指数、目标值分别是谁？",
            "目标值由哪些机制成立？",
            "每条分支有什么限制？",
            "候选答案是否回代过原式？",
        ]
    else:
        checklist = [
            "研究对象是谁？",
            "对象之间是什么关系？",
            "适用边界在哪里？",
            "换材料后结构是否仍相同？",
        ]
    body = (
        '<div class="two-grid">'
        '<article class="card">'
        '<h3>考场里的 10 秒检查</h3>'
        "<ol>"
        + "".join(f"<li>{render_math_text(item)}</li>" for item in checklist)
        + "</ol>"
        f'<p class="core-line">{render_math_text(compact_text(context["phase1_contract"]["target_mastery"], 90))}</p>'
        "</article>"
        "</div>"
    )
    return render_courseware_slide(
        index,
        "concept",
        "考场检查卡",
        body,
        "Summary",
        slide_id="stage-summary",
        hint=courseware_hint(context, "stage-summary"),
        extra_attrs='data-course-role="summary"',
    )


def render_courseware_slides(context: dict[str, Any], data_dir: Path, page_path: Path) -> list[str]:
    blueprint = context.get("lesson_blueprint")
    if not isinstance(blueprint, dict):
        raise ValidationError("courseware slides require graph_lesson_blueprint.v1")
    cards = blueprint["cards"]
    slides = [render_blueprint_entry(0, context, cards[0])]
    slides.extend(
        render_blueprint_mechanism(index, card)
        for index, card in enumerate(cards[1:4], start=1)
    )
    slides.append(render_courseware_transfer(4, context, blueprint=True))
    slides.append(render_blueprint_summary(5, cards[5]))
    return slides


def copy_courseware_assets(output_dir: Path) -> None:
    asset_dir = output_dir / "assets"
    asset_dir.mkdir(parents=True, exist_ok=True)
    for asset_name in COURSEWARE_ASSETS:
        source = COURSEWARE_ASSET_DIR / asset_name
        if not source.exists():
            raise ValidationError(f"missing courseware asset: {source}")
        shutil.copyfile(source, asset_dir / asset_name)


def write_courseware_section_hints(output_dir: Path, context: dict[str, Any]) -> Path:
    path = output_dir / "section-hints.json"
    atomic_write_json(path, context["section_hints"])
    return path


def render_courseware_page(data_dir: Path, context_path: Path) -> dict[str, Any]:
    context = load_context(context_path)
    if not isinstance(context.get("lesson_blueprint"), dict):
        raise ValidationError(
            "default courseware requires a graph lesson blueprint; build with "
            "--knowledge-selection, --knowledge-practice, and --teaching-draft"
        )
    html_ref = f"knowledge-modules/{context['subject']}/{context['normalized_topic']}/courseware.html"
    html_path = data_dir / html_ref
    title = f"系统学习课件：{context['system_topic']}"
    slides = render_courseware_slides(context, data_dir, html_path)
    template = COURSEWARE_TEMPLATE_PATH.read_text(encoding="utf-8")
    lesson_blueprint_attr = (
        'data-lesson-blueprint="'
        + html.escape(str(context["lesson_blueprint"]["schema_version"]), quote=True)
        + '"'
    )
    markup = (
        template.replace("{{title}}", html.escape(title))
        .replace("{{slide_count}}", str(len(slides)))
        .replace("{{slides}}", "\n".join(slides))
        .replace("{{lesson_blueprint_attr}}", lesson_blueprint_attr)
    )
    if "{{" in markup or "}}" in markup:
        raise ValidationError("knowledge module courseware contains unresolved placeholders")
    html_path.parent.mkdir(parents=True, exist_ok=True)
    copy_courseware_assets(html_path.parent)
    section_hints_path = write_courseware_section_hints(html_path.parent, context)
    atomic_write_text(html_path, markup)
    metadata = {
        "module_id": context["module_id"],
        "subject": context["subject"],
        "system_topic": context["system_topic"],
        "context_ref": str(context_path.relative_to(data_dir)) if context_path.is_relative_to(data_dir) else str(context_path),
        "html_ref": html_ref,
        "linked_wrong_question_ids": context["linked_wrong_question_ids"],
        "generated_at": context["generated_at"],
        "page_count": len(slides),
        "section_hints_ref": str(section_hints_path.relative_to(data_dir)) if section_hints_path.is_relative_to(data_dir) else str(section_hints_path),
        "status": "rendered",
        "html_style": "peter-zhou-minecraft-courseware",
    }
    blueprint = context["lesson_blueprint"]
    metadata["lesson_blueprint_schema"] = blueprint["schema_version"]
    graph_selection = context["knowledge_graph_selection"]
    metadata["knowledge_source"] = {
        "topic_id": blueprint["topic_id"],
        "topic_key": graph_selection.get("topic_key", ""),
        "graph_version": blueprint["graph_version"],
        "active_learning_unit_id": blueprint["active_learning_unit"]["unit_id"],
        "teaching_translation": blueprint["generated_by"],
        "asset_origin": graph_selection.get("asset_origin", ""),
        "verification_status": graph_selection.get("verification_status", ""),
        "source_refs": graph_selection.get("source_refs", []),
    }
    metadata["visible_evidence_wrong_question_ids"] = context["anchor_wrong_question_ids"]
    metadata_path = html_path.parent / "courseware-metadata.json"
    atomic_write_json(metadata_path, metadata)
    return {
        "html_ref": html_ref,
        "html_path": str(html_path),
        "metadata_path": str(metadata_path),
        "page_count": len(slides),
    }


def local_asset_refs(markup: str) -> list[str]:
    refs = []
    pattern = re.compile(r'(?:src|href)\s*=\s*["\']([^"\']+)["\']')
    for match in pattern.finditer(markup):
        ref = match.group(1).strip()
        if (
            not ref
            or ref.startswith("#")
            or ref.startswith("http:")
            or ref.startswith("https:")
            or ref.startswith("data:")
            or ref.startswith("mailto:")
            or ref.startswith("tel:")
        ):
            continue
        refs.append(ref.split("#", 1)[0].split("?", 1)[0])
    return refs


def peter_zhou_section_satisfaction(markup: str) -> dict[str, bool]:
    return {
        "pretest": 'data-pretest="integrated"' in markup,
        "core_module": markup.count('data-course-role="mechanism"') == 3,
        "scaffold": 'data-scaffold="integrated"' in markup,
        "conceptest": 'data-conceptest="integrated"' in markup,
        "main_interaction": (
            'data-main-interaction="integrated"' in markup
            and 'data-video-like-animation="true"' in markup
        ),
        "inquiry_record": False,
        "adaptive_branches": 'data-adaptive-branches="integrated"' in markup,
        "synthesis": 'id="stage-practice"' in markup and all(
            label in markup for label in ["Level 1 · 基础巩固", "Level 2 · 能力应用", "Level 3 · 迁移挑战"]
        ),
        "posttest": 'data-posttest="integrated"' in markup,
        "summary": 'id="stage-summary"' in markup,
    }


def validate_teachany_source_contracts(markup: str) -> dict[str, Any]:
    contracts = extract_teachany_source_contracts()
    satisfaction = peter_zhou_section_satisfaction(markup)
    required_sections = [
        section
        for section in contracts["content_sections"]
        if section["required_for_review"]
    ]
    required_keys = [section["section_key"] for section in required_sections]
    satisfied_keys = [key for key in required_keys if satisfaction.get(key)]
    missing_keys = [key for key in required_keys if key not in satisfied_keys]
    if missing_keys:
        raise ValidationError(
            "courseware does not satisfy TeachAny source section contracts: " + ", ".join(missing_keys)
        )
    return {
        "ok": True,
        "template_ref": "templates/content-section-templates-v2.html",
        "phase1_ref": contracts["phase1"]["template_ref"],
        "required_section_keys": required_keys,
        "satisfied_section_keys": satisfied_keys,
        "optional_section_keys": [
            section["section_key"]
            for section in contracts["content_sections"]
            if not section["required_for_review"]
        ],
        "skeleton_template_version": contracts["skeleton"]["template_version"],
    }


def load_courseware_validation_context(data_dir: Path, html_path: Path) -> dict[str, Any]:
    metadata_path = html_path.parent / "courseware-metadata.json"
    if not metadata_path.exists():
        raise ValidationError(f"courseware metadata not found: {metadata_path}")
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid courseware metadata JSON: {exc}") from exc
    context_ref = metadata.get("context_ref")
    if not isinstance(context_ref, str) or not context_ref.strip():
        raise ValidationError("courseware metadata must contain context_ref")
    context_path = Path(context_ref)
    if not context_path.is_absolute():
        context_path = data_dir / context_path
    data_root = data_dir.resolve()
    context_path = context_path.resolve()
    if not context_path.is_relative_to(data_root):
        raise ValidationError("courseware context_ref must stay inside data_dir")
    return load_context(context_path)


def validate_blueprint_courseware(data_dir: Path, html_path: Path, markup: str) -> dict[str, Any]:
    context = load_courseware_validation_context(data_dir, html_path)
    expected_evidence = render_blueprint_evidence(context)
    expected_source_attrs = [
        'data-source-node-ids="'
        + html.escape(",".join(str(item) for item in card["source_node_ids"]), quote=True)
        + '"'
        for card in context["lesson_blueprint"]["cards"]
        if card.get("role") == "mechanism"
    ]
    expected_visual_kinds = [
        str(card["animation_spec"]["visual_kind"])
        for card in context["lesson_blueprint"]["cards"]
        if card.get("role") == "mechanism"
    ]
    dynamic_card_count = markup.count('data-dynamic-card="true"')
    mechanism_count = markup.count('data-course-role="mechanism"')
    animation_count = markup.count('data-blueprint-animation="true"')
    checks: dict[str, bool] = {
        "no_unresolved_placeholders": "{{" not in markup and "}}" not in markup,
        "student_facing_copy": not any(
            phrase in markup
            for phrase in [
                "生产流程",
                "agent 联网",
                "脚本负责",
                "校验与渲染",
                "生成任务",
                "素材待生成",
                "老师",
                "家长",
                "教学合同",
            ]
        ),
        "reference_architecture_absent": (
            "TeachAny" not in markup
            and "Gallery" not in markup
            and 'data-tsh="' not in markup
            and 'data-conceptest="integrated"' not in markup
            and 'data-adaptive-branches="integrated"' not in markup
        ),
        "graph_lesson_blueprint": (
            'data-lesson-blueprint="graph_lesson_blueprint.v1"' in markup
            and dynamic_card_count == 6
            and mechanism_count == 3
            and 'data-course-role="entry"' in markup
            and 'data-course-role="practice"' in markup
            and 'data-course-role="summary"' in markup
        ),
        "graph_traceability": (
            markup.count("data-source-node-ids=") == mechanism_count
            and all(source_attr in markup for source_attr in expected_source_attrs)
        ),
        "visible_mistake_evidence": (
            bool(expected_evidence)
            and expected_evidence in markup
            and markup.count('data-wrong-question-evidence="true"')
            == len(context["anchor_wrong_question_ids"])
            and all(
                f'data-wrong-question-id="{html.escape(str(wrong_id), quote=True)}"' in markup
                for wrong_id in context["anchor_wrong_question_ids"]
            )
        ),
        "manual_teaching_animations": (
            animation_count == mechanism_count
            and markup.count('data-animation-autoplay="false"') == animation_count
            and markup.count("data-animation-prev") >= animation_count
            and markup.count("data-animation-next") >= animation_count
            and markup.count("data-animation-replay") >= animation_count
            and "activateCardAnimations" not in markup
            and "4500" in markup
        ),
        "cumulative_animation_state": (
            markup.count("animation-history") >= animation_count
            and markup.count("history-step") >= animation_count * 3
            and "blueprint-animation-layout" in markup
        ),
        "animation_serves_explanation": (
            markup.count("animation-goal") >= animation_count
            and markup.count("blueprint-check") >= mechanism_count
            and all(
                f'data-animation-kind="{html.escape(kind, quote=True)}"' in markup
                for kind in expected_visual_kinds
            )
        ),
        "submit_gated_practice_answers": (
            'submission_source": "knowledge_module_html"' in markup
            and markup.count('class="knowledge-practice-answer"') == 3
            and markup.count('data-submit-answer="inline-') == 3
            and markup.count('data-reveal-answer="inline-') == 3
            and markup.count('data-solution-panel="inline-') == 3
            and "提交答案" in markup
            and "显示答案" in markup
            and "field.readOnly = true" in markup
            and "reveal.disabled = !isSubmitted" in markup
            and "solution.hidden = !isRevealed" in markup
            and '"expected_answer"' not in markup
        ),
        "layout_quality": (
            'class="slide-page"' not in markup
            and "play-mode-fab" not in markup
            and "max-height: calc(100dvh - 150px)" not in markup
        ),
        "local_assets": True,
    }
    missing_assets = []
    for ref in local_asset_refs(markup):
        target = (html_path.parent / ref).resolve()
        if not target.exists():
            missing_assets.append(ref)
    checks["local_assets"] = not missing_assets
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        raise ValidationError(
            "courseware quality checks failed: "
            + ", ".join(failed)
            + (f"; missing_assets={missing_assets}" if missing_assets else "")
        )
    return {
        "ok": True,
        "html_path": str(html_path),
        "data_dir": str(data_dir),
        "passed_checks": sorted(checks),
        "source_contracts": None,
    }


def validate_courseware_page(data_dir: Path, html_path: Path) -> dict[str, Any]:
    if not html_path.exists():
        raise ValidationError(f"courseware html not found: {html_path}")
    markup = html_path.read_text(encoding="utf-8")
    if 'data-lesson-blueprint="graph_lesson_blueprint.v1"' not in markup:
        raise ValidationError(
            "default courseware must be generated from graph_lesson_blueprint.v1"
        )
    return validate_blueprint_courseware(data_dir, html_path, markup)


def build_courseware(
    data_dir: Path,
    subject: str,
    system_topic: str,
    tags: list[str],
    wrong_question_ids: list[str],
    now: str,
    knowledge_selection_path: Path,
    knowledge_practice_path: Path,
    teaching_draft_path: Path,
) -> dict[str, Any]:
    context = build_context_from_scope(
        data_dir,
        subject,
        system_topic,
        tags,
        wrong_question_ids,
        now,
        knowledge_selection_path,
        knowledge_practice_path,
        teaching_draft_path,
    )
    context_path = write_context(data_dir, context)
    rendered = render_courseware_page(data_dir, context_path)
    validation = validate_courseware_page(data_dir, Path(rendered["html_path"]))
    metadata_path = Path(rendered["metadata_path"])
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["status"] = "rendered_and_validated"
    metadata["validated_at"] = context["generated_at"]
    metadata["passed_checks"] = validation["passed_checks"]
    atomic_write_json(metadata_path, metadata)
    return {
        "status": "rendered_and_validated",
        "module_id": context["module_id"],
        "context_ref": str(context_path.relative_to(data_dir)),
        "context_path": str(context_path),
        "html_ref": rendered["html_ref"],
        "html_path": rendered["html_path"],
        "linked_wrong_question_ids": context["linked_wrong_question_ids"],
        "visible_evidence_wrong_question_ids": context["anchor_wrong_question_ids"],
        "excluded_wrong_question_evidence": context["excluded_wrong_question_evidence"],
        "passed_checks": validation["passed_checks"],
    }


def find_illustration(context: dict[str, Any], purpose: str) -> dict[str, Any]:
    for item in context["teaching_illustrations"]:
        if item.get("purpose") == purpose:
            return item
    raise ValidationError(f"xiaohei illustration purpose not found: {purpose}")


def build_xiaohei_prompt(context_path: Path, purpose: str) -> str:
    context = load_context(context_path)
    illustration = find_illustration(context, purpose)
    kcp = context["knowledge_context_pack"]
    phase1 = context["phase1_contract"]
    variant_lines = "\n".join(
        f"- {item['title']}: cue={item['recognition_cue']}; risk={item['student_risk']}"
        for item in kcp["variant_taxonomy"][:4]
    )
    error_lines = "\n".join(
        f"- {item['text']}" for item in kcp["common_errors"][:3]
    )
    atom_lines = "\n".join(
        f"- {atom['title']}: {atom['first_principle']}" for atom in context["knowledge_atoms"][:3]
    )
    return f"""Generate one original 16:9 Xiaohei teaching comic for a Peter Zhou KnowledgeModule.

Purpose: {illustration["purpose"]}
System topic: {context["system_topic"]}
Subject: {context["subject"]}
Core idea: {illustration["core_idea"]}
Structure type: {illustration["structure_type"]}

Knowledge-system structure:
- Big question: {phase1["big_question"]}
- Student gap: {phase1["student_gap"]}
- Target mastery: {phase1["target_mastery"]}
- Main interaction: {phase1["main_interaction"]}

Knowledge atoms:
{atom_lines}

Variant taxonomy:
{variant_lines}

Common misconception signals:
{error_lines}

Base shot prompt:
{illustration["prompt"]}

Original Xiaohei style constraints:
- 原版小黑，不是小镜，不是戴眼镜小人，不是可爱吉祥物。
- 白色背景，极简黑色手绘线条，轻微手绘抖动，大量留白。
- 小黑是黑色实心、白点眼、细腿、空表情、略不规则的黑色小生物。
- 文字必须画在漫画里，不能留白框等后期加字；中文短标签 5-8 个以内，每个 2-8 个字。
- 用橙色箭头表示正确思路，用红色标出漏分支、边界条件、误区，用蓝色只做少量辅助标注。
- 画面应是几个小黑场景或一个清晰机制，表达“先找完整入口，再分类检查，再回代验证”。
- Do not explain any single source wrong question. Do not include source question numbers, original stems, student answers, or final answers.
- 不要画精确数学几何图，不要替代公式排版，不要做 PPT 流程图，不要加顶部大标题。
"""


def assert_ref_inside_data_dir(data_dir: Path, image_ref: str) -> Path:
    image_path = (data_dir / image_ref).resolve()
    data_root = data_dir.resolve()
    if not image_path.is_relative_to(data_root):
        raise ValidationError("image_ref must stay inside data_dir")
    if not image_path.exists():
        raise ValidationError(f"xiaohei image not found: {image_ref}")
    return image_path


def attach_xiaohei_image(data_dir: Path, context_path: Path, purpose: str, image_ref: str) -> dict[str, Any]:
    assert_ref_inside_data_dir(data_dir, image_ref)
    context = load_context(context_path)
    updated = dict(context)
    illustrations = [dict(item) for item in updated["teaching_illustrations"]]
    for item in illustrations:
        if item.get("purpose") == purpose:
            item["image_ref"] = image_ref
            item["needs_review"] = False
            updated["teaching_illustrations"] = illustrations
            validate_knowledge_module_context(updated)
            atomic_write_json(context_path, updated)
            return {
                "context_path": str(context_path),
                "purpose": purpose,
                "image_ref": image_ref,
            }
    raise ValidationError(f"xiaohei illustration purpose not found: {purpose}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Peter Zhou system knowledge learning artifacts.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build = subparsers.add_parser("build-context", help="build a system-level KnowledgeModuleContext")
    build.add_argument("--data-dir", required=True, type=Path)
    build.add_argument("--subject", required=True)
    build.add_argument("--system-topic", required=True)
    build.add_argument("--tag", action="append", default=[])
    build.add_argument("--wrong-question-id", action="append", default=[])
    build.add_argument("--now", default="")
    build.add_argument("--knowledge-selection", type=Path)
    build.add_argument("--knowledge-practice", type=Path)
    build.add_argument("--teaching-draft", type=Path)
    build.add_argument("--json", action="store_true")

    build_courseware_parser = subparsers.add_parser(
        "build-courseware",
        help="build, render, and validate graph-backed student courseware in one command",
    )
    build_courseware_parser.add_argument("--data-dir", required=True, type=Path)
    build_courseware_parser.add_argument("--subject", required=True)
    build_courseware_parser.add_argument("--system-topic", required=True)
    build_courseware_parser.add_argument("--tag", action="append", default=[])
    build_courseware_parser.add_argument("--wrong-question-id", action="append", default=[])
    build_courseware_parser.add_argument("--now", default="")
    build_courseware_parser.add_argument("--knowledge-selection", required=True, type=Path)
    build_courseware_parser.add_argument("--knowledge-practice", required=True, type=Path)
    build_courseware_parser.add_argument("--teaching-draft", required=True, type=Path)
    build_courseware_parser.add_argument("--json", action="store_true")

    render = subparsers.add_parser("render-page", help="render a KnowledgeModule HTML page from context")
    render.add_argument("--data-dir", required=True, type=Path)
    render.add_argument("--context", required=True, type=Path)
    render.add_argument("--json", action="store_true")

    render_courseware = subparsers.add_parser("render-courseware", help="render a Minecraft paged KnowledgeModule courseware page")
    render_courseware.add_argument("--data-dir", required=True, type=Path)
    render_courseware.add_argument("--context", required=True, type=Path)
    render_courseware.add_argument("--json", action="store_true")

    apply_research = subparsers.add_parser("apply-research-pack", help="apply a live agent-researched pack to a KnowledgeModuleContext")
    apply_research.add_argument("--data-dir", required=True, type=Path)
    apply_research.add_argument("--context", required=True, type=Path)
    apply_research.add_argument("--research-pack", required=True, type=Path)
    apply_research.add_argument("--json", action="store_true")

    validate_courseware = subparsers.add_parser("validate-courseware", help="validate rendered Peter Zhou courseware quality")
    validate_courseware.add_argument("--data-dir", required=True, type=Path)
    validate_courseware.add_argument("--html", required=True, type=Path)
    validate_courseware.add_argument("--json", action="store_true")

    audit_teachany = subparsers.add_parser("audit-teachany-source", help="audit vendored TeachAny source assets")
    audit_teachany.add_argument("--json", action="store_true")

    xiaohei_prompt = subparsers.add_parser("build-xiaohei-prompt", help="build a KnowledgeModule Xiaohei image-generation prompt")
    xiaohei_prompt.add_argument("--data-dir", required=True, type=Path)
    xiaohei_prompt.add_argument("--context", required=True, type=Path)
    xiaohei_prompt.add_argument("--purpose", required=True)
    xiaohei_prompt.add_argument("--output", required=True, type=Path)
    xiaohei_prompt.add_argument("--json", action="store_true")

    attach = subparsers.add_parser("attach-xiaohei-image", help="attach a generated Xiaohei image to a KnowledgeModuleContext")
    attach.add_argument("--data-dir", required=True, type=Path)
    attach.add_argument("--context", required=True, type=Path)
    attach.add_argument("--purpose", required=True)
    attach.add_argument("--image-ref", required=True)
    attach.add_argument("--json", action="store_true")

    args = parser.parse_args()
    try:
        if args.command == "build-context":
            context = build_context_from_scope(
                args.data_dir,
                args.subject,
                args.system_topic,
                args.tag,
                args.wrong_question_id,
                args.now,
                args.knowledge_selection,
                args.knowledge_practice,
                args.teaching_draft,
            )
            context_path = write_context(args.data_dir, context)
            payload = {
                "command": args.command,
                "module_id": context["module_id"],
                "context_ref": str(context_path.relative_to(args.data_dir)),
                "context_path": str(context_path),
                "linked_wrong_question_ids": context["linked_wrong_question_ids"],
            }
        elif args.command == "build-courseware":
            payload = {
                "command": args.command,
                **build_courseware(
                    args.data_dir,
                    args.subject,
                    args.system_topic,
                    args.tag,
                    args.wrong_question_id,
                    args.now,
                    args.knowledge_selection,
                    args.knowledge_practice,
                    args.teaching_draft,
                ),
            }
        elif args.command == "render-page":
            payload = {"command": args.command, **render_module_page(args.data_dir, args.context)}
        elif args.command == "render-courseware":
            payload = {"command": args.command, **render_courseware_page(args.data_dir, args.context)}
        elif args.command == "apply-research-pack":
            payload = {"command": args.command, **apply_research_pack(args.data_dir, args.context, args.research_pack)}
        elif args.command == "validate-courseware":
            payload = {"command": args.command, **validate_courseware_page(args.data_dir, args.html)}
        elif args.command == "audit-teachany-source":
            payload = {"command": args.command, **audit_teachany_source_assets()}
        elif args.command == "build-xiaohei-prompt":
            prompt_text = build_xiaohei_prompt(args.context, args.purpose)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(args.output, prompt_text)
            payload = {
                "command": args.command,
                "prompt_path": str(args.output),
                "purpose": args.purpose,
            }
        elif args.command == "attach-xiaohei-image":
            payload = {"command": args.command, **attach_xiaohei_image(args.data_dir, args.context, args.purpose, args.image_ref)}
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"knowledge-learning: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        if "context_path" in payload:
            print(payload["context_path"])
        else:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
