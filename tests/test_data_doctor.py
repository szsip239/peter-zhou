from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
DOCTOR = ROOT / "skills" / "peter-zhou" / "scripts" / "data_doctor.py"
RAW_FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "raw_mistake.json"
)


class DataDoctorTests(unittest.TestCase):
    def run_doctor(self, *args: str) -> dict:
        result = subprocess.run(
            [sys.executable, str(DOCTOR), *args, "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_prune_cache_is_dry_run_by_default_and_never_targets_canonical_assets(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            cache = data_dir / "rendered-pages" / "paper-1"
            cache.mkdir(parents=True)
            (cache / "page.png").write_bytes(b"cache")
            crop = data_dir / "mistake-crops" / "paper__math-0001.png"
            crop.parent.mkdir()
            crop.write_bytes(b"canonical")

            preview = self.run_doctor("prune-cache", "--data-dir", str(data_dir))

            self.assertTrue(preview["dry_run"])
            self.assertTrue((cache / "page.png").exists())
            self.assertTrue(crop.exists())
            self.assertNotIn("mistake-crops", json.dumps(preview))

            applied = self.run_doctor(
                "prune-cache",
                "--data-dir",
                str(data_dir),
                "--apply",
            )
            self.assertFalse(applied["dry_run"])
            self.assertFalse(cache.exists())
            self.assertTrue(crop.exists())

    def test_audit_reports_processed_stored_practice_without_exact_mastery_evidence(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            (data_dir / "mistake-bank").mkdir(parents=True)
            (data_dir / "practice-questions").mkdir()
            (data_dir / "answer-submissions" / "processed").mkdir(parents=True)
            mistake = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
            crop = data_dir / mistake["crop_image_ref"]
            crop.parent.mkdir(parents=True)
            crop.write_bytes(b"crop")
            practice = {
                "practice_question_id": "practice-math-0001",
                "subject": "math",
                "linked_wrong_question_ids": ["math-0001"],
                "question": "Calculate 3 + 4.",
                "expected_answer": "7",
                "solution_notes": "Add the two one-digit numbers.",
                "difficulty_tier": "basic",
                "knowledge_tags": [
                    {"tag": "integer addition", "subject": "math", "confidence": 0.8}
                ],
                "answer_attempts": [],
            }
            submission_id = "submission-test-0001"
            item_id = "item-0001"
            processed = {
                "schema_version": "answer_submission_processed.v1",
                "submission": {
                    "schema_version": "answer_submission_bundle.v1",
                    "submission_id": submission_id,
                    "submission_source": "correction_paper_html",
                    "client_status": "submitted",
                    "created_at": "2026-07-16T10:00:00+08:00",
                    "submitted_at": "2026-07-16T10:00:00+08:00",
                    "source_artifact": {
                        "artifact_kind": "correction_paper",
                        "correction_paper_id": "correction-paper-0001",
                    },
                    "items": [
                        {
                            "submission_item_id": item_id,
                            "target_kind": "stored_practice_question",
                            "subject": "math",
                            "practice_question_id": "practice-math-0001",
                            "linked_wrong_question_ids": ["math-0001"],
                            "answer_format": "text",
                            "student_answer": "7",
                            "answered_at": "2026-07-16T10:00:00+08:00",
                        }
                    ],
                },
            }
            (data_dir / "mistake-bank" / "math.json").write_text(
                json.dumps([mistake]), encoding="utf-8"
            )
            (data_dir / "practice-questions" / "math.json").write_text(
                json.dumps([practice]), encoding="utf-8"
            )
            (data_dir / "answer-submissions" / "processed" / f"{submission_id}.json").write_text(
                json.dumps(processed), encoding="utf-8"
            )

            report = self.run_doctor("audit", "--data-dir", str(data_dir))

            self.assertIn(
                {
                    "code": "processed_submission_missing_mastery_evidence",
                    "ref": f"answer-submission:{submission_id}#{item_id}",
                },
                report["issues"],
            )

    def test_audit_resolves_stored_practice_links_from_the_practice_record(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            (data_dir / "mistake-bank").mkdir(parents=True)
            (data_dir / "practice-questions").mkdir()
            (data_dir / "answer-submissions" / "processed").mkdir(parents=True)
            submission_id = "submission-test-0002"
            item_id = "item-0001"
            evidence_ref = f"answer-submission:{submission_id}#{item_id}"

            mistake = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
            mistake["correction"]["similar_practice_count"] = 1
            mistake["correction"]["similar_correct_count"] = 1
            mistake["correction"]["last_attempt_at"] = "2026-07-16T10:00:00+08:00"
            mistake["correction"]["similar_practice_evidence_refs"] = [evidence_ref]
            crop = data_dir / mistake["crop_image_ref"]
            crop.parent.mkdir(parents=True)
            crop.write_bytes(b"crop")
            practice = {
                "practice_question_id": "practice-math-0001",
                "subject": "math",
                "linked_wrong_question_ids": ["math-0001"],
                "question": "Calculate 3 + 4.",
                "expected_answer": "7",
                "solution_notes": "Add the two one-digit numbers.",
                "difficulty_tier": "basic",
                "knowledge_tags": [
                    {"tag": "integer addition", "subject": "math", "confidence": 0.8}
                ],
                "answer_attempts": [
                    {
                        "attempt_id": "attempt-0001",
                        "subject": "math",
                        "parent_kind": "practice-question",
                        "parent_id": "practice-math-0001",
                        "answered_at": "2026-07-16T10:00:00+08:00",
                        "student_answer": "7",
                        "is_correct": True,
                        "evidence_ref": evidence_ref,
                    }
                ],
            }
            processed = {
                "schema_version": "answer_submission_processed.v1",
                "submission": {
                    "schema_version": "answer_submission_bundle.v1",
                    "submission_id": submission_id,
                    "submission_source": "correction_paper_scan",
                    "client_status": "submitted",
                    "created_at": "2026-07-16T10:00:00+08:00",
                    "submitted_at": "2026-07-16T10:00:00+08:00",
                    "source_artifact": {
                        "artifact_kind": "correction_paper",
                        "correction_paper_id": "correction-paper-0001",
                    },
                    "items": [
                        {
                            "submission_item_id": item_id,
                            "target_kind": "stored_practice_question",
                            "subject": "math",
                            "practice_question_id": "practice-math-0001",
                            "student_answer": "7",
                            "answered_at": "2026-07-16T10:00:00+08:00",
                            "answer_format": "text",
                        }
                    ],
                },
            }
            (data_dir / "mistake-bank" / "math.json").write_text(
                json.dumps([mistake]), encoding="utf-8"
            )
            (data_dir / "practice-questions" / "math.json").write_text(
                json.dumps([practice]), encoding="utf-8"
            )
            (data_dir / "answer-submissions" / "processed" / f"{submission_id}.json").write_text(
                json.dumps(processed), encoding="utf-8"
            )

            report = self.run_doctor("audit", "--data-dir", str(data_dir))

            self.assertFalse(
                any(
                    issue["code"] == "processed_submission_missing_mastery_evidence"
                    for issue in report["issues"]
                )
            )

    def test_audit_reports_invalid_store_and_nested_orphan_without_crashing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            bank = data_dir / "mistake-bank"
            bank.mkdir(parents=True)
            (bank / "math.json").write_text("{broken", encoding="utf-8")
            orphan = data_dir / "student-assets" / "math" / "orphan.png"
            orphan.parent.mkdir(parents=True)
            orphan.write_bytes(b"orphan")

            report = self.run_doctor("audit", "--data-dir", str(data_dir))

            self.assertEqual(report["status"], "attention")
            self.assertTrue(
                any(issue["code"] == "invalid_store" for issue in report["issues"])
            )
            self.assertIn("student-assets/math/orphan.png", report["orphan_assets"])


if __name__ == "__main__":
    unittest.main()
