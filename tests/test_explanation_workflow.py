from pathlib import Path
import base64
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXPLAIN = ROOT / "skills" / "peter-zhou" / "scripts" / "explain_mistake.py"
RAW_FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "raw_mistake.json"
)


PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII="
)


REQUIRED_SECTIONS = {
    "question_restatement": "Restate the problem in student-friendly language.",
    "student_mistake": "The student added incorrectly.",
    "root_cause": "Basic integer addition fact was not recalled reliably.",
    "visual_explanation": "Use the crop to compare the written answer with the correct computation.",
    "step_by_step_solution": "Compute 1 + 1 = 2.",
    "wrong_vs_right_comparison": "Wrong path gives 3; right path counts two units.",
    "method_card": "For one-digit addition, count carefully and verify.",
    "common_traps": "Do not guess when the numbers are small.",
    "follow_up_practice_plan": "Redo the original question, then try two similar additions.",
}


STUDENT_REASONING_RECONSTRUCTION = {
    "likely_steps": [
        "学生先看见 1 + 1，但没有逐个数两个单位。",
        "他把小数加法当成凭感觉回忆题，直接写出 3。",
    ],
    "misapplied_rule": "把熟悉的加法题当成可以猜答案的题，没有执行数量合并。",
    "why_it_looked_reasonable": "题目很简单，学生可能觉得不用检查，答案只要写一个小数字就行。",
    "missing_check": "写答案前没有问：第三个单位从哪里来？",
}


CORE_CONCEPT_ANALYSIS = {
    "core_knowledge_point": "加法的计数含义",
    "first_principle": "加法的本质是把两个数量集合合并，答案必须能解释每一个单位从哪里来。",
    "examiner_intent": "考学生是否真正理解 1 + 1 是两个单位合并。",
    "why_this_question_tests_it": "题目数字很小，容易诱发凭感觉写答案。",
    "invariant_across_variants": "无论数字换成 2 + 1、1 + 2，还是换成图形计数，都要先说明数量来源。",
    "extension_to_this_question": "本题要先确认只有两个单位，再判断学生答案 3 多了一个来源不明的单位。",
}


TEACHING_ILLUSTRATIONS = [
    {
        "purpose": "root_cause_portrait",
        "linked_section": "root_cause",
        "style": "xiaohei",
        "structure_type": "multi-panel-mistake-comic",
        "core_idea": "小黑把 1 + 1 看成凭感觉写答案，再被迫回到两个单位的来源检查。",
        "prompt": "画一张 16:9 原版小黑多分镜漫画：黑色实心、白点眼、细腿、空表情的小黑在三格里先凭感觉写 3，再被红色问号卡住，最后沿橙色箭头回到两个小圆点逐个计数；所有文字都作为短中文手写标注放在漫画里。",
        "alt_text": "小黑从凭感觉写三回到两个单位计数。",
        "image_ref": None,
        "needs_review": False,
    },
]


OPTIONAL_GENERATION_TASKS = [
    {
        "task_kind": "dynamic_visual",
        "asset_kind": "dynamic_visual",
        "label": "生成几何动态演示",
        "reason": "这道题涉及图形关系，分步高亮已知条件和目标量会帮助理解。",
        "status": "suggested",
        "confirmation_required": True,
    },
]


TEACHING_SEQUENCE = [
    {
        "step_id": "step-1",
        "title": "先把题目换成可检查的任务",
        "goal": "确认题目真正要求计算什么。",
        "teacher_explanation": "1 + 1 表示一个单位再加一个单位，不是凭印象写一个接近的数字。",
        "student_action": "先说出两个单位合在一起是多少。",
        "reveal": "两个单位合在一起是 2。",
    },
    {
        "step_id": "step-2",
        "title": "再核对学生答案",
        "goal": "把学生答案和正确计数对齐检查。",
        "teacher_explanation": "学生写 3，多算了一个单位。",
        "student_action": "指出多出来的那个单位在哪里。",
        "reveal": "题目没有第三个单位，所以 3 不成立。",
    },
]


INTERACTIVE_CHECKS = [
    {
        "check_id": "check-1",
        "check_kind": "short_answer",
        "question": "合上解析后，用一句话说明为什么 1 + 1 不是 3。",
        "expected_answer": "因为只有两个 1 合在一起，一共是 2。",
        "feedback": "如果答案里没有“两个单位”或“2”，说明还在凭感觉答题。",
    }
]


TRANSFER_PRACTICE_QUESTIONS = [
    {
        "question": "算一算：2 + 1 = ?",
        "expected_answer": "3",
        "solution_notes": "两个单位再加一个单位，一共三个单位。",
        "difficulty_tier": "near_transfer",
    },
    {
        "question": "图上有 1 个圆点，又添上 2 个圆点，一共有几个？",
        "expected_answer": "3 个",
        "solution_notes": "变成图形后本质仍是数量合并。",
        "difficulty_tier": "far_transfer",
    },
]


DYNAMIC_VISUAL_PLAN = {
    "visual_kind": "step_reveal",
    "summary": "用两个方块逐步出现，展示 1 + 1 如何得到 2。",
    "steps": ["显示第一个方块", "加入第二个方块", "合计为 2"],
    "status": "planned",
    "confirmation_required": True,
}


class ExplanationWorkflowTests(unittest.TestCase):
    def prepare_mistake_bank(self, root: Path) -> Path:
        data_dir = root / "data"
        data_dir.mkdir()
        raw = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        raw.setdefault("formula_latex", []).append({"text": "2^3", "latex": "2^3"})
        crop_path = data_dir / raw["crop_image_ref"]
        crop_path.parent.mkdir(parents=True)
        crop_path.write_bytes(PNG_1X1)
        bank = data_dir / "mistake-bank"
        bank.mkdir()
        (bank / "math.json").write_text(json.dumps([raw]), encoding="utf-8")
        return data_dir

    def run_build_prompt(self, data_dir: Path, output: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(EXPLAIN),
                "build-prompt",
                "--data-dir",
                str(data_dir),
                "--wrong-question-id",
                "math-0001",
                "--output",
                str(output),
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_cache_artifact(
        self,
        data_dir: Path,
        candidate: Path,
        *,
        regenerate: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        args = [
            sys.executable,
            str(EXPLAIN),
            "cache-artifact",
            "--data-dir",
            str(data_dir),
            "--wrong-question-id",
            "math-0001",
            "--candidate",
            str(candidate),
            "--now",
            "2026-06-21T13:00:00+08:00",
            "--json",
        ]
        if regenerate:
            args.append("--regenerate")
        return subprocess.run(
            args,
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_render_page(
        self,
        data_dir: Path,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(EXPLAIN),
                "render-page",
                "--data-dir",
                str(data_dir),
                "--subject",
                "math",
                "--explanation-id",
                "explanation-math-0001",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_attach_xiaohei_image(
        self,
        data_dir: Path,
        image_ref: str,
        *extra_args: str,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(EXPLAIN),
                "attach-xiaohei-image",
                "--data-dir",
                str(data_dir),
                "--subject",
                "math",
                "--explanation-id",
                "explanation-math-0001",
                "--image-ref",
                image_ref,
                *extra_args,
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_build_xiaohei_prompt(
        self,
        data_dir: Path,
        output: Path,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(EXPLAIN),
                "build-xiaohei-prompt",
                "--data-dir",
                str(data_dir),
                "--subject",
                "math",
                "--explanation-id",
                "explanation-math-0001",
                "--output",
                str(output),
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def write_candidate(self, path: Path) -> None:
        candidate = {
            "summary": "The student made a one-digit addition mistake.",
            "systematic_explanation": "Rebuild the addition from the meaning of 1 + 1.",
            "sections": REQUIRED_SECTIONS,
            "core_concept_analysis": CORE_CONCEPT_ANALYSIS,
            "student_reasoning_reconstruction": STUDENT_REASONING_RECONSTRUCTION,
            "teaching_sequence": TEACHING_SEQUENCE,
            "interactive_checks": INTERACTIVE_CHECKS,
            "transfer_practice_questions": TRANSFER_PRACTICE_QUESTIONS,
            "dynamic_visual_plan": DYNAMIC_VISUAL_PLAN,
            "teaching_illustrations": TEACHING_ILLUSTRATIONS,
            "optional_generation_tasks": OPTIONAL_GENERATION_TASKS,
            "video_recommendations": [],
            "html_ref": None,
            "model": {"provider": "native-agent", "model": "agent-vision", "fallback_used": False},
        }
        path.write_text(json.dumps(candidate), encoding="utf-8")

    def write_candidate_with_generated_assets(self, data_dir: Path, path: Path) -> None:
        asset_dir = data_dir / "explanation-assets" / "math-0001"
        asset_dir.mkdir(parents=True)
        (asset_dir / "dynamic.html").write_text("<!doctype html><title>dynamic</title><p>interactive visual</p>", encoding="utf-8")
        (asset_dir / "subject-diagram.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60"><rect width="100" height="60" fill="white"/></svg>',
            encoding="utf-8",
        )
        (asset_dir / "xiaohei-comic.png").write_bytes(PNG_1X1)
        candidate = {
            "summary": "The student made a one-digit addition mistake.",
            "systematic_explanation": "Rebuild the addition from the meaning of 1 + 1.",
            "sections": REQUIRED_SECTIONS,
            "core_concept_analysis": CORE_CONCEPT_ANALYSIS,
            "student_reasoning_reconstruction": STUDENT_REASONING_RECONSTRUCTION,
            "teaching_sequence": TEACHING_SEQUENCE,
            "interactive_checks": INTERACTIVE_CHECKS,
            "transfer_practice_questions": TRANSFER_PRACTICE_QUESTIONS,
            "dynamic_visual_plan": DYNAMIC_VISUAL_PLAN,
            "teaching_illustrations": [
                dict(TEACHING_ILLUSTRATIONS[0], image_ref="explanation-assets/math-0001/xiaohei-comic.png"),
            ],
            "generated_assets": [
                {
                    "asset_kind": "dynamic_visual",
                    "asset_ref": "explanation-assets/math-0001/dynamic.html",
                    "status": "generated",
                },
                {
                    "asset_kind": "subject_diagram",
                    "asset_ref": "explanation-assets/math-0001/subject-diagram.svg",
                    "status": "generated",
                },
                {
                    "asset_kind": "teaching_illustration",
                    "asset_ref": "explanation-assets/math-0001/xiaohei-comic.png",
                    "status": "generated",
                },
            ],
            "optional_generation_tasks": [],
            "video_recommendations": [],
            "html_ref": None,
            "model": {"provider": "native-agent", "model": "agent-vision", "fallback_used": False},
        }
        path.write_text(json.dumps(candidate), encoding="utf-8")

    def test_cache_rejects_generic_explanation_content(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistake_bank(root)
            candidate_path = root / "generic-candidate.json"
            generic_sections = {
                section: "认真审题，多练习，避免粗心。"
                for section in REQUIRED_SECTIONS
            }
            candidate = {
                "summary": "认真审题，多练习。",
                "systematic_explanation": "认真审题，多练习，避免粗心。",
                "sections": generic_sections,
                "core_concept_analysis": CORE_CONCEPT_ANALYSIS,
                "student_reasoning_reconstruction": STUDENT_REASONING_RECONSTRUCTION,
                "teaching_sequence": TEACHING_SEQUENCE,
                "interactive_checks": INTERACTIVE_CHECKS,
                "transfer_practice_questions": TRANSFER_PRACTICE_QUESTIONS,
                "dynamic_visual_plan": DYNAMIC_VISUAL_PLAN,
                "teaching_illustrations": TEACHING_ILLUSTRATIONS,
                "optional_generation_tasks": OPTIONAL_GENERATION_TASKS,
                "video_recommendations": [],
                "html_ref": None,
                "model": {"provider": "native-agent", "model": "agent-vision", "fallback_used": False},
            }
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

            cache_result = self.run_cache_artifact(data_dir, candidate_path)
            self.assertNotEqual(cache_result.returncode, 0)
            self.assertIn("explanation quality", cache_result.stderr)

    def test_cache_rejects_incomplete_core_concept_analysis(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistake_bank(root)
            candidate_path = root / "incomplete-core-concept.json"
            self.write_candidate(candidate_path)
            candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
            del candidate["core_concept_analysis"]["first_principle"]
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

            cache_result = self.run_cache_artifact(data_dir, candidate_path)

            self.assertNotEqual(cache_result.returncode, 0)
            self.assertIn("core_concept_analysis.first_principle", cache_result.stderr)

    def test_cache_rejects_unverified_video_recommendations(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistake_bank(root)
            candidate_path = root / "unverified-video-candidate.json"
            candidate = {
                "summary": "The student confused the result of 1 + 1 with another small addition fact.",
                "systematic_explanation": "Start from the meaning of addition: one unit joined with one unit makes two units.",
                "sections": REQUIRED_SECTIONS,
                "core_concept_analysis": CORE_CONCEPT_ANALYSIS,
                "student_reasoning_reconstruction": STUDENT_REASONING_RECONSTRUCTION,
                "teaching_sequence": TEACHING_SEQUENCE,
                "interactive_checks": INTERACTIVE_CHECKS,
                "transfer_practice_questions": TRANSFER_PRACTICE_QUESTIONS,
                "dynamic_visual_plan": DYNAMIC_VISUAL_PLAN,
                "teaching_illustrations": TEACHING_ILLUSTRATIONS,
                "optional_generation_tasks": OPTIONAL_GENERATION_TASKS,
                "video_recommendations": [
                    {"title": "Addition trick", "url": "https://example.com/video"}
                ],
                "html_ref": None,
                "model": {"provider": "native-agent", "model": "agent-vision", "fallback_used": False},
            }
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

            cache_result = self.run_cache_artifact(data_dir, candidate_path)
            self.assertNotEqual(cache_result.returncode, 0)
            self.assertIn("verified video", cache_result.stderr)

    def test_build_prompt_and_cache_explanation_artifact(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistake_bank(root)
            prompt_path = root / "explanation-prompt.md"

            prompt_result = self.run_build_prompt(data_dir, prompt_path)
            self.assertEqual(prompt_result.returncode, 0, prompt_result.stderr)
            prompt = prompt_path.read_text(encoding="utf-8")
            self.assertIn("math-0001", prompt)
            self.assertIn("crop_image_path", prompt)
            self.assertIn('"evidence_schema": "explanation_evidence.v1"', prompt)
            self.assertIn('"student_answer": "3"', prompt)
            self.assertIn('"correct_answer": "2"', prompt)
            self.assertIn('"simple_mistake_analysis": "Arithmetic slip."', prompt)
            self.assertNotIn("RawMistakeRecord:", prompt)
            self.assertNotIn('"paper_name"', prompt)
            self.assertNotIn('"source_file_name"', prompt)
            self.assertNotIn('"correction"', prompt)
            self.assertNotIn('"original_attempts"', prompt)
            self.assertIn('"schema_version": "explanation_draft.v2"', prompt)
            self.assertIn("visual_evidence", prompt)
            self.assertIn("root_cause", prompt)
            self.assertIn("solution_summary", prompt)
            self.assertIn("trap_analysis", prompt)
            self.assertIn("teaching_sequence", prompt)
            self.assertIn("interactive_checks", prompt)
            self.assertIn("dynamic_visual_plan", prompt)
            self.assertIn("xiaohei_comic", prompt)
            self.assertIn("core_concept_analysis", prompt)
            self.assertIn("first_principle", prompt)
            self.assertIn("invariant_across_variants", prompt)
            self.assertIn("the examiner's intent", prompt)
            self.assertIn("student_reasoning_reconstruction", prompt)
            self.assertIn("Reconstruct the student's likely wrong solving path", prompt)
            self.assertIn("transfer_practice_questions", prompt)
            self.assertIn("real 举一反三 questions", prompt)
            self.assertIn("root_cause_portrait", prompt)
            self.assertIn("multi-panel teaching comic", prompt)
            self.assertIn("2-4 small scenes", prompt)
            self.assertIn("diagnosis is visible in the comic itself", prompt)
            self.assertIn("xiaohei-illustration/", prompt)
            self.assertIn("text and drawing are generated together", prompt)
            self.assertIn("Do not request blank", prompt)
            self.assertNotIn("trap_guardrail linked to common_traps", prompt)
            self.assertIn("optional_generation_tasks", prompt)
            self.assertIn("High-cost assets require user confirmation", prompt)
            self.assertIn("Do not put the default Xiaohei comic here", prompt)
            self.assertIn("video_recommendations", prompt)
            self.assertIn("Video recommendations are not part of the default output", prompt)
            self.assertNotIn("- systematic_explanation", prompt)
            self.assertNotIn("sections object containing exactly", prompt)

            candidate_path = root / "candidate-explanation.json"
            self.write_candidate(candidate_path)

            cache_result = self.run_cache_artifact(data_dir, candidate_path)
            self.assertEqual(cache_result.returncode, 0, cache_result.stderr)
            summary = json.loads(cache_result.stdout)
            self.assertEqual(summary["explanation_id"], "explanation-math-0001")

            artifacts = json.loads((data_dir / "explanations" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(len(artifacts), 1)
            self.assertEqual(artifacts[0]["wrong_question_id"], "math-0001")
            self.assertEqual(artifacts[0]["video_recommendations"], [])
            self.assertEqual(artifacts[0]["sections"]["root_cause"], REQUIRED_SECTIONS["root_cause"])
            self.assertEqual(
                artifacts[0]["core_concept_analysis"]["core_knowledge_point"],
                "加法的计数含义",
            )
            self.assertEqual(
                artifacts[0]["core_concept_analysis"]["first_principle"],
                "加法的本质是把两个数量集合合并，答案必须能解释每一个单位从哪里来。",
            )
            self.assertEqual(
                artifacts[0]["student_reasoning_reconstruction"]["missing_check"],
                "写答案前没有问：第三个单位从哪里来？",
            )
            self.assertEqual(artifacts[0]["teaching_sequence"][0]["step_id"], "step-1")
            self.assertEqual(artifacts[0]["interactive_checks"][0]["check_id"], "check-1")
            self.assertEqual(artifacts[0]["dynamic_visual_plan"]["visual_kind"], "step_reveal")
            self.assertEqual(
                [item["purpose"] for item in artifacts[0]["teaching_illustrations"]],
                ["root_cause_portrait"],
            )
            self.assertEqual(artifacts[0]["transfer_practice_questions"][0]["question"], "算一算：2 + 1 = ?")
            self.assertEqual(artifacts[0]["generated_assets"], [])
            self.assertEqual(
                [task["task_kind"] for task in artifacts[0]["optional_generation_tasks"]],
                ["dynamic_visual"],
            )

    def test_cache_maps_compact_v2_draft_to_existing_explanation_artifact(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistake_bank(root)
            candidate_path = root / "compact-v2.json"
            candidate = {
                "schema_version": "explanation_draft.v2",
                "summary": "本题不是小数相加，而是理解两个数量合并。",
                "visual_evidence": {
                    "crop_reading": "截图中学生把 1+1 写成了 3。",
                    "record_consistency": "consistent",
                    "comparison": "截图与入库答案一致，错误发生在数量合并。",
                },
                "core_concept_analysis": CORE_CONCEPT_ANALYSIS,
                "student_reasoning_reconstruction": STUDENT_REASONING_RECONSTRUCTION,
                "root_cause": "学生没有把两个单位逐个对应起来。",
                "solution_summary": "把一个单位和另一个单位合并，得到两个单位，所以答案是 2。",
                "trap_analysis": {
                    "wrong_vs_right": "错法凭印象写小数字；正法检查每个单位的来源。",
                    "method": "先画出或数出两个单位，再写结果。",
                    "common_trap": "题目简单时最容易跳过数量核对。",
                },
                "teaching_sequence": TEACHING_SEQUENCE,
                "interactive_checks": INTERACTIVE_CHECKS,
                "transfer_practice_questions": TRANSFER_PRACTICE_QUESTIONS,
                "dynamic_visual_plan": DYNAMIC_VISUAL_PLAN,
                "xiaohei_comic": {
                    "structure_type": "multi-panel-mistake-comic",
                    "core_idea": "小黑先凭感觉写 3，再回到两个单位逐个计数。",
                    "prompt": "画一张 16:9 多分镜小黑漫画，文字与图一起生成。",
                    "alt_text": "小黑从猜答案回到逐个计数。",
                },
                "model": {
                    "provider": "native-agent",
                    "model": "agent-vision",
                    "fallback_used": False,
                },
            }
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

            cache_result = self.run_cache_artifact(data_dir, candidate_path)

            self.assertEqual(cache_result.returncode, 0, cache_result.stderr)
            artifact = json.loads(
                (data_dir / "explanations" / "math.json").read_text(encoding="utf-8")
            )[0]
            self.assertEqual(
                artifact["sections"]["question_restatement"],
                "1 + 1 = ?",
            )
            self.assertEqual(
                artifact["sections"]["root_cause"],
                candidate["root_cause"],
            )
            self.assertEqual(
                artifact["sections"]["step_by_step_solution"],
                candidate["solution_summary"],
            )
            self.assertEqual(
                artifact["sections"]["visual_explanation"],
                candidate["visual_evidence"]["comparison"],
            )
            self.assertEqual(
                artifact["teaching_illustrations"][0]["purpose"],
                "root_cause_portrait",
            )
            self.assertEqual(artifact["optional_generation_tasks"], [])
            self.assertEqual(artifact["video_recommendations"], [])

    def test_cache_reuses_archived_explanation_unless_regenerate_is_explicit(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistake_bank(root)
            candidate_path = root / "candidate-explanation.json"
            self.write_candidate(candidate_path)

            first = self.run_cache_artifact(data_dir, candidate_path)
            self.assertEqual(first.returncode, 0, first.stderr)
            first_summary = json.loads(first.stdout)
            self.assertFalse(first_summary["reused"])

            second = self.run_cache_artifact(data_dir, candidate_path)
            self.assertEqual(second.returncode, 0, second.stderr)
            second_summary = json.loads(second.stdout)
            self.assertTrue(second_summary["reused"])
            self.assertEqual(second_summary["explanation_id"], first_summary["explanation_id"])

            artifacts = json.loads((data_dir / "explanations" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(len(artifacts), 1)

            regenerated = self.run_cache_artifact(data_dir, candidate_path, regenerate=True)
            self.assertEqual(regenerated.returncode, 0, regenerated.stderr)
            regenerated_summary = json.loads(regenerated.stdout)
            self.assertFalse(regenerated_summary["reused"])
            self.assertNotEqual(regenerated_summary["explanation_id"], first_summary["explanation_id"])

            artifacts = json.loads((data_dir / "explanations" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(len(artifacts), 2)

    def test_render_page_uses_local_template_and_updates_artifact_ref(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistake_bank(root)
            candidate_path = root / "candidate-explanation.json"
            self.write_candidate(candidate_path)
            cache_result = self.run_cache_artifact(data_dir, candidate_path)
            self.assertEqual(cache_result.returncode, 0, cache_result.stderr)

            render_result = self.run_render_page(data_dir)
            self.assertEqual(render_result.returncode, 0, render_result.stderr)
            summary = json.loads(render_result.stdout)
            page_path = Path(summary["page_path"])
            self.assertTrue(page_path.exists())
            html = page_path.read_text(encoding="utf-8")
            self.assertNotIn("{{", html)
            self.assertIn('data-view-model="explanation_student_view.v1"', html)
            self.assertIn("Peter Zhou 错题拆解 · 数学", html)
            self.assertIn("这道题真正考：加法的计数含义", html)
            self.assertNotIn("Peter Zhou Explanation", html)
            self.assertNotIn("subject=math", html)
            self.assertNotIn("wrong_question_id=math-0001", html)
            self.assertIn("interactive-check", html)
            self.assertIn("teaching-illustrations", html)
            self.assertIn("pixel-world", html)
            self.assertIn("lesson-map", html)
            self.assertIn('href="#stage-source"', html)
            self.assertIn('href="#stage-diagnosis"', html)
            self.assertIn('href="#stage-solution"', html)
            self.assertIn('href="#stage-practice"', html)
            self.assertIn('id="stage-source"', html)
            self.assertIn('id="stage-diagnosis"', html)
            self.assertIn('id="stage-solution"', html)
            self.assertIn('id="stage-practice"', html)
            self.assertIn("lesson-stage", html)
            self.assertIn("source-strip", html)
            self.assertIn("clean-question-card", html)
            self.assertIn("1 + 1 = ?", html)
            self.assertIn("你的答案", html)
            self.assertIn("zoomable-image", html)
            self.assertIn("diagnosis-grid", html)
            self.assertIn("concept-panel", html)
            self.assertIn("core-principle", html)
            self.assertIn("root-cause-flashcard", html)
            self.assertIn("xiaohei-comic", html)
            self.assertIn("teaching-illustration-image", html)
            self.assertNotIn("xiaohei-caption", html)
            self.assertIn("solution-stack", html)
            self.assertIn("correct-answer-card", html)
            self.assertIn("标准答案", html)
            self.assertIn("正确方法", html)
            self.assertNotIn("dynamic-demo-card", html)
            self.assertNotIn("subject-concept-card", html)
            self.assertNotIn("动态图示计划", html)
            self.assertNotIn("这道题暂不需要动态图示", html)
            self.assertNotIn("学科图示：核心考察点", html)
            self.assertIn("guard-practice-grid", html)
            self.assertIn("trap-flashcard", html)
            self.assertIn("practice-flashcard", html)
            self.assertIn("teaching-sequence", html)
            self.assertIn("interactive-checks", html)
            self.assertIn("先把题目换成可检查的任务", html)
            self.assertIn("算一算：2 + 1 = ?", html)
            self.assertIn("answer_submission_bundle.v1", html)
            self.assertIn("下载提交 JSON", html)
            self.assertIn("grading_ref", html)
            self.assertNotIn("参考答案", html)
            self.assertNotIn("expected_answer", html)
            self.assertNotIn("solution_notes", html)
            self.assertNotIn("合上解析后，用一句话说明为什么 1 + 1 不是 3", html)
            self.assertIn("让我猜猜你为什么错", html)
            self.assertIn("核心考点", html)
            self.assertIn("底层规律", html)
            self.assertIn("出题人想看什么", html)
            self.assertNotIn("透过变体看本质", html)
            self.assertNotIn("core_concept_analysis", html)
            self.assertNotIn("dynamic_visual_plan", html)
            self.assertNotIn("teaching_sequence</span>", html)
            self.assertNotIn("wrong-question-crop</span>", html)
            self.assertIn("MathJax", html)
            self.assertIn("第三个单位从哪里来", html)
            self.assertIn("width: min(1560px", html)
            self.assertIn("grid-template-columns: repeat(4, minmax(0, 1fr))", html)
            self.assertNotIn("The student made a one-digit addition mistake.", html)
            self.assertIn("wrong-question-crop", html)
            self.assertIn("<img", html)
            self.assertIn("2026620-152551__math-0001.png", html)

            artifacts = json.loads((data_dir / "explanations" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(artifacts[0]["html_ref"], "explanation-pages/math/explanation-math-0001/index.html")
            self.assertEqual(
                artifacts[0]["generated_assets"],
                [
                    {
                        "asset_kind": "html_page",
                        "asset_ref": "explanation-pages/math/explanation-math-0001/index.html",
                        "status": "generated",
                    }
                ],
            )

    def test_render_page_never_invents_ungradeable_practice_for_legacy_artifact(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistake_bank(root)
            candidate_path = root / "candidate-explanation.json"
            self.write_candidate(candidate_path)
            candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
            candidate["transfer_practice_questions"] = None
            candidate_path.write_text(
                json.dumps(candidate, ensure_ascii=False),
                encoding="utf-8",
            )
            cache_result = self.run_cache_artifact(data_dir, candidate_path)
            self.assertEqual(cache_result.returncode, 0, cache_result.stderr)

            render_result = self.run_render_page(data_dir)

            self.assertEqual(render_result.returncode, 0, render_result.stderr)
            page_path = Path(json.loads(render_result.stdout)["page_path"])
            html = page_path.read_text(encoding="utf-8")
            self.assertIn('data-practice-key="check-0001"', html)
            self.assertNotIn('data-practice-key="generated-', html)
            self.assertNotIn("用本题方法重做一道同类题", html)

    def test_attach_xiaohei_image_replaces_prior_teaching_illustration_asset(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistake_bank(root)
            candidate_path = root / "candidate-with-assets.json"
            self.write_candidate_with_generated_assets(data_dir, candidate_path)
            cache_result = self.run_cache_artifact(data_dir, candidate_path)
            self.assertEqual(cache_result.returncode, 0, cache_result.stderr)

            new_ref = "explanation-assets/math-0001/xiaohei-comic-v2.png"
            (data_dir / new_ref).write_bytes(PNG_1X1)
            attach_result = self.run_attach_xiaohei_image(
                data_dir,
                new_ref,
                "--structure-type",
                "multi-panel-mistake-comic",
                "--core-idea",
                "小黑先漏掉分支，再回到完整检查。",
                "--prompt",
                "多分镜小黑漫画，文字都在漫画里。",
                "--alt-text",
                "小黑多分镜错因漫画。",
            )
            self.assertEqual(attach_result.returncode, 0, attach_result.stderr)

            artifacts = json.loads((data_dir / "explanations" / "math.json").read_text(encoding="utf-8"))
            artifact = artifacts[0]
            illustration = artifact["teaching_illustrations"][0]
            self.assertEqual(illustration["image_ref"], new_ref)
            self.assertEqual(illustration["structure_type"], "multi-panel-mistake-comic")
            self.assertEqual(illustration["core_idea"], "小黑先漏掉分支，再回到完整检查。")
            self.assertEqual(illustration["prompt"], "多分镜小黑漫画，文字都在漫画里。")
            self.assertEqual(illustration["alt_text"], "小黑多分镜错因漫画。")
            asset_refs = [asset["asset_ref"] for asset in artifact["generated_assets"]]
            self.assertIn(new_ref, asset_refs)
            self.assertNotIn("explanation-assets/math-0001/xiaohei-comic.png", asset_refs)
            self.assertIn("explanation-assets/math-0001/dynamic.html", asset_refs)
            self.assertIn("explanation-assets/math-0001/subject-diagram.svg", asset_refs)

    def test_build_xiaohei_prompt_requires_text_generated_inside_image(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistake_bank(root)
            candidate_path = root / "candidate-explanation.json"
            self.write_candidate(candidate_path)
            cache_result = self.run_cache_artifact(data_dir, candidate_path)
            self.assertEqual(cache_result.returncode, 0, cache_result.stderr)

            prompt_path = root / "xiaohei-prompt.txt"
            prompt_result = self.run_build_xiaohei_prompt(data_dir, prompt_path)
            self.assertEqual(prompt_result.returncode, 0, prompt_result.stderr)
            prompt = prompt_path.read_text(encoding="utf-8")
            self.assertIn("original Xiaohei illustration style", prompt)
            self.assertIn("Chinese handwritten labels to generate inside the image", prompt)
            self.assertIn("Generate the text together with the comic image", prompt)
            self.assertIn("Do not leave blank label boxes for later text overlay", prompt)
            self.assertIn("Do not rely on post-processing", prompt)
            self.assertIn("- 加法的计数含义", prompt)
            self.assertIn("- 错路", prompt)
            self.assertIn("- 漏掉检查", prompt)
            self.assertIn("加法的计数含义", prompt)

    def test_render_page_displays_generated_advanced_assets(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistake_bank(root)
            candidate_path = root / "candidate-with-assets.json"
            self.write_candidate_with_generated_assets(data_dir, candidate_path)
            cache_result = self.run_cache_artifact(data_dir, candidate_path)
            self.assertEqual(cache_result.returncode, 0, cache_result.stderr)

            render_result = self.run_render_page(data_dir)
            self.assertEqual(render_result.returncode, 0, render_result.stderr)
            page_path = Path(json.loads(render_result.stdout)["page_path"])
            html = page_path.read_text(encoding="utf-8")
            self.assertIn("generated-assets", html)
            self.assertNotIn("素材索引", html)
            self.assertIn("dynamic.html", html)
            self.assertIn("<iframe", html)
            self.assertIn('scrolling="no"', html)
            self.assertIn("subject-diagram.svg", html)
            solution_start = html.index('id="stage-solution"')
            practice_start = html.index('id="stage-practice"')
            solution_html = html[solution_start:practice_start]
            self.assertIn("dynamic.html", solution_html)
            self.assertIn("subject-diagram.svg", solution_html)
            self.assertIn("generated-asset-surface", solution_html)
            self.assertNotIn('class="media-card generated-asset"', solution_html)
            self.assertNotIn("先把题目换成可检查的任务", solution_html)


if __name__ == "__main__":
    unittest.main()
