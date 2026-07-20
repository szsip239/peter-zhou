#!/usr/bin/env python3
"""Run a deterministic Peter Zhou workflow smoke test in a temp directory."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent

PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c020000000b4944415478da63fcff1f0003030200efbfa7db0000000049454e44ae426082"
)

EXPLANATION_SECTIONS = {
    "question_restatement": "题目要求用具体史实说明制度创新。",
    "student_mistake": "学生答案只写抽象概括，缺少具体制度。",
    "root_cause": "没有把材料关键词落到朝代和制度名称。",
    "visual_explanation": "烟测图片是占位图，真实流程应重新查看错题裁剪图。",
    "step_by_step_solution": "按朝代、制度、作用三步作答。",
    "wrong_vs_right_comparison": "错误答案停留在概括；正确答案列出具体措施。",
    "method_card": "历史材料题用“主体 + 措施 + 作用”的结构。",
    "common_traps": "不要照抄题干抽象词。",
    "follow_up_practice_plan": "先重做原题，再做一题同知识点迁移练习。",
}

TEACHING_SEQUENCE = [
    {
        "step_id": "step-1",
        "title": "先定位材料题任务",
        "goal": "把抽象提问转成可作答的结构。",
        "teacher_explanation": "历史材料题不能只写评价词，要落到主体、措施和作用。",
        "student_action": "先说出题目要求写哪一类具体措施。",
        "reveal": "本题要写出制度或措施名称，再说明作用。",
    },
    {
        "step_id": "step-2",
        "title": "再补具体史实",
        "goal": "用具体制度支撑结论。",
        "teacher_explanation": "把“不断完善”换成朝代、制度、作用三部分。",
        "student_action": "尝试写出一个朝代和一个制度。",
        "reveal": "例如：宋代完善文官制度，加强中央集权。",
    },
]

INTERACTIVE_CHECKS = [
    {
        "check_id": "check-1",
        "check_kind": "short_answer",
        "question": "历史材料题中，只写“不断完善”为什么不够？",
        "expected_answer": "因为它没有写出具体朝代、制度或措施，也没有说明作用。",
        "feedback": "如果答案没有具体史实，就仍然停留在空泛概括。",
    }
]

DYNAMIC_VISUAL_PLAN = {
    "visual_kind": "step_reveal",
    "summary": "用三块方块依次展示主体、措施、作用的答题结构。",
    "steps": ["显示主体", "加入制度或措施", "补上作用"],
    "status": "planned",
    "confirmation_required": True,
}

TEACHING_ILLUSTRATIONS = [
    {
        "purpose": "root_cause_portrait",
        "linked_section": "root_cause",
        "style": "xiaohei",
        "structure_type": "mistake-mirror",
        "core_idea": "小黑看到材料题只写抽象评价，漏掉朝代、制度和作用。",
        "prompt": "画黑色实心、白点眼、细腿、空表情的小黑拿着历史材料题，只圈出抽象词，旁边提示要落到具体制度。",
        "alt_text": "小黑把抽象概括改成具体制度作答。",
        "image_ref": None,
        "needs_review": False,
    },
    {
        "purpose": "trap_guardrail",
        "linked_section": "common_traps",
        "style": "xiaohei",
        "structure_type": "answer-structure",
        "core_idea": "历史材料题避免空话，要按主体、措施、作用组织答案。",
        "prompt": "画黑色实心、白点眼、细腿、空表情的小黑在答题卡旁摆出三个路标：主体、措施、作用。",
        "alt_text": "小黑用三步结构避免历史材料题空泛作答。",
        "image_ref": None,
        "needs_review": False,
    },
]

OPTIONAL_GENERATION_TASKS = [
    {
        "task_kind": "knowledge_page",
        "asset_kind": "html_page",
        "label": "生成知识点系统学习页",
        "reason": "这道题属于可复用的历史材料题答题结构，适合在用户确认后生成系统学习页。",
        "status": "suggested",
        "confirmation_required": True,
    }
]


def run_json(args: list[str]) -> dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        [sys.executable, *args],
        cwd=SCRIPT_DIR.parents[2],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    if result.returncode != 0:
        raise RuntimeError(f"{' '.join(args)} failed: {result.stderr.strip()}")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{' '.join(args)} returned non-JSON: {result.stdout}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"{' '.join(args)} returned non-object JSON")
    return payload


def require_rejection(args: list[str], expected_error: str) -> None:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        [sys.executable, *args],
        cwd=SCRIPT_DIR.parents[2],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    if result.returncode == 0 or expected_error not in result.stderr:
        raise RuntimeError(
            f"{' '.join(args)} did not reject as expected: {result.stderr.strip()}"
        )


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_recognition_result(manifest: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_file_name": manifest["source_file_name"],
        "paper_id": manifest["paper_id"],
        "paper_name": "Smoke History Paper",
        "paper_date": "2026-06-20",
        "subject": "history",
        "model": {"provider": "smoke-test", "model": "deterministic-fixture", "fallback_used": False},
        "wrong_questions": [
            {
                "question_number": "1",
                "page_number": 1,
                "is_wrong": True,
                "crop_regions": [
                    {
                        "page_number": 1,
                        "image_ref": "page",
                        "bbox": {"x": 0, "y": 0, "width": 1000, "height": 1000},
                        "description": "single smoke-test image",
                    }
                ],
                "original_question": "概括某制度创新的具体措施。",
                "student_answer": "不断完善与发展。",
                "correct_answer": "应写出具体制度名称及其作用。",
                "simple_mistake_analysis": "答案过于笼统。",
                "solution_outline": "用具体制度和作用补全答案。",
                "knowledge_tags": [{"tag": "中国古代政治制度", "subject": "history", "confidence": 0.8}],
                "confidence": 0.9,
            }
        ],
    }


def build_explanation_candidate() -> dict[str, Any]:
    return {
        "summary": "学生缺少具体史实支撑。",
        "systematic_explanation": "把抽象概括拆成具体制度、朝代主体和作用。",
        "sections": EXPLANATION_SECTIONS,
        "teaching_sequence": TEACHING_SEQUENCE,
        "interactive_checks": INTERACTIVE_CHECKS,
        "dynamic_visual_plan": DYNAMIC_VISUAL_PLAN,
        "teaching_illustrations": TEACHING_ILLUSTRATIONS,
        "generated_assets": [],
        "optional_generation_tasks": OPTIONAL_GENERATION_TASKS,
        "video_recommendations": [],
        "html_ref": None,
        "model": {"provider": "smoke-test", "model": "deterministic-fixture", "fallback_used": False},
    }


def build_practice_candidate() -> dict[str, Any]:
    return {
        "practice_questions": [
            {
                "subject": "history",
                "linked_wrong_question_ids": ["history-0001"],
                "question": "用“朝代 + 制度 + 作用”的结构说明一项制度创新。",
                "expected_answer": "示例：宋代完善文官制度，加强中央集权。",
                "solution_notes": "必须写出具体制度或措施。",
                "difficulty_tier": "basic",
                "knowledge_tags": [{"tag": "中国古代政治制度", "subject": "history", "confidence": 0.8}],
            }
        ]
    }


def run_smoke() -> dict[str, Any]:
    knowledge_graph_sources = run_json(
        [
            str(SCRIPT_DIR / "knowledge_graph.py"),
            "audit-sources",
            "--json",
        ]
    )
    knowledge_graph_seed = run_json(
        [
            str(SCRIPT_DIR / "knowledge_graph.py"),
            "validate-seed",
            "--seed-dir",
            str(SCRIPT_DIR.parent / "references" / "knowledge-graph" / "math-junior-high"),
            "--json",
        ]
    )
    teachany_source = run_json(
        [
            str(SCRIPT_DIR / "knowledge_learning.py"),
            "audit-teachany-source",
            "--json",
        ]
    )

    with tempfile.TemporaryDirectory(prefix="peter-zhou-smoke-") as temp_dir:
        root = Path(temp_dir)
        source_dir = root / "source"
        data_dir = root / "data"
        source_dir.mkdir()
        source_path = source_dir / "IMG_20260620_smoke.png"
        source_path.write_bytes(PNG_1X1)

        prepare = run_json(
            [
                str(SCRIPT_DIR / "source_queue.py"),
                "prepare",
                "--source-dir",
                str(source_dir),
                "--data-dir",
                str(data_dir),
                "--now",
                "2026-06-22T08:00:00+08:00",
                "--json",
            ]
        )
        manifest_path = Path(prepare["manifests"][0]["manifest_path"])
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        workflow_started = run_json(
            [
                str(SCRIPT_DIR / "workflow.py"),
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition",
                "--source-manifest",
                str(manifest_path),
                "--now",
                "2026-06-22T08:00:30+08:00",
                "--json",
            ]
        )
        workflow_status = run_json(
            [
                str(SCRIPT_DIR / "workflow.py"),
                "status",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                workflow_started["workflow_id"],
                "--json",
            ]
        )
        if (
            workflow_status.get("schema_version") != "workflow_result.v1"
            or workflow_status.get("status") != "waiting_for_agent"
        ):
            raise RuntimeError("workflow smoke did not stop at the native Agent boundary")

        native_result_path = root / "native-result.json"
        write_json(native_result_path, build_recognition_result(manifest))
        selected = run_json(
            [
                str(SCRIPT_DIR / "recognize_manifest.py"),
                "select-result",
                "--data-dir",
                str(data_dir),
                "--source-manifest",
                str(manifest_path),
                "--native-result",
                str(native_result_path),
                "--json",
            ]
        )
        ingest = run_json(
            [
                str(SCRIPT_DIR / "intake_recognition.py"),
                "ingest",
                "--data-dir",
                str(data_dir),
                "--recognition-result",
                selected["canonical_result_path"],
                "--source-manifest",
                str(manifest_path),
                "--now",
                "2026-06-22T08:01:00+08:00",
                "--json",
            ]
        )

        updates_path = root / "review-updates.json"
        write_json(updates_path, {"updates": []})
        run_json(
            [
                str(SCRIPT_DIR / "intake_recognition.py"),
                "apply-review",
                "--data-dir",
                str(data_dir),
                "--paper-id",
                manifest["paper_id"],
                "--updates",
                str(updates_path),
                "--confirm",
                "--now",
                "2026-06-22T08:02:00+08:00",
                "--json",
            ]
        )

        explanation_candidate = root / "candidate-explanation.json"
        write_json(explanation_candidate, build_explanation_candidate())
        explanation = run_json(
            [
                str(SCRIPT_DIR / "explain_mistake.py"),
                "cache-artifact",
                "--data-dir",
                str(data_dir),
                "--wrong-question-id",
                "history-0001",
                "--candidate",
                str(explanation_candidate),
                "--now",
                "2026-06-22T08:03:00+08:00",
                "--json",
            ]
        )
        run_json(
            [
                str(SCRIPT_DIR / "explain_mistake.py"),
                "render-page",
                "--data-dir",
                str(data_dir),
                "--subject",
                "history",
                "--explanation-id",
                explanation["explanation_id"],
                "--json",
            ]
        )

        practice_candidate = root / "candidate-practice.json"
        write_json(practice_candidate, build_practice_candidate())
        print_review = root / "correction-printability-review.json"
        write_json(
            print_review,
            {
                "schema_version": "correction_printability_review.v1",
                "items": [
                    {
                        "wrong_question_id": "history-0001",
                        "status": "approved",
                        "issue_types": [],
                        "review_notes": "离线 smoke fixture 的题干与学生可见信息完整。",
                    }
                ],
            },
        )
        run_json(
            [
                str(SCRIPT_DIR / "visual_asset_repair.py"),
                "apply-print-review",
                "--data-dir",
                str(data_dir),
                "--reviews",
                str(print_review),
                "--reviewed-at",
                "2026-06-22T08:03:30+08:00",
                "--json",
            ]
        )
        correction = run_json(
            [
                str(SCRIPT_DIR / "correction_practice.py"),
                "generate",
                "--data-dir",
                str(data_dir),
                "--candidate",
                str(practice_candidate),
                "--now",
                "2026-06-22T08:04:00+08:00",
                "--max-wrong",
                "1",
                "--json",
            ]
        )
        correction_html = run_json(
            [
                str(SCRIPT_DIR / "correction_practice.py"),
                "render-html",
                "--data-dir",
                str(data_dir),
                "--correction-paper-id",
                correction["correction_paper_id"],
                "--json",
            ]
        )

        knowledge = run_json(
            [
                str(SCRIPT_DIR / "knowledge_overview.py"),
                "knowledge-page",
                "--data-dir",
                str(data_dir),
                "--subject",
                "history",
                "--tag",
                "中国古代政治制度",
                "--now",
                "2026-06-22T08:05:00+08:00",
                "--json",
            ]
        )
        knowledge_module = run_json(
            [
                str(SCRIPT_DIR / "knowledge_learning.py"),
                "build-context",
                "--data-dir",
                str(data_dir),
                "--subject",
                "history",
                "--system-topic",
                "历史材料题的主体措施作用结构",
                "--tag",
                "中国古代政治制度",
                "--now",
                "2026-06-22T08:05:30+08:00",
                "--json",
            ]
        )
        knowledge_module_page = run_json(
            [
                str(SCRIPT_DIR / "knowledge_learning.py"),
                "render-page",
                "--data-dir",
                str(data_dir),
                "--context",
                knowledge_module["context_path"],
                "--json",
            ]
        )
        require_rejection(
            [
                str(SCRIPT_DIR / "knowledge_learning.py"),
                "render-courseware",
                "--data-dir",
                str(data_dir),
                "--context",
                knowledge_module["context_path"],
                "--json",
            ],
            "graph lesson blueprint",
        )
        overview = run_json(
            [
                str(SCRIPT_DIR / "knowledge_overview.py"),
                "overview",
                "--data-dir",
                str(data_dir),
                "--top-n",
                "3",
                "--json",
            ]
        )
        chat_dashboard = run_json(
            [
                str(SCRIPT_DIR / "chat_dashboard.py"),
                "--data-dir",
                str(data_dir),
                "--top-n",
                "3",
                "--json",
            ]
        )

        return {
            "status": "ok",
            "paper_id": manifest["paper_id"],
            "wrong_question_id": ingest["review_report"]["items"][0]["wrong_question_id"],
            "explanation_id": explanation["explanation_id"],
            "correction_paper_id": correction["correction_paper_id"],
            "correction_html_ref": correction_html["html_ref"],
            "knowledge_page_ref": knowledge["page_ref"],
            "knowledge_module_ref": knowledge_module["context_ref"],
            "knowledge_module_html_ref": knowledge_module_page["html_ref"],
            "knowledge_module_courseware_status": "blocked_without_reviewed_graph_blueprint",
            "teachany_source_asset_count": teachany_source["asset_count"],
            "knowledge_graph_source_asset_count": knowledge_graph_sources["asset_count"],
            "knowledge_graph_seed_counts": knowledge_graph_seed["counts"],
            "chat_dashboard_schema": chat_dashboard["schema_version"],
            "chat_dashboard_action_count": len(chat_dashboard["actions"]),
            "workflow_schema": workflow_status["schema_version"],
            "workflow_wait_status": workflow_status["status"],
            "overview": overview,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Peter Zhou deterministic workflow smoke test.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    try:
        summary = run_smoke()
    except RuntimeError as exc:
        print(f"smoke-test: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print("Peter Zhou smoke test: ok")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
