from pathlib import Path
import base64
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
CORRECTION = ROOT / "skills" / "peter-zhou" / "scripts" / "correction_practice.py"
VISUAL_REPAIR = ROOT / "skills" / "peter-zhou" / "scripts" / "visual_asset_repair.py"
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


class CorrectionPracticeTests(unittest.TestCase):
    def load_module(self):
        spec = importlib.util.spec_from_file_location("correction_practice", CORRECTION)
        self.assertIsNotNone(spec)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        sys.path.insert(0, str(CORRECTION.parent))
        spec.loader.exec_module(module)
        return module

    def test_math_markup_formats_common_latex_style_expressions(self):
        module = self.load_module()

        markup = module.math_markup_text(
            r"若 a^m=b，求 2^{m+1}、x_i、x_{n+1}、\sqrt{4}、\frac{1}{2022}，且 a<=b。"
        )

        self.assertIn("a<super>m</super>=b", markup)
        self.assertIn("2<super>m+1</super>", markup)
        self.assertIn("x<sub>i</sub>", markup)
        self.assertIn("x<sub>n+1</sub>", markup)
        self.assertIn("√(4)", markup)
        self.assertIn("(1)/(2022)", markup)
        self.assertIn("a≤b", markup)
        self.assertNotIn("^", markup)
        self.assertNotIn(r"\sqrt", markup)

    def test_text_marks_render_as_real_emphasis_in_pdf_and_html(self):
        module = self.load_module()
        record = {
            "context_text": "少善射御，太祖尝抑之。",
            "original_question": "解释下列加点字。",
            "text_marks": [
                {
                    "field": "context_text",
                    "text": "善",
                    "occurrence": 1,
                    "style": "dot",
                },
                {
                    "field": "context_text",
                    "text": "太祖尝抑之",
                    "occurrence": 1,
                    "style": "underline",
                },
            ],
        }

        pdf_markup = module.marked_pdf_text(record["context_text"], record, "context_text")
        html_markup = module.marked_html_text(record["context_text"], record, "context_text")

        self.assertIn('善<sub><font size="7">●</font></sub>', pdf_markup)
        self.assertIn("<u>太祖尝抑之</u>", pdf_markup)
        self.assertIn(
            '<span class="text-mark text-mark-dot">善</span>',
            html_markup,
        )
        self.assertIn(
            '<span class="text-mark text-mark-underline">太祖尝抑之</span>',
            html_markup,
        )

    def test_printability_reopens_approved_question_when_required_text_marks_are_missing(self):
        module = self.load_module()
        record = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        record["subject"] = "chinese"
        record["wrong_question_id"] = "chinese-0001"
        record["original_question"] = "解释下列加点字：少善射御。"
        record["context_text"] = "少善射御。"

        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            record["print_review"] = {
                "status": "approved",
                "reviewed_by": "agent_native_vision",
                "reviewed_at": "2026-07-30T10:00:00+08:00",
                "issue_types": [],
                "review_notes": "旧审核误判为可打印。",
                "payload_sha256": "0" * 64,
            }

            state = module.print_review_state(record, data_dir)

        self.assertEqual(state["status"], "stale")
        self.assertEqual(state["reason"], "required_text_marks_missing")

    def test_student_question_text_keeps_short_options_inline_and_splits_long_options(self):
        module = self.load_module()

        short = module.student_question_text("1. What is the area? A. 2 B. 3 C. 4 D. 5")
        self.assertEqual(short, "What is the area? A. 2    B. 3    C. 4    D. 5")

        long_stem_short_options = module.student_question_text(
            "若 a=1012^2-1011^2，b=49^2+98+1，c=(1/2022)^2023·2022^2024，"
            "则 a、b、c 的大小关系正确的是（ ）。 A. a>b>c B. b>a>c C. b>c>a D. c>a>b"
        )
        self.assertIn("\nA. a>b>c    B. b>a>c    C. b>c>a    D. c>a>b", long_stem_short_options)
        self.assertNotIn("\nB. b>a>c", long_stem_short_options)

        long = module.student_question_text(
            "Choose the best reason. A. The report helps people compare several plans before travelling "
            "B. The report mainly introduces the history of one city C. The report only lists phone numbers "
            "D. The report explains why the author dislikes travel"
        )
        self.assertIn("\nA. The report helps", long)
        self.assertIn("\nB. The report mainly", long)
        self.assertIn("\nC. The report only", long)
        self.assertIn("\nD. The report explains", long)

    def test_practice_candidate_prompt_projects_only_generation_evidence(self):
        module = self.load_module()
        record = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        record["student_answer"] = "学生本次错答"
        record["simple_mistake_analysis"] = "漏掉一种分类情况"
        record["crop_image_ref"] = "mistake-crops/private-source.png"
        record["student_facing_assets"] = [
            {
                "asset_type": "geometry",
                "title": "不应进入出题提示词",
                "asset_ref": "student-assets/private.png",
            }
        ]
        record["original_attempts"] = [
            {
                "attempt_id": f"attempt-{index:04d}",
                "student_answer": f"历史作答-{index}",
                "grading_notes": "历史批改详情不用于生成新题",
            }
            for index in range(40)
        ]
        selected = []
        for index in range(20):
            item = json.loads(json.dumps(record))
            item["wrong_question_id"] = f"math-{index + 1:04d}"
            selected.append(item)

        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "practice-prompt.md"
            module.write_practice_candidate_prompt(output, selected)
            prompt = output.read_text(encoding="utf-8")

        full_records_bytes = len(
            json.dumps(selected, ensure_ascii=False, indent=2).encode("utf-8")
        )
        self.assertLess(len(prompt.encode("utf-8")), full_records_bytes * 0.5)
        self.assertIn("学生本次错答", prompt)
        self.assertIn("漏掉一种分类情况", prompt)
        self.assertIn("correct_answer", prompt)
        self.assertNotIn("original_attempts", prompt)
        self.assertNotIn("历史作答-0", prompt)
        self.assertNotIn("crop_image_ref", prompt)
        self.assertNotIn("student_facing_assets", prompt)
        self.assertNotIn("paper_id", prompt)
        self.assertNotIn('"correction"', prompt)
        self.assertIn('"wrong_question_id": "math-0003"', prompt)
        self.assertNotIn('"wrong_question_id": "math-0004"', prompt)
        self.assertNotIn('"wrong_question_id": "math-0020"', prompt)

    def rendered_pdf_has_visible_pixels(self, path: Path, root: Path) -> bool:
        if not shutil.which("pdftoppm"):
            self.skipTest("pdftoppm is not available")
        output_prefix = root / "rendered-page"
        result = subprocess.run(
            ["pdftoppm", "-png", "-f", "1", "-l", "1", str(path), str(output_prefix)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        rendered = root / "rendered-page-1.png"
        with Image.open(rendered).convert("L") as image:
            histogram = image.histogram()
        dark_pixels = sum(histogram[:245])
        return dark_pixels > 1000

    def pdf_has_embedded_font(self, path: Path) -> bool:
        reader = PdfReader(str(path))
        for page in reader.pages:
            resources = page.get("/Resources") or {}
            fonts = resources.get("/Font")
            if fonts is None:
                continue
            for font_ref in fonts.get_object().values():
                font = font_ref.get_object()
                descriptor = font.get("/FontDescriptor")
                if descriptor is None and font.get("/DescendantFonts"):
                    descendant = font["/DescendantFonts"][0].get_object()
                    descriptor = descendant.get("/FontDescriptor")
                if descriptor is None:
                    continue
                descriptor = descriptor.get_object()
                if descriptor.get("/FontFile") or descriptor.get("/FontFile2") or descriptor.get("/FontFile3"):
                    return True
        return False

    def pdf_has_image(self, path: Path) -> bool:
        reader = PdfReader(str(path))
        for page in reader.pages:
            resources = page.get("/Resources") or {}
            xobjects = resources.get("/XObject")
            if xobjects is None:
                continue
            for obj in xobjects.get_object().values():
                if obj.get_object().get("/Subtype") == "/Image":
                    return True
        return False

    def prepare_mistakes(self, root: Path) -> Path:
        data_dir = root / "data"
        bank = data_dir / "mistake-bank"
        bank.mkdir(parents=True)
        first = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        crop_path = data_dir / first["crop_image_ref"]
        crop_path.parent.mkdir(parents=True)
        crop_path.write_bytes(PNG_1X1)
        first["wrong_question_id"] = "math-0001"
        first["correction"]["similar_practice_count"] = 1
        second = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        second["wrong_question_id"] = "math-0002"
        second["question_number"] = "2"
        second["question_kind"] = "visual"
        second["context_text"] = "Passage: Tree Mansion is 2.0 m long and 1.5 m wide."
        second["original_question"] = (
            "1. What is the area? A. 2.0 m² B. 3.0 m² C. 4.0 m² D. 5.0 m². "
            "参考信息：Tree Mansion is 2.0 m long and 1.5 m wide."
        )
        safe_asset = data_dir / "student-assets" / "2026620-152551__math-0002__asset-001.png"
        safe_asset.parent.mkdir(parents=True)
        Image.new("RGB", (40, 30), "blue").save(safe_asset)
        second["student_facing_assets"] = [
            {
                "asset_type": "table",
                "title": "Tree Mansion dimensions",
                "content": "Length: 2.0 m; Width: 1.5 m.",
                "asset_ref": "student-assets/2026620-152551__math-0002__asset-001.png",
            }
        ]
        second["student_answer"] = "4"
        second["correction"]["original_correct_count"] = 0
        (bank / "math.json").write_text(json.dumps([first, second]), encoding="utf-8")
        return data_dir

    def write_candidate(self, root: Path) -> Path:
        candidate = {
            "practice_questions": [
                {
                    "subject": "math",
                    "linked_wrong_question_ids": ["math-0002", "math-0001"],
                    "question": "Calculate 3 + 4.",
                    "expected_answer": "7",
                    "solution_notes": "Add the two one-digit numbers.",
                    "difficulty_tier": "basic",
                    "knowledge_tags": [
                        {"tag": "integer addition", "subject": "math", "confidence": 0.8}
                    ],
                }
            ]
        }
        path = root / "practice-candidate.json"
        path.write_text(json.dumps(candidate), encoding="utf-8")
        return path

    def approve_printability(self, data_dir: Path) -> None:
        records = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
        review_path = data_dir.parent / "printability-review.json"
        review_path.write_text(
            json.dumps(
                {
                    "schema_version": "correction_printability_review.v1",
                    "items": [
                        {
                            "wrong_question_id": record["wrong_question_id"],
                            "status": "approved",
                            "issue_types": [],
                            "review_notes": "测试夹具已确认完整可打印。",
                        }
                        for record in records
                    ],
                }
            ),
            encoding="utf-8",
        )
        approved = subprocess.run(
            [
                sys.executable,
                str(VISUAL_REPAIR),
                "apply-print-review",
                "--data-dir",
                str(data_dir),
                "--reviews",
                str(review_path),
                "--reviewed-at",
                "2026-06-21T13:59:00+08:00",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(approved.returncode, 0, approved.stderr)

    def run_generate(
        self,
        data_dir: Path,
        candidate_path: Path,
        *,
        approve: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        if approve:
            self.approve_printability(data_dir)
        return subprocess.run(
            [
                sys.executable,
                str(CORRECTION),
                "generate",
                "--data-dir",
                str(data_dir),
                "--candidate",
                str(candidate_path),
                "--now",
                "2026-06-21T14:00:00+08:00",
                "--max-wrong",
                "2",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_original_attempt(self, data_dir: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(CORRECTION),
                "record-original-attempt",
                "--data-dir",
                str(data_dir),
                "--wrong-question-id",
                "math-0002",
                "--student-answer",
                "2",
                "--is-correct",
                "true",
                "--answered-at",
                "2026-06-21T14:30:00+08:00",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_practice_attempt(self, data_dir: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(CORRECTION),
                "record-practice-attempt",
                "--data-dir",
                str(data_dir),
                "--practice-question-id",
                "practice-math-0001",
                "--student-answer",
                "7",
                "--is-correct",
                "true",
                "--answered-at",
                "2026-06-21T14:40:00+08:00",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_returned_prompt(
        self,
        data_dir: Path,
        returned_file: Path,
        output: Path,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(CORRECTION),
                "build-returned-prompt",
                "--data-dir",
                str(data_dir),
                "--correction-paper-id",
                "correction-paper-0001",
                "--returned-file",
                str(returned_file),
                "--output",
                str(output),
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_render_html(self, data_dir: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(CORRECTION),
                "render-html",
                "--data-dir",
                str(data_dir),
                "--correction-paper-id",
                "correction-paper-0001",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_generate_correction_paper_and_practice_records(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            candidate_path = self.write_candidate(root)

            result = self.run_generate(data_dir, candidate_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["selected_wrong_question_ids"], ["math-0001", "math-0002"])
            self.assertEqual(summary["correction_paper_id"], "correction-paper-0001")

            practice = json.loads((data_dir / "practice-questions" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(practice[0]["practice_question_id"], "practice-math-0001")
            self.assertEqual(practice[0]["linked_wrong_question_ids"], ["math-0002", "math-0001"])

            papers = json.loads((data_dir / "correction-papers" / "index.json").read_text(encoding="utf-8"))
            self.assertFalse(papers[0]["contains_answers"])
            pdf_path = data_dir / papers[0]["output_pdf_ref"]
            self.assertTrue(pdf_path.exists())
            self.assertTrue(pdf_path.read_bytes().startswith(b"%PDF"))
            reader = PdfReader(str(pdf_path))
            self.assertGreaterEqual(len(reader.pages), 1)
            self.assertEqual(len(reader.pages), 1)
            visible_text = "\n".join(page.extract_text() or "" for page in reader.pages)
            self.assertIn("Peter Zhou 订正练习卷", visible_text)
            self.assertIn("correction-paper-0001", visible_text)
            self.assertIn("一、原题重做", visible_text)
            self.assertIn("二、基础巩固", visible_text)
            self.assertNotIn("来源：", visible_text)
            self.assertNotIn("页码：", visible_text)
            self.assertNotIn("知识点：", visible_text)
            self.assertNotIn("关联错题：", visible_text)
            self.assertNotIn("math-0002", visible_text)
            self.assertNotIn("practice-math-0001", visible_text)
            self.assertNotIn("math Q2", visible_text)
            self.assertIn("2. Passage: Tree Mansion is 2.0 m long and 1.5 m wide.", visible_text)
            self.assertIn("What is the area?", visible_text)
            self.assertNotIn("题目前置材料", visible_text)
            self.assertIn("Passage: Tree Mansion is 2.0 m long and 1.5 m wide.", visible_text)
            self.assertRegex(visible_text, r"What is the area\?\s+A\. 2\.0 m²\s+B\. 3\.0 m²\s+C\. 4\.0 m²\s+D\. 5\.0 m²")
            self.assertIn("Tree Mansion dimensions", visible_text)
            self.assertIn("Length: 2.0 m; Width: 1.5 m.", visible_text)
            self.assertNotIn("参考信息", visible_text)
            self.assertIn("1 + 1 = ?", visible_text)
            self.assertIn("Calculate 3 + 4.", visible_text)
            self.assertGreaterEqual(visible_text.count("答："), 3)
            self.assertNotIn("解：", visible_text)
            self.assertNotIn("Original Redo", visible_text)
            self.assertNotIn("Similar Practice", visible_text)
            self.assertNotIn("Answer", visible_text)
            self.assertNotIn("Work", visible_text)
            self.assertNotIn("Student-facing visual data", visible_text)
            self.assertNotIn("table:", visible_text)
            self.assertNotIn("Expected answer", visible_text)
            self.assertNotIn("Add the two one-digit numbers.", visible_text)
            self.assertTrue(self.pdf_has_image(pdf_path))
            self.assertTrue(self.pdf_has_embedded_font(pdf_path))
            self.assertTrue(self.rendered_pdf_has_visible_pixels(pdf_path, root))

    def test_generate_refuses_unreviewed_student_questions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            candidate_path = self.write_candidate(root)

            result = self.run_generate(data_dir, candidate_path, approve=False)

            self.assertEqual(result.returncode, 1)
            self.assertIn("printability review required", result.stderr)
            self.assertFalse((data_dir / "correction-papers" / "index.json").exists())

    def test_generate_reopens_latest_failed_original_even_with_historical_score(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            bank_path = data_dir / "mistake-bank" / "math.json"
            records = json.loads(bank_path.read_text(encoding="utf-8"))
            records[0]["correction"]["original_attempt_count"] = 2
            records[0]["correction"]["original_correct_count"] = 1
            records[0]["correction"]["last_attempt_at"] = "2026-07-19T10:00:00+08:00"
            records[0]["original_attempts"] = [
                {
                    "attempt_id": "attempt-0001",
                    "subject": "math",
                    "parent_kind": "wrong-question",
                    "parent_id": "math-0001",
                    "answered_at": "2026-07-18T10:00:00+08:00",
                    "student_answer": "2",
                    "is_correct": True,
                    "evidence_ref": "answer-submission:first#item-0001",
                },
                {
                    "attempt_id": "attempt-0002",
                    "subject": "math",
                    "parent_kind": "wrong-question",
                    "parent_id": "math-0001",
                    "answered_at": "2026-07-19T10:00:00+08:00",
                    "student_answer": "3",
                    "is_correct": False,
                    "evidence_ref": "answer-submission:second#item-0001",
                },
            ]
            bank_path.write_text(json.dumps(records), encoding="utf-8")

            result = self.run_generate(data_dir, self.write_candidate(root))

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertIn("math-0001", summary["selected_wrong_question_ids"])
            self.assertEqual(summary["repeat_correction_wrong_question_ids"], ["math-0001"])

    def test_generate_requires_transfer_practice_for_each_reopened_original(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            bank_path = data_dir / "mistake-bank" / "math.json"
            records = json.loads(bank_path.read_text(encoding="utf-8"))
            records[0]["correction"]["original_attempt_count"] = 1
            records[0]["correction"]["last_attempt_at"] = "2026-07-19T10:00:00+08:00"
            records[0]["original_attempts"] = [
                {
                    "attempt_id": "attempt-0001",
                    "subject": "math",
                    "parent_kind": "wrong-question",
                    "parent_id": "math-0001",
                    "answered_at": "2026-07-19T10:00:00+08:00",
                    "student_answer": "3",
                    "is_correct": False,
                    "evidence_ref": "answer-submission:failed#item-0001",
                }
            ]
            bank_path.write_text(json.dumps(records), encoding="utf-8")
            candidate = json.loads(self.write_candidate(root).read_text(encoding="utf-8"))
            candidate["practice_questions"][0]["linked_wrong_question_ids"] = ["math-0002"]
            candidate_path = root / "practice-without-repeat-coverage.json"
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

            result = self.run_generate(data_dir, candidate_path)

            self.assertEqual(result.returncode, 1)
            self.assertIn("math-0001", result.stderr)
            self.assertIn("transfer practice", result.stderr)
            self.assertFalse((data_dir / "practice-questions" / "math.json").exists())
            self.assertFalse((data_dir / "correction-papers" / "index.json").exists())

    def test_generate_rejects_visual_dependent_practice_without_an_asset(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            candidate = json.loads(self.write_candidate(root).read_text(encoding="utf-8"))
            candidate["practice_questions"][0]["question"] = (
                "在△ABC中，∠ACB=90°，延长CB到点E，连接AE，过点A作AF⊥AE，"
                "连接BF并交AC的延长线于点D，求AD。"
            )
            candidate_path = root / "visual-dependent-practice.json"
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

            result = self.run_generate(data_dir, candidate_path)

            self.assertEqual(result.returncode, 1)
            self.assertIn("visual-dependent practice requires an asset", result.stderr)
            self.assertFalse((data_dir / "practice-questions" / "math.json").exists())
            self.assertFalse((data_dir / "correction-papers" / "index.json").exists())

    def test_generate_rejects_practice_without_archived_expected_answer(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            candidate = json.loads(self.write_candidate(root).read_text(encoding="utf-8"))
            candidate["practice_questions"][0]["expected_answer"] = ""
            candidate_path = root / "practice-without-answer.json"
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

            result = self.run_generate(data_dir, candidate_path)

            self.assertEqual(result.returncode, 1)
            self.assertIn("expected_answer", result.stderr)
            self.assertFalse((data_dir / "practice-questions" / "math.json").exists())
            self.assertFalse((data_dir / "correction-papers" / "index.json").exists())

    def test_generate_rejects_original_without_archived_correct_answer(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            bank_path = data_dir / "mistake-bank" / "math.json"
            records = json.loads(bank_path.read_text(encoding="utf-8"))
            records[0]["correct_answer"] = ""
            bank_path.write_text(json.dumps(records), encoding="utf-8")

            result = self.run_generate(data_dir, self.write_candidate(root))

            self.assertEqual(result.returncode, 1)
            self.assertIn("canonical correct_answer", result.stderr)
            self.assertIn("math-0001", result.stderr)
            self.assertFalse((data_dir / "practice-questions" / "math.json").exists())
            self.assertFalse((data_dir / "correction-papers" / "index.json").exists())

    def test_long_reading_context_uses_remaining_page_space(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            bank_path = data_dir / "mistake-bank" / "math.json"
            records = json.loads(bank_path.read_text(encoding="utf-8"))
            records[0]["context_text"] = ""
            records[0]["original_question"] = "先完成这道短题：1+1=？"
            records[1]["question_kind"] = "text"
            records[1]["student_facing_assets"] = []
            records[1]["context_text"] = (
                "外婆的早饭\n"
                "李娟\n"
                "①一般来说，外婆吃过早饭都会睡一会儿觉的。\n"
                + "\n".join(f"②这是需要连续阅读的正文第{index}段。" for index in range(30))
            )
            records[1]["original_question"] = "请结合全文分析炊烟描写的作用。"
            bank_path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")

            result = self.run_generate(data_dir, self.write_candidate(root))

            self.assertEqual(result.returncode, 0, result.stderr)
            paper = json.loads(
                (data_dir / "correction-papers" / "index.json").read_text(encoding="utf-8")
            )[0]
            pages = [
                page.extract_text() or ""
                for page in PdfReader(str(data_dir / paper["output_pdf_ref"])).pages
            ]
            title_page = next(index for index, text in enumerate(pages) if "外婆的早饭" in text)
            self.assertEqual(title_page, 0)

    def test_generate_refuses_question_when_reviewed_asset_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            candidate_path = self.write_candidate(root)
            self.approve_printability(data_dir)
            asset_path = data_dir / "student-assets" / "2026620-152551__math-0002__asset-001.png"
            Image.new("RGB", (40, 30), "red").save(asset_path)

            result = self.run_generate(data_dir, candidate_path, approve=False)

            self.assertEqual(result.returncode, 1)
            self.assertIn("math-0002", result.stderr)
            self.assertIn("printability review required", result.stderr)

    def test_record_attempts_update_mistake_and_practice_counters(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            candidate_path = self.write_candidate(root)
            generate = self.run_generate(data_dir, candidate_path)
            self.assertEqual(generate.returncode, 0, generate.stderr)

            original = self.run_original_attempt(data_dir)
            self.assertEqual(original.returncode, 0, original.stderr)
            practice = self.run_practice_attempt(data_dir)
            self.assertEqual(practice.returncode, 0, practice.stderr)

            mistakes = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            by_id = {record["wrong_question_id"]: record for record in mistakes}
            self.assertEqual(by_id["math-0002"]["correction"]["original_attempt_count"], 1)
            self.assertEqual(by_id["math-0002"]["correction"]["original_correct_count"], 1)
            self.assertEqual(by_id["math-0002"]["correction"]["similar_practice_count"], 1)
            self.assertEqual(by_id["math-0002"]["correction"]["similar_correct_count"], 1)
            self.assertEqual(by_id["math-0001"]["correction"]["similar_practice_count"], 2)
            self.assertEqual(by_id["math-0001"]["correction"]["similar_correct_count"], 1)

            practice_records = json.loads((data_dir / "practice-questions" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(len(practice_records[0]["answer_attempts"]), 1)
            self.assertEqual(json.loads(practice.stdout)["linked_wrong_question_ids"], ["math-0002", "math-0001"])

    def test_build_returned_answer_sheet_prompt_uses_saved_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            candidate_path = self.write_candidate(root)
            generate = self.run_generate(data_dir, candidate_path)
            self.assertEqual(generate.returncode, 0, generate.stderr)
            returned_file = root / "returned.jpg"
            returned_file.write_bytes(b"photo placeholder")
            prompt_path = root / "returned-prompt.md"

            result = self.run_returned_prompt(data_dir, returned_file, prompt_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            prompt = prompt_path.read_text(encoding="utf-8")
            self.assertIn("correction-paper-0001", prompt)
            self.assertIn("model-native vision", prompt)
            self.assertIn("handwritten answers", prompt)
            self.assertIn("practice-math-0001", prompt)
            self.assertIn("Do not use OCR as the primary path", prompt)

    def test_render_electronic_correction_paper_html_downloads_submission_bundle(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_mistakes(root)
            candidate_path = self.write_candidate(root)
            generate = self.run_generate(data_dir, candidate_path)
            self.assertEqual(generate.returncode, 0, generate.stderr)

            result = self.run_render_html(data_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["correction_paper_id"], "correction-paper-0001")
            self.assertEqual(
                summary["html_ref"],
                "correction-papers/html/correction-paper-0001/index.html",
            )
            html_path = data_dir / summary["html_ref"]
            self.assertTrue(html_path.exists())
            html = html_path.read_text(encoding="utf-8")
            self.assertIn("Peter Zhou 电子订正卷", html)
            self.assertIn("correction-paper-0001", html)
            self.assertIn("answer_submission_bundle.v1", html)
            self.assertIn("correction_paper_html", html)
            self.assertIn("original_wrong_question", html)
            self.assertIn("stored_practice_question", html)
            self.assertIn("下载提交 JSON", html)
            self.assertIn("localStorage", html)
            self.assertIn("data-answer-id", html)
            self.assertIn("What is the area?", html)
            self.assertIn("Tree Mansion dimensions", html)
            self.assertIn("student-assets/2026620-152551__math-0002__asset-001.png", html)
            self.assertIn("Calculate 3 + 4.", html)
            self.assertNotIn("参考信息", html)
            self.assertNotIn("Expected answer", html)
            self.assertNotIn("expected_answer", html)
            self.assertNotIn("solution_notes", html)
            self.assertNotIn("Add the two one-digit numbers.", html)
            self.assertNotIn("mistake-crops", html)


if __name__ == "__main__":
    unittest.main()
