from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE = ROOT / "skills" / "peter-zhou" / "scripts" / "knowledge_overview.py"
RAW_FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "raw_mistake.json"
)


class KnowledgeOverviewTests(unittest.TestCase):
    def prepare_data(self, root: Path) -> Path:
        data_dir = root / "data"
        bank = data_dir / "mistake-bank"
        bank.mkdir(parents=True)
        mastered = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        mastered["wrong_question_id"] = "math-0001"
        mastered["correction"]["original_correct_count"] = 1
        unmastered = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        unmastered["wrong_question_id"] = "math-0002"
        unmastered["question_number"] = "2"
        excluded = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        excluded["wrong_question_id"] = "math-0003"
        excluded["is_wrong"] = False
        (bank / "math.json").write_text(json.dumps([mastered, unmastered, excluded]), encoding="utf-8")
        (data_dir / "source-documents.json").write_text(
            json.dumps(
                [
                    {
                        "file_name": "IMG_2026620_152551.pdf",
                        "paper_id": "2026620-152551",
                        "status": "processed",
                        "paper_name": "June math practice",
                        "paper_date": "2026-06-20",
                        "subject": "math",
                        "processed_at": "2026-06-21T12:00:00+08:00",
                        "confirmed_at": None,
                        "retry_count": 0,
                    }
                ]
            ),
            encoding="utf-8",
        )
        correction_dir = data_dir / "correction-papers"
        correction_dir.mkdir()
        (correction_dir / "index.json").write_text(
            json.dumps(
                [
                    {
                        "correction_paper_id": "correction-paper-0001",
                        "generated_at": "2026-06-21T14:00:00+08:00",
                        "status": "generated",
                        "source_wrong_question_ids": ["math-0002"],
                        "practice_question_ids": [],
                        "output_pdf_ref": "correction-papers/files/correction-paper-0001.pdf",
                        "contains_answers": False,
                        "answer_attempts": [],
                    }
                ]
            ),
            encoding="utf-8",
        )
        return data_dir

    def run_knowledge_page(self, data_dir: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(KNOWLEDGE),
                "knowledge-page",
                "--data-dir",
                str(data_dir),
                "--subject",
                "math",
                "--tag",
                "Integer Addition",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_knowledge_page_refresh(self, data_dir: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(KNOWLEDGE),
                "knowledge-page",
                "--data-dir",
                str(data_dir),
                "--subject",
                "math",
                "--tag",
                "Integer Addition",
                "--refresh",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_chinese_knowledge_page(self, data_dir: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(KNOWLEDGE),
                "knowledge-page",
                "--data-dir",
                str(data_dir),
                "--subject",
                "unknown",
                "--tag",
                "中国古代政治制度",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_overview(self, data_dir: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(KNOWLEDGE),
                "overview",
                "--data-dir",
                str(data_dir),
                "--top-n",
                "3",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_knowledge_page_is_archived_and_reused(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))

            first = self.run_knowledge_page(data_dir)
            self.assertEqual(first.returncode, 0, first.stderr)
            first_summary = json.loads(first.stdout)
            self.assertFalse(first_summary["reused"])
            page_path = Path(first_summary["page_path"])
            self.assertTrue(page_path.exists())
            html = page_path.read_text(encoding="utf-8")
            self.assertIn("problem-anchor", html)
            self.assertIn("first-principles", html)
            self.assertIn("concept-decomposition", html)
            self.assertIn("prerequisites", html)
            self.assertIn("ConcepTest", html)
            self.assertIn("common-error-diagnosis", html)
            self.assertIn("transfer-question", html)
            self.assertIn("math-0001", html)
            self.assertIn("1 + 1 = ?", html)
            self.assertIn("student answer: 3", html)
            self.assertIn("correct answer: 2", html)
            self.assertFalse((data_dir / "learning-sessions.json").exists())

            second = self.run_knowledge_page(data_dir)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertTrue(json.loads(second.stdout)["reused"])

    def test_knowledge_page_can_refresh_archived_page(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            first = self.run_knowledge_page(data_dir)
            self.assertEqual(first.returncode, 0, first.stderr)
            page_path = Path(json.loads(first.stdout)["page_path"])
            page_path.write_text("stale page", encoding="utf-8")

            refresh = self.run_knowledge_page_refresh(data_dir)
            self.assertEqual(refresh.returncode, 0, refresh.stderr)
            summary = json.loads(refresh.stdout)
            self.assertFalse(summary["reused"])
            html = page_path.read_text(encoding="utf-8")
            self.assertIn("problem-anchor", html)
            self.assertIn("1 + 1 = ?", html)

    def test_knowledge_page_accepts_non_ascii_tags(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))

            result = self.run_chinese_knowledge_page(data_dir)
            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertIn("knowledge-pages/unknown/tag-", summary["page_ref"])

            metadata = json.loads((Path(summary["page_path"]).parent / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["tag"], "中国古代政治制度")
            self.assertTrue(metadata["normalized_tag"].startswith("tag-"))

    def test_knowledge_page_writes_archive_index_and_overview_recommends_confirmation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))

            overview_before = self.run_overview(data_dir)
            self.assertEqual(overview_before.returncode, 0, overview_before.stderr)
            before = json.loads(overview_before.stdout)
            self.assertEqual(before["knowledge_page_recommendations"][0]["subject"], "math")
            self.assertEqual(before["knowledge_page_recommendations"][0]["tag"], "integer addition")
            self.assertEqual(before["knowledge_page_recommendations"][0]["status"], "recommended")
            self.assertTrue(before["knowledge_page_recommendations"][0]["confirmation_required"])
            self.assertIsNone(before["knowledge_page_recommendations"][0]["html_ref"])

            generated = self.run_knowledge_page(data_dir)
            self.assertEqual(generated.returncode, 0, generated.stderr)
            summary = json.loads(generated.stdout)
            self.assertFalse(summary["reused"])
            self.assertEqual(summary["index_path"], str(data_dir / "knowledge-pages" / "index.json"))

            index = json.loads((data_dir / "knowledge-pages" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(index), 1)
            self.assertEqual(index[0]["subject"], "math")
            self.assertEqual(index[0]["tag"], "Integer Addition")
            self.assertEqual(index[0]["status"], "generated")
            self.assertEqual(index[0]["html_ref"], "knowledge-pages/math/integer-addition/index.html")
            self.assertEqual(index[0]["source_wrong_question_ids"], ["math-0001", "math-0002"])

            overview_after = self.run_overview(data_dir)
            self.assertEqual(overview_after.returncode, 0, overview_after.stderr)
            after = json.loads(overview_after.stdout)
            self.assertEqual(after["knowledge_page_recommendations"][0]["status"], "archived")
            self.assertEqual(
                after["knowledge_page_recommendations"][0]["html_ref"],
                "knowledge-pages/math/integer-addition/index.html",
            )

    def test_overview_computes_mastery_and_weak_tags_on_demand(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))

            result = self.run_overview(data_dir)
            self.assertEqual(result.returncode, 0, result.stderr)
            overview = json.loads(result.stdout)
            self.assertEqual(overview["total_wrong_count"], 2)
            self.assertEqual(overview["mastered_wrong_count"], 1)
            self.assertEqual(overview["unmastered_wrong_count"], 1)
            self.assertEqual(overview["total_mastery_score"], 1.0)
            self.assertEqual(overview["learning_progress"], 0.5)
            self.assertEqual(overview["subjects"]["math"]["wrong_count"], 2)
            self.assertEqual(overview["weak_tags"][0]["tag"], "integer addition")
            self.assertEqual(overview["weak_tags"][0]["unmastered_count"], 1)
            self.assertEqual(overview["correction_candidates"][0]["wrong_question_id"], "math-0002")
            self.assertEqual(overview["correction_candidates"][0]["mastery_score"], 0.0)
            self.assertEqual(overview["recent_sources"][0]["file_name"], "IMG_2026620_152551.pdf")
            self.assertEqual(overview["recent_correction_papers"][0]["correction_paper_id"], "correction-paper-0001")

    def test_one_correct_similar_practice_marks_wrong_question_mastered(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            bank_path = data_dir / "mistake-bank" / "math.json"
            records = json.loads(bank_path.read_text(encoding="utf-8"))
            records[1]["correction"]["similar_practice_count"] = 1
            records[1]["correction"]["similar_correct_count"] = 1
            bank_path.write_text(json.dumps(records), encoding="utf-8")

            result = self.run_overview(data_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            overview = json.loads(result.stdout)
            self.assertEqual(overview["mastered_wrong_count"], 2)
            self.assertEqual(overview["learning_progress"], 1.0)
            self.assertNotIn(
                "math-0002",
                [item["wrong_question_id"] for item in overview["correction_candidates"]],
            )

    def test_latest_wrong_original_redo_reopens_mastered_question(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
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

            result = self.run_overview(data_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            overview = json.loads(result.stdout)
            self.assertEqual(overview["mastered_wrong_count"], 0)
            self.assertEqual(overview["repeat_correction_count"], 1)
            candidate = next(
                item
                for item in overview["correction_candidates"]
                if item["wrong_question_id"] == "math-0001"
            )
            self.assertEqual(candidate["mastery_score"], 1.0)
            self.assertTrue(candidate["needs_repeat_correction"])


if __name__ == "__main__":
    unittest.main()
