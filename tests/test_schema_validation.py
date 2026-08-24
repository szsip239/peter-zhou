from __future__ import annotations

from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "skills" / "peter-zhou" / "scripts" / "validate_record.py"


class SchemaValidationTests(unittest.TestCase):
    def run_validator(
        self,
        kind: str,
        record: dict,
        extra_args: list[str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as fp:
            json.dump(record, fp)
            path = Path(fp.name)
        try:
            command = [sys.executable, str(VALIDATOR), "--kind", kind]
            if extra_args:
                command.extend(extra_args)
            command.append(str(path))
            return subprocess.run(
                command,
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
        finally:
            path.unlink(missing_ok=True)

    def test_source_document_validation_requires_identity_and_valid_status(self):
        valid = {
            "file_name": "IMG_2026620_152551.pdf",
            "paper_id": "2026620-152551",
            "status": "new",
            "paper_name": "",
            "paper_date": "2026-06-20",
            "subject": "math",
            "processed_at": None,
            "confirmed_at": None,
            "retry_count": 0,
        }

        accepted = self.run_validator("source-document", valid)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

        missing_file_name = dict(valid)
        missing_file_name.pop("file_name")
        rejected = self.run_validator("source-document", missing_file_name)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("file_name", rejected.stderr)

    def test_extended_k12_subjects_are_supported(self):
        for subject in ["history", "politics", "biology", "geography"]:
            with self.subTest(subject=subject):
                record = {
                    "file_name": f"IMG_2026620_{subject}.pdf",
                    "paper_id": f"2026620-{subject}",
                    "status": "new",
                    "paper_name": "",
                    "paper_date": "2026-06-20",
                    "subject": subject,
                    "processed_at": None,
                    "confirmed_at": None,
                    "retry_count": 0,
                }
                accepted = self.run_validator("source-document", record)
                self.assertEqual(accepted.returncode, 0, accepted.stderr)

    def test_source_document_validation_rejects_invalid_status_transition(self):
        record = {
            "file_name": "IMG_2026620_152551.pdf",
            "paper_id": "2026620-152551",
            "status": "confirmed",
            "paper_name": "六月数学练习",
            "paper_date": "2026-06-20",
            "subject": "math",
            "processed_at": "2026-06-21T10:00:00+08:00",
            "confirmed_at": "2026-06-21T10:20:00+08:00",
            "retry_count": 0,
        }

        accepted = self.run_validator("source-document", record, ["--previous-status", "processed"])
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

        regression = dict(record)
        regression["status"] = "processed"
        rejected = self.run_validator("source-document", regression, ["--previous-status", "confirmed"])
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("status transition", rejected.stderr)

    def test_raw_mistake_validation_requires_wrongness_and_counters(self):
        valid = {
            "wrong_question_id": "math-0001",
            "paper_id": "2026620-152551",
            "paper_name": "六月数学练习",
            "paper_date": "2026-06-20",
            "source_file_name": "IMG_2026620_152551.pdf",
            "subject": "math",
            "question_number": "1",
            "page_number": 1,
            "question_kind": "text",
            "is_wrong": True,
            "crop_image_ref": "data/mistake-crops/2026620-152551__math-0001.png",
            "context_text": "阅读原文或题目前置材料。",
            "original_question": "1 + 1 = ?",
            "formula_latex": [{"text": "1 + 1 = ?", "latex": "1+1=\\,?"}],
            "student_answer": "3",
            "correct_answer": "2",
            "simple_mistake_analysis": "计算错误",
            "solution_outline": "重新计算个位加法。",
            "knowledge_tags": [{"tag": "整数加法", "subject": "math", "confidence": 0.9}],
            "confidence": 0.86,
            "correction": {
                "original_attempt_count": 0,
                "original_correct_count": 0,
                "similar_practice_count": 0,
                "similar_correct_count": 0,
                "last_attempt_at": None,
            },
            "original_attempts": [],
        }

        accepted = self.run_validator("raw-mistake", valid)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

        missing_wrongness = dict(valid)
        missing_wrongness.pop("is_wrong")
        rejected = self.run_validator("raw-mistake", missing_wrongness)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("is_wrong", rejected.stderr)

    def test_raw_mistake_text_marks_must_point_to_an_exact_visible_occurrence(self):
        valid = {
            "wrong_question_id": "chinese-0001",
            "paper_id": "2026620-152551",
            "paper_name": "语文练习",
            "paper_date": "2026-06-20",
            "source_file_name": "IMG_2026620_152551.pdf",
            "subject": "chinese",
            "question_number": "1",
            "page_number": 1,
            "question_kind": "text",
            "is_wrong": True,
            "crop_image_ref": "mistake-crops/2026620-152551__chinese-0001.png",
            "context_text": "自冯瀛王印五经，自荷钱出水之日。",
            "original_question": "比较加点词的意义。",
            "text_marks": [
                {
                    "field": "context_text",
                    "text": "自",
                    "occurrence": 2,
                    "style": "dot",
                }
            ],
            "formula_latex": [],
            "student_answer": "A",
            "correct_answer": "A",
            "simple_mistake_analysis": "文言词义辨析错误。",
            "solution_outline": "结合语境比较词义。",
            "knowledge_tags": [{"tag": "文言词义", "subject": "chinese", "confidence": 0.9}],
            "confidence": 0.86,
            "correction": {
                "original_attempt_count": 0,
                "original_correct_count": 0,
                "similar_practice_count": 0,
                "similar_correct_count": 0,
                "last_attempt_at": None,
            },
            "original_attempts": [],
        }

        accepted = self.run_validator("raw-mistake", valid)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

        invalid = json.loads(json.dumps(valid))
        invalid["text_marks"][0]["occurrence"] = 3
        rejected = self.run_validator("raw-mistake", invalid)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("text_marks[0]", rejected.stderr)

    def test_practice_question_validation_rejects_cross_subject_links(self):
        valid = {
            "practice_question_id": "practice-math-0001",
            "subject": "math",
            "linked_wrong_question_ids": ["math-0001", "math-0002"],
            "question": "计算 2 + 3。",
            "expected_answer": "5",
            "solution_notes": "个位加法。",
            "difficulty_tier": "basic",
            "knowledge_tags": [{"tag": "整数加法", "subject": "math", "confidence": 0.8}],
            "answer_attempts": [],
        }

        accepted = self.run_validator("practice-question", valid)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

        cross_subject = dict(valid)
        cross_subject["linked_wrong_question_ids"] = ["math-0001", "physics-0001"]
        rejected = self.run_validator("practice-question", cross_subject)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("linked_wrong_question_ids", rejected.stderr)

    def test_recognition_result_validation_requires_paper_metadata(self):
        valid = {
            "source_file_name": "IMG_2026620_152551.pdf",
            "paper_id": "2026620-152551",
            "paper_name": "六月数学练习",
            "paper_date": "2026-06-20",
            "subject": "math",
            "model": {"provider": "native-agent", "model": "agent-vision", "fallback_used": False},
            "wrong_questions": [
                {
                    "question_number": "1",
                    "page_number": 1,
                    "question_kind": "text",
                    "is_wrong": True,
                    "crop_regions": [
                        {
                            "page_number": 1,
                            "image_ref": "page",
                            "bbox": {"x": 0, "y": 0, "width": 1000, "height": 1000},
                            "description": "top-left question area",
                        }
                    ],
                    "original_question": "1 + 1 = ?",
                    "context_text": "阅读原文或题目前置材料。",
                    "formula_latex": [{"text": "1 + 1 = ?", "latex": "1+1=\\,?"}],
                    "student_answer": "3",
                    "correct_answer": "2",
                    "simple_mistake_analysis": "计算错误",
                    "solution_outline": "重新计算个位加法。",
                    "knowledge_tags": [{"tag": "整数加法", "subject": "math", "confidence": 0.9}],
                    "confidence": 0.86,
                }
            ],
        }

        accepted = self.run_validator("recognition-result", valid)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

        missing_paper_id = dict(valid)
        missing_paper_id.pop("paper_id")
        rejected = self.run_validator("recognition-result", missing_paper_id)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("paper_id", rejected.stderr)

    def test_recognition_result_validates_student_facing_assets(self):
        valid = {
            "source_file_name": "IMG_2026620_152551.pdf",
            "paper_id": "2026620-152551",
            "paper_name": "六月数学练习",
            "paper_date": "2026-06-20",
            "subject": "math",
            "model": {"provider": "native-agent", "model": "agent-vision", "fallback_used": False},
            "wrong_questions": [
                {
                    "question_number": "1",
                    "page_number": 1,
                    "question_kind": "visual",
                    "is_wrong": True,
                    "crop_regions": [
                        {
                            "page_number": 1,
                            "image_ref": "page",
                            "bbox": {"x": 0, "y": 0, "width": 1000, "height": 1000},
                            "description": "question with a table",
                        }
                    ],
                    "original_question": "根据表格计算 Tree Mansion 的面积。",
                    "context_text": "Tree Mansion is 2.0 m long and 1.5 m wide.",
                    "formula_latex": [{"text": "3.0 m²", "latex": "3.0\\,m^2"}],
                    "student_facing_assets": [
                        {
                            "asset_type": "table",
                            "title": "Tree Mansion dimensions",
                            "content": "Length: 2.0 m; Width: 1.5 m.",
                            "latex": "\\begin{array}{c|c}L&2.0\\\\W&1.5\\end{array}",
                            "asset_regions": [
                                {
                                    "page_number": 1,
                                    "image_ref": "page",
                                    "bbox": {"x": 100, "y": 100, "width": 300, "height": 200},
                                    "description": "干净表格区域",
                                }
                            ],
                        }
                    ],
                    "student_answer": "2.0",
                    "correct_answer": "3.0 m²",
                    "simple_mistake_analysis": "把长度当成面积。",
                    "solution_outline": "面积等于长乘宽。",
                    "knowledge_tags": [{"tag": "图表信息提取与面积计算", "subject": "math", "confidence": 0.9}],
                    "confidence": 0.86,
                }
            ],
        }

        accepted = self.run_validator("recognition-result", valid)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

        invalid = json.loads(json.dumps(valid))
        invalid["wrong_questions"][0]["student_facing_assets"][0]["asset_type"] = "raw_crop"
        rejected = self.run_validator("recognition-result", invalid)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("student_facing_assets", rejected.stderr)

        persisted_raw = {
            "wrong_question_id": "math-0001",
            "paper_id": "2026620-152551",
            "paper_name": "六月数学练习",
            "paper_date": "2026-06-20",
            "source_file_name": "IMG_2026620_152551.pdf",
            "subject": "math",
            "question_number": "1",
            "page_number": 1,
            "question_kind": "visual",
            "is_wrong": True,
            "crop_image_ref": "mistake-crops/2026620-152551__math-0001.png",
            "original_question": "根据表格计算 Tree Mansion 的面积。",
            "context_text": "Tree Mansion is 2.0 m long and 1.5 m wide.",
            "formula_latex": [{"text": "m²", "latex": "m^2"}],
            "student_facing_assets": [
                {
                    "asset_type": "table",
                    "title": "Tree Mansion dimensions",
                    "content": "Length: 2.0 m; Width: 1.5 m.",
                    "asset_ref": "student-assets/2026620-152551__math-0001__asset-001.png",
                }
            ],
            "student_answer": "2.0",
            "correct_answer": "3.0 m²",
            "simple_mistake_analysis": "把长度当成面积。",
            "solution_outline": "面积等于长乘宽。",
            "knowledge_tags": [{"tag": "图表信息提取与面积计算", "subject": "math", "confidence": 0.9}],
            "confidence": 0.86,
            "correction": {
                "original_attempt_count": 0,
                "original_correct_count": 0,
                "similar_practice_count": 0,
                "similar_correct_count": 0,
                "last_attempt_at": None,
            },
            "original_attempts": [],
        }
        accepted_raw = self.run_validator("raw-mistake", persisted_raw)
        self.assertEqual(accepted_raw.returncode, 0, accepted_raw.stderr)

        unsafe_raw = json.loads(json.dumps(persisted_raw))
        unsafe_raw["student_facing_assets"][0]["asset_ref"] = unsafe_raw["crop_image_ref"]
        rejected_raw = self.run_validator("raw-mistake", unsafe_raw)
        self.assertNotEqual(rejected_raw.returncode, 0)
        self.assertIn("asset_ref", rejected_raw.stderr)

    def test_answer_attempt_validation_requires_parent_and_correctness(self):
        valid = {
            "attempt_id": "attempt-0001",
            "subject": "math",
            "parent_kind": "practice-question",
            "parent_id": "practice-math-0001",
            "answered_at": "2026-06-21T10:00:00+08:00",
            "student_answer": "5",
            "is_correct": True,
            "evidence_ref": None,
        }

        accepted = self.run_validator("answer-attempt", valid)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

        missing_correctness = dict(valid)
        missing_correctness.pop("is_correct")
        rejected = self.run_validator("answer-attempt", missing_correctness)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("is_correct", rejected.stderr)

    def test_correction_paper_validation_allows_cross_subject_sources_but_rejects_answers(self):
        valid = {
            "correction_paper_id": "correction-paper-0001",
            "generated_at": "2026-06-21T10:05:00+08:00",
            "status": "generated",
            "source_wrong_question_ids": ["math-0001", "physics-0001"],
            "practice_question_ids": ["practice-math-0001"],
            "output_pdf_ref": "data/correction-paper-runs/correction-paper-0001.pdf",
            "contains_answers": False,
            "answer_attempts": [],
        }

        accepted = self.run_validator("correction-paper", valid)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

        with_answers = dict(valid)
        with_answers["contains_answers"] = True
        rejected = self.run_validator("correction-paper", with_answers)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("contains_answers", rejected.stderr)

    def test_explanation_artifact_validation_links_to_same_subject_wrong_question(self):
        valid = {
            "explanation_id": "explanation-math-0001",
            "subject": "math",
            "wrong_question_id": "math-0001",
            "generated_at": "2026-06-21T10:10:00+08:00",
            "summary": "这道题主要错在整数加法。",
            "systematic_explanation": "先看个位，再核对进位。",
            "sections": {
                "question_restatement": "题目要求计算 1 + 1。",
                "student_mistake": "学生把结果写成 3。",
                "root_cause": "基础加法事实不稳。",
                "visual_explanation": "结合截图检查学生书写答案。",
                "step_by_step_solution": "1 加 1 等于 2。",
                "wrong_vs_right_comparison": "错误路径多算了 1。",
                "method_card": "小数加法先数清数量。",
                "common_traps": "不要凭感觉多加。",
                "follow_up_practice_plan": "先重做原题，再做同类题。",
            },
            "teaching_sequence": [
                {
                    "step_id": "step-1",
                    "title": "读清题目",
                    "goal": "明确题目要求计算什么。",
                    "teacher_explanation": "题目要求计算 1 + 1，一共有两个 1。",
                    "student_action": "先说出两个 1 合起来是多少。",
                    "reveal": "两个 1 合起来是 2。",
                }
            ],
            "interactive_checks": [
                {
                    "check_id": "check-1",
                    "check_kind": "short_answer",
                    "question": "为什么学生答案 3 不对？",
                    "expected_answer": "因为 1 + 1 只有两个单位，一共是 2。",
                    "feedback": "要回到数量含义检查。",
                }
            ],
            "dynamic_visual_plan": {
                "visual_kind": "step_reveal",
                "summary": "用两个单位方块展示 1 + 1。",
                "steps": ["显示第一个 1", "加入第二个 1", "合计为 2"],
                "status": "planned",
                "confirmation_required": True,
            },
            "teaching_illustrations": [
                {
                    "purpose": "root_cause_portrait",
                    "linked_section": "root_cause",
                    "style": "xiaohei",
                    "structure_type": "mistake-mirror",
                    "core_idea": "小黑把简单加法当成凭感觉写答案，忽略了计数含义。",
                    "prompt": "画黑色实心、白点眼、细腿、空表情的小黑面对 1+1 时先猜 3，再回到两个小圆点重新数。",
                    "alt_text": "小黑从猜答案回到计数。",
                    "image_ref": None,
                    "needs_review": False,
                },
                {
                    "purpose": "trap_guardrail",
                    "linked_section": "common_traps",
                    "style": "xiaohei",
                    "structure_type": "avoidance-rule",
                    "core_idea": "即使题目很简单，也要先数清楚再写答案。",
                    "prompt": "画黑色实心、白点眼、细腿、空表情的小黑举起检查牌提醒：先数清楚，再写答案。",
                    "alt_text": "小黑提醒简单题也要核对。",
                    "image_ref": None,
                    "needs_review": False,
                },
            ],
            "generated_assets": [],
            "optional_generation_tasks": [
                {
                    "task_kind": "knowledge_page",
                    "asset_kind": "html_page",
                    "label": "生成知识点系统学习页",
                    "reason": "该知识点多次出错，系统学习页属于额外生成内容。",
                    "status": "suggested",
                    "confirmation_required": True,
                }
            ],
            "video_recommendations": [
                {
                    "title": "整数加法讲解",
                    "url": "https://example.com/video",
                    "source": "example",
                    "reason": "用于补充整数加法概念。",
                    "retrieved_at": "2026-06-21T10:10:00+08:00",
                    "verification_note": "测试夹具中的已验证占位链接。",
                }
            ],
            "html_ref": None,
            "model": {"provider": "native-agent", "model": "agent-vision", "fallback_used": False},
        }

        accepted = self.run_validator("explanation-artifact", valid)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

        cross_subject = dict(valid)
        cross_subject["wrong_question_id"] = "physics-0001"
        rejected = self.run_validator("explanation-artifact", cross_subject)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("wrong_question_id", rejected.stderr)

    def test_learning_profile_validation_is_single_user_without_student_id(self):
        valid = {
            "profile_id": "local-learning-profile",
            "grade_level": "K9",
            "exam_region": "",
            "subjects": ["math", "physics"],
            "learning_preferences": {
                "explanation_style": "step-by-step",
                "video_recommendations": True,
            },
            "updated_at": "2026-06-21T10:15:00+08:00",
        }

        accepted = self.run_validator("learning-profile", valid)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

        with_student_id = dict(valid)
        with_student_id["student_id"] = "student-001"
        rejected = self.run_validator("learning-profile", with_student_id)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("student_id", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
