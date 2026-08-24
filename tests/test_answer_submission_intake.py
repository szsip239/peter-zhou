from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SUBMISSION_INTAKE = ROOT / "skills" / "peter-zhou" / "scripts" / "submission_intake.py"
RAW_FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "raw_mistake.json"
)


class AnswerSubmissionIntakeTests(unittest.TestCase):
    def valid_bundle(self) -> dict:
        return {
            "schema_version": "answer_submission_bundle.v1",
            "submission_id": "submission-20260630131038",
            "submission_source": "explanation_practice_html",
            "client_status": "submitted",
            "created_at": "2026-06-30T21:10:38+08:00",
            "submitted_at": "2026-06-30T21:12:00+08:00",
            "source_artifact": {
                "artifact_kind": "explanation_page",
                "explanation_id": "explanation-math-0001",
                "wrong_question_id": "math-0001",
                "html_ref": "explanation-pages/math/explanation-math-0001/index.html",
            },
            "items": [
                {
                    "submission_item_id": "item-0001",
                    "target_kind": "inline_explanation_practice",
                    "subject": "math",
                    "linked_wrong_question_ids": ["math-0001"],
                    "question_snapshot": "已知 (2x - 3)^(x+3) - 1 = 0，求 x 的所有可能值。",
                    "grading_ref": {
                        "artifact_kind": "explanation_artifact",
                        "explanation_id": "explanation-math-0001",
                        "inline_practice_key": "inline-0001",
                    },
                    "answer_format": "text",
                    "student_answer": "x = -3, 1, 2",
                    "answered_at": "2026-06-30T21:11:00+08:00",
                },
                {
                    "submission_item_id": "item-0002",
                    "target_kind": "original_wrong_question",
                    "subject": "math",
                    "wrong_question_id": "math-0001",
                    "answer_format": "text",
                    "student_answer": "分类讨论底数为 1、-1、指数为 0",
                    "answered_at": "2026-06-30T21:11:20+08:00",
                },
            ],
        }

    def run_import(self, data_dir: Path, bundle_path: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SUBMISSION_INTAKE),
                "import",
                "--data-dir",
                str(data_dir),
                "--file",
                str(bundle_path),
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_build_grading_prompt(
        self,
        data_dir: Path,
        submission_id: str,
        output_path: Path,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SUBMISSION_INTAKE),
                "build-grading-prompt",
                "--data-dir",
                str(data_dir),
                "--submission-id",
                submission_id,
                "--output",
                str(output_path),
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_prepare_grading(
        self,
        data_dir: Path,
        submission_id: str,
        prompt_path: Path,
        preparation_path: Path,
        now: str = "2026-07-26T12:00:00+08:00",
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SUBMISSION_INTAKE),
                "prepare-grading",
                "--data-dir",
                str(data_dir),
                "--submission-id",
                submission_id,
                "--prompt-output",
                str(prompt_path),
                "--preparation-output",
                str(preparation_path),
                "--now",
                now,
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_merge_grading(
        self,
        data_dir: Path,
        submission_id: str,
        preparation_path: Path,
        agent_result_path: Path,
        output_path: Path,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SUBMISSION_INTAKE),
                "merge-grading",
                "--data-dir",
                str(data_dir),
                "--submission-id",
                submission_id,
                "--preparation",
                str(preparation_path),
                "--agent-result",
                str(agent_result_path),
                "--output",
                str(output_path),
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_apply_grading(
        self,
        data_dir: Path,
        submission_id: str,
        grading_path: Path,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SUBMISSION_INTAKE),
                "apply-grading",
                "--data-dir",
                str(data_dir),
                "--submission-id",
                submission_id,
                "--grading-result",
                str(grading_path),
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def prepare_mistake_bank(self, data_dir: Path) -> None:
        raw = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        bank = data_dir / "mistake-bank"
        bank.mkdir(parents=True)
        (bank / "math.json").write_text(json.dumps([raw]), encoding="utf-8")

    def prepare_practice_bank(self, data_dir: Path) -> None:
        practice_dir = data_dir / "practice-questions"
        practice_dir.mkdir(parents=True)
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
        (practice_dir / "math.json").write_text(json.dumps([practice]), encoding="utf-8")

    def correction_paper_bundle(self) -> dict:
        return {
            "schema_version": "answer_submission_bundle.v1",
            "submission_id": "submission-correction-20260630143000",
            "submission_source": "correction_paper_html",
            "client_status": "submitted",
            "created_at": "2026-06-30T22:30:00+08:00",
            "submitted_at": "2026-06-30T22:32:00+08:00",
            "source_artifact": {
                "artifact_kind": "correction_paper",
                "correction_paper_id": "correction-paper-0001",
                "html_ref": "correction-papers/html/correction-paper-0001/index.html",
            },
            "items": [
                {
                    "submission_item_id": "item-0001",
                    "target_kind": "original_wrong_question",
                    "subject": "math",
                    "wrong_question_id": "math-0001",
                    "answer_format": "text",
                    "student_answer": "分类讨论底数为 1、-1、指数为 0",
                    "answered_at": "2026-06-30T22:31:00+08:00",
                },
                {
                    "submission_item_id": "item-0002",
                    "target_kind": "stored_practice_question",
                    "subject": "math",
                    "practice_question_id": "practice-math-0001",
                    "answer_format": "text",
                    "student_answer": "7",
                    "answered_at": "2026-06-30T22:31:30+08:00",
                },
            ],
        }

    def test_import_downloaded_submission_bundle_writes_inbox(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            bundle = self.valid_bundle()
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")

            result = self.run_import(data_dir, bundle_path)

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["submission_id"], "submission-20260630131038")
            self.assertEqual(summary["status"], "inbox")
            inbox_path = data_dir / "answer-submissions" / "inbox" / "submission-20260630131038.json"
            self.assertEqual(summary["submission_ref"], "answer-submissions/inbox/submission-20260630131038.json")
            self.assertTrue(inbox_path.exists())
            stored = json.loads(inbox_path.read_text(encoding="utf-8"))
            self.assertEqual(stored, bundle)
            self.assertTrue((data_dir / "answer-submissions" / "processed").is_dir())
            self.assertTrue((data_dir / "answer-submissions" / "failed").is_dir())

    def test_reimport_of_processed_submission_is_idempotent_without_recreating_inbox(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            bundle = self.valid_bundle()
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            grading = {
                "schema_version": "answer_grading_result.v1",
                "submission_id": bundle["submission_id"],
                "graded_at": "2026-06-30T21:20:00+08:00",
                "items": [
                    {
                        "submission_item_id": item["submission_item_id"],
                        "is_correct": True,
                        "grading_notes": "正确。",
                        "confidence": 0.99,
                        "needs_review": False,
                    }
                    for item in bundle["items"]
                ],
            }
            grading_path = root / "grading.json"
            grading_path.write_text(json.dumps(grading), encoding="utf-8")
            applied = self.run_apply_grading(data_dir, bundle["submission_id"], grading_path)
            self.assertEqual(applied.returncode, 0, applied.stderr)

            repeated = self.run_import(data_dir, bundle_path)

            self.assertEqual(repeated.returncode, 0, repeated.stderr)
            payload = json.loads(repeated.stdout)
            self.assertEqual(payload["status"], "processed")
            self.assertTrue(payload["reused"])
            self.assertFalse(
                (data_dir / "answer-submissions" / "inbox" / f"{bundle['submission_id']}.json").exists()
            )
            conflicting = dict(bundle)
            conflicting["items"] = [dict(item) for item in bundle["items"]]
            conflicting["items"][0]["student_answer"] = "different answer"
            conflict_path = root / "conflicting-submission.json"
            conflict_path.write_text(json.dumps(conflicting), encoding="utf-8")
            rejected = self.run_import(data_dir, conflict_path)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("identity conflict", rejected.stderr)

    def test_import_rejects_inline_practice_answer_leakage(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            bundle = self.valid_bundle()
            bundle["items"][0]["expected_answer"] = "x=-3, x=1, x=2"
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")

            result = self.run_import(data_dir, bundle_path)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("expected_answer", result.stderr)
            inbox_path = data_dir / "answer-submissions" / "inbox" / "submission-20260630131038.json"
            self.assertFalse(inbox_path.exists())

    def test_build_grading_prompt_loads_submission_and_wrong_question_context(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            bundle = self.valid_bundle()
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            output_path = root / "grading-prompt.md"

            result = self.run_build_grading_prompt(data_dir, bundle["submission_id"], output_path)

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["submission_id"], bundle["submission_id"])
            self.assertEqual(summary["prompt_path"], str(output_path))
            prompt = output_path.read_text(encoding="utf-8")
            self.assertIn("Peter Zhou Answer Submission Grading Prompt", prompt)
            self.assertIn("answer_grading_result.v1", prompt)
            self.assertIn("submission-20260630131038", prompt)
            self.assertIn("inline_explanation_practice", prompt)
            self.assertIn("original_wrong_question", prompt)
            self.assertIn("math-0001", prompt)
            self.assertIn("1 + 1 = ?", prompt)
            self.assertIn("x = -3, 1, 2", prompt)
            self.assertIn("Do not update durable JSON directly", prompt)

    def test_build_grading_prompt_projects_minimal_nonduplicated_context(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            bank_path = data_dir / "mistake-bank" / "math.json"
            records = json.loads(bank_path.read_text(encoding="utf-8"))
            records[0]["student_answer"] = "历史错答不应进入新批改"
            records[0]["crop_image_ref"] = "mistake-crops/private-source.png"
            bank_path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")

            bundle = self.valid_bundle()
            bundle["items"] = [
                {
                    "submission_item_id": f"item-{index + 1:04d}",
                    "target_kind": "original_wrong_question",
                    "subject": "math",
                    "wrong_question_id": "math-0001",
                    "answer_format": "text",
                    "student_answer": f"本次答案-{index + 1}",
                    "answered_at": "2026-06-30T21:11:20+08:00",
                }
                for index in range(20)
            ]
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            output_path = root / "grading-prompt.md"

            result = self.run_build_grading_prompt(
                data_dir, bundle["submission_id"], output_path
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            prompt = output_path.read_text(encoding="utf-8")
            legacy_payload_bytes = len(
                json.dumps(bundle, ensure_ascii=False, indent=2).encode("utf-8")
            ) + 20 * len(
                json.dumps(records[0], ensure_ascii=False, indent=2).encode("utf-8")
            )
            self.assertLess(len(prompt.encode("utf-8")), legacy_payload_bytes * 0.5)
            self.assertEqual(prompt.count("本次答案-1\""), 1)
            self.assertIn("original_question", prompt)
            self.assertIn("correct_answer", prompt)
            self.assertIn("solution_outline", prompt)
            self.assertNotIn("历史错答不应进入新批改", prompt)
            self.assertNotIn("mistake-crops/private-source.png", prompt)
            self.assertNotIn('"correction"', prompt)
            self.assertNotIn("original_attempts", prompt)

    def test_prepare_grading_autogrades_exact_database_answer_and_prompts_only_unresolved(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            self.prepare_practice_bank(data_dir)
            bundle = self.correction_paper_bundle()
            bundle["submission_source"] = "correction_paper_scan"
            bundle["source_artifact"]["returned_file_ref"] = "/tmp/returned-paper.pdf"
            bundle["items"][0]["student_answer"] = "还需要核实"
            bundle["items"][1]["student_answer"] = " ７ "
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            prompt_path = root / "grading-prompt.md"
            preparation_path = root / "grading-preparation.json"

            prepared = self.run_prepare_grading(
                data_dir,
                bundle["submission_id"],
                prompt_path,
                preparation_path,
            )

            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            summary = json.loads(prepared.stdout)
            self.assertTrue(summary["requires_agent"])
            self.assertEqual(summary["deterministic_correct_count"], 1)
            self.assertEqual(summary["unresolved_item_ids"], ["item-0001"])
            preparation = json.loads(preparation_path.read_text(encoding="utf-8"))
            self.assertEqual(
                preparation["deterministic_items"][0]["grading_source"],
                "script_exact_match",
            )
            prompt = prompt_path.read_text(encoding="utf-8")
            self.assertIn('"submission_item_id": "item-0001"', prompt)
            self.assertNotIn('"submission_item_id": "item-0002"', prompt)
            self.assertNotIn('"expected_answer": "7"', prompt)
            self.assertIn(
                "do not OCR, reopen, or re-derive the issued paper",
                prompt,
            )
            self.assertIn(
                "answer-extraction step already",
                prompt,
            )
            self.assertIn(
                "archived grading target itself is incomplete",
                prompt,
            )

    def test_inline_explanation_practice_uses_rendered_position_key_and_awards_mastery(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            explanation_dir = data_dir / "explanations"
            explanation_dir.mkdir()
            (explanation_dir / "math.json").write_text(
                json.dumps(
                    [
                        {
                            "explanation_id": "explanation-math-0001",
                            "wrong_question_id": "math-0001",
                            "summary": "理解数量合并。",
                            "transfer_practice_questions": [
                                {
                                    "question": "计算 2 + 1。",
                                    "expected_answer": "3",
                                    "solution_notes": "两个单位再加一个单位。",
                                    "difficulty_tier": "near_transfer",
                                }
                            ],
                            "interactive_checks": [],
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            bundle = self.valid_bundle()
            bundle["items"] = [bundle["items"][0]]
            bundle["items"][0].update(
                {
                    "question_snapshot": "计算 2 + 1。",
                    "student_answer": "3",
                }
            )
            bundle["items"][0]["grading_ref"]["inline_practice_key"] = "transfer-0001"
            bundle_path = root / "submission.json"
            bundle_path.write_text(
                json.dumps(bundle, ensure_ascii=False),
                encoding="utf-8",
            )
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            preparation_path = root / "grading-preparation.json"

            prepared = self.run_prepare_grading(
                data_dir,
                bundle["submission_id"],
                root / "grading-prompt.md",
                preparation_path,
            )

            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            prepared_summary = json.loads(prepared.stdout)
            self.assertFalse(prepared_summary["requires_agent"])
            self.assertEqual(prepared_summary["deterministic_correct_count"], 1)
            preparation = json.loads(preparation_path.read_text(encoding="utf-8"))
            grading_path = root / "grading-result.json"
            grading_path.write_text(
                json.dumps(
                    {
                        "schema_version": "answer_grading_result.v1",
                        "submission_id": bundle["submission_id"],
                        "graded_at": "2026-07-26T12:01:00+08:00",
                        "items": preparation["deterministic_items"],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            applied = self.run_apply_grading(
                data_dir,
                bundle["submission_id"],
                grading_path,
            )

            self.assertEqual(applied.returncode, 0, applied.stderr)
            applied_summary = json.loads(applied.stdout)
            mastery_change = applied_summary["grading_summary"]["items"][0][
                "mastery_changes"
            ][0]
            self.assertEqual(mastery_change["points_awarded"], 1.0)
            record = json.loads(
                (data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8")
            )[0]
            self.assertEqual(record["correction"]["similar_practice_count"], 1)
            self.assertEqual(record["correction"]["similar_correct_count"], 1)

    def test_prepare_grading_autogrades_short_answer_with_terminal_period_difference(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            self.prepare_practice_bank(data_dir)
            practice_path = data_dir / "practice-questions" / "math.json"
            practice = json.loads(practice_path.read_text(encoding="utf-8"))
            practice[0]["expected_answer"] = "Three times."
            practice_path.write_text(
                json.dumps(practice, ensure_ascii=False),
                encoding="utf-8",
            )
            bundle = self.correction_paper_bundle()
            bundle["items"] = [bundle["items"][1]]
            bundle["items"][0]["student_answer"] = "three times"
            bundle_path = root / "submission.json"
            bundle_path.write_text(
                json.dumps(bundle, ensure_ascii=False),
                encoding="utf-8",
            )
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            prompt_path = root / "grading-prompt.md"
            preparation_path = root / "grading-preparation.json"

            prepared = self.run_prepare_grading(
                data_dir,
                bundle["submission_id"],
                prompt_path,
                preparation_path,
            )

            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            summary = json.loads(prepared.stdout)
            self.assertFalse(summary["requires_agent"])
            self.assertEqual(summary["deterministic_correct_count"], 1)
            preparation = json.loads(preparation_path.read_text(encoding="utf-8"))
            self.assertEqual(
                preparation["deterministic_items"][0]["grading_source"],
                "script_short_answer_match",
            )

    def test_prepare_grading_autogrades_equivalent_decimal_and_fraction(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            self.prepare_practice_bank(data_dir)
            practice_path = data_dir / "practice-questions" / "math.json"
            practice = json.loads(practice_path.read_text(encoding="utf-8"))
            practice[0]["expected_answer"] = "13/2"
            practice_path.write_text(
                json.dumps(practice, ensure_ascii=False),
                encoding="utf-8",
            )
            bundle = self.correction_paper_bundle()
            bundle["items"] = [bundle["items"][1]]
            bundle["items"][0]["student_answer"] = "6.5"
            bundle_path = root / "submission.json"
            bundle_path.write_text(
                json.dumps(bundle, ensure_ascii=False),
                encoding="utf-8",
            )
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            prompt_path = root / "grading-prompt.md"
            preparation_path = root / "grading-preparation.json"

            prepared = self.run_prepare_grading(
                data_dir,
                bundle["submission_id"],
                prompt_path,
                preparation_path,
            )

            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            summary = json.loads(prepared.stdout)
            self.assertFalse(summary["requires_agent"])
            self.assertEqual(summary["deterministic_correct_count"], 1)
            preparation = json.loads(preparation_path.read_text(encoding="utf-8"))
            self.assertEqual(
                preparation["deterministic_items"][0]["grading_source"],
                "script_numeric_equivalence",
            )

    def test_prepare_grading_keeps_nonliteral_numeric_answers_for_agent_review(self):
        cases = (
            ("0.5", "50%"),
            ("0.5千克", "1/2千克"),
            ("x=0.5", "x=1/2"),
        )
        for expected_answer, student_answer in cases:
            with self.subTest(
                expected_answer=expected_answer,
                student_answer=student_answer,
            ), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                data_dir = root / "data"
                self.prepare_mistake_bank(data_dir)
                self.prepare_practice_bank(data_dir)
                practice_path = data_dir / "practice-questions" / "math.json"
                practice = json.loads(practice_path.read_text(encoding="utf-8"))
                practice[0]["expected_answer"] = expected_answer
                practice_path.write_text(
                    json.dumps(practice, ensure_ascii=False),
                    encoding="utf-8",
                )
                bundle = self.correction_paper_bundle()
                bundle["items"] = [bundle["items"][1]]
                bundle["items"][0]["student_answer"] = student_answer
                bundle_path = root / "submission.json"
                bundle_path.write_text(
                    json.dumps(bundle, ensure_ascii=False),
                    encoding="utf-8",
                )
                imported = self.run_import(data_dir, bundle_path)
                self.assertEqual(imported.returncode, 0, imported.stderr)

                prepared = self.run_prepare_grading(
                    data_dir,
                    bundle["submission_id"],
                    root / "grading-prompt.md",
                    root / "grading-preparation.json",
                )

                self.assertEqual(prepared.returncode, 0, prepared.stderr)
                summary = json.loads(prepared.stdout)
                self.assertTrue(summary["requires_agent"])
                self.assertEqual(summary["deterministic_correct_count"], 0)
                self.assertEqual(summary["unresolved_item_ids"], ["item-0002"])

    def test_merge_grading_combines_script_correct_item_with_agent_unresolved_item(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            self.prepare_practice_bank(data_dir)
            bundle = self.correction_paper_bundle()
            bundle["items"][0]["student_answer"] = "1"
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            prompt_path = root / "grading-prompt.md"
            preparation_path = root / "grading-preparation.json"
            prepared = self.run_prepare_grading(
                data_dir,
                bundle["submission_id"],
                prompt_path,
                preparation_path,
            )
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            agent_result_path = root / "agent-grading.json"
            agent_result_path.write_text(
                json.dumps(
                    {
                        "schema_version": "answer_grading_result.v1",
                        "submission_id": bundle["submission_id"],
                        "graded_at": "2026-07-26T12:01:00+08:00",
                        "items": [
                            {
                                "submission_item_id": "item-0001",
                                "is_correct": False,
                                "grading_notes": "与标准答案不一致，已复核为错误。",
                                "confidence": 0.99,
                                "needs_review": False,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            merged_path = root / "merged-grading.json"

            merged = self.run_merge_grading(
                data_dir,
                bundle["submission_id"],
                preparation_path,
                agent_result_path,
                merged_path,
            )

            self.assertEqual(merged.returncode, 0, merged.stderr)
            result = json.loads(merged_path.read_text(encoding="utf-8"))
            self.assertEqual(
                [item["submission_item_id"] for item in result["items"]],
                ["item-0001", "item-0002"],
            )
            self.assertFalse(result["items"][0]["is_correct"])
            self.assertTrue(result["items"][1]["is_correct"])
            self.assertEqual(result["items"][1]["grading_source"], "script_exact_match")

    def test_apply_grading_updates_original_and_inline_practice_counters(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            bundle = self.valid_bundle()
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            grading = {
                "schema_version": "answer_grading_result.v1",
                "submission_id": bundle["submission_id"],
                "graded_at": "2026-06-30T21:20:00+08:00",
                "items": [
                    {
                        "submission_item_id": "item-0001",
                        "is_correct": True,
                        "grading_notes": "分类讨论完整。",
                        "confidence": 0.94,
                        "needs_review": False,
                    },
                    {
                        "submission_item_id": "item-0002",
                        "is_correct": True,
                        "grading_notes": "原题重做正确。",
                        "confidence": 0.91,
                        "needs_review": False,
                    },
                ],
            }
            grading_path = root / "grading-result.json"
            grading_path.write_text(json.dumps(grading), encoding="utf-8")

            result = self.run_apply_grading(data_dir, bundle["submission_id"], grading_path)

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["submission_id"], bundle["submission_id"])
            self.assertEqual(summary["status"], "processed")
            mistake_bank = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            record = mistake_bank[0]
            self.assertEqual(record["correction"]["original_attempt_count"], 1)
            self.assertEqual(record["correction"]["original_correct_count"], 1)
            self.assertEqual(record["correction"]["similar_practice_count"], 1)
            self.assertEqual(record["correction"]["similar_correct_count"], 1)
            self.assertEqual(len(record["original_attempts"]), 1)
            self.assertEqual(record["original_attempts"][0]["student_answer"], "分类讨论底数为 1、-1、指数为 0")
            inbox_path = data_dir / "answer-submissions" / "inbox" / f"{bundle['submission_id']}.json"
            processed_path = data_dir / "answer-submissions" / "processed" / f"{bundle['submission_id']}.json"
            self.assertFalse(inbox_path.exists())
            self.assertTrue(processed_path.exists())
            processed = json.loads(processed_path.read_text(encoding="utf-8"))
            self.assertEqual(processed["schema_version"], "answer_submission_processed.v1")
            self.assertEqual(processed["submission"], bundle)

    def test_wrong_original_redo_returns_script_owned_repeat_correction_summary(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            bank_path = data_dir / "mistake-bank" / "math.json"
            records = json.loads(bank_path.read_text(encoding="utf-8"))
            records[0]["correction"]["original_attempt_count"] = 1
            records[0]["correction"]["original_correct_count"] = 1
            records[0]["correction"]["last_attempt_at"] = "2026-06-29T20:00:00+08:00"
            records[0]["original_attempts"] = [
                {
                    "attempt_id": "attempt-0001",
                    "subject": "math",
                    "parent_kind": "wrong-question",
                    "parent_id": "math-0001",
                    "answered_at": "2026-06-29T20:00:00+08:00",
                    "student_answer": "2",
                    "is_correct": True,
                    "evidence_ref": "answer-submission:prior#item-0001",
                }
            ]
            bank_path.write_text(json.dumps(records), encoding="utf-8")

            bundle = self.valid_bundle()
            bundle["items"] = [bundle["items"][1]]
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            grading = {
                "schema_version": "answer_grading_result.v1",
                "submission_id": bundle["submission_id"],
                "graded_at": "2026-06-30T21:20:00+08:00",
                "items": [
                    {
                        "submission_item_id": "item-0002",
                        "is_correct": False,
                        "grading_notes": "分类遗漏，答案不完整。",
                        "confidence": 0.98,
                        "needs_review": False,
                    }
                ],
            }
            grading_path = root / "grading-result.json"
            grading_path.write_text(json.dumps(grading), encoding="utf-8")

            result = self.run_apply_grading(data_dir, bundle["submission_id"], grading_path)

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["grading_summary"]["correct_count"], 0)
            self.assertEqual(summary["grading_summary"]["incorrect_count"], 1)
            change = summary["grading_summary"]["items"][0]["mastery_changes"][0]
            self.assertEqual(change["before"], 1.0)
            self.assertEqual(change["after"], 1.0)
            self.assertEqual(change["points_awarded"], 0.0)
            self.assertFalse(change["currently_mastered"])
            self.assertTrue(change["needs_repeat_correction"])

            updated = json.loads(bank_path.read_text(encoding="utf-8"))[0]
            self.assertEqual(updated["correction"]["original_attempt_count"], 2)
            self.assertEqual(updated["correction"]["original_correct_count"], 1)
            self.assertEqual(updated["original_attempts"][-1]["is_correct"], False)

    def test_grades_inline_knowledge_practice_and_updates_linked_mistake_mastery(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            module_dir = data_dir / "knowledge-modules" / "math" / "topic-cca14c282801"
            module_dir.mkdir(parents=True)
            context_path = module_dir / "context.json"
            context_path.write_text(
                json.dumps(
                    {
                        "module_id": "knowledge-module-math-topic-cca14c282801",
                        "knowledge_practice_selection": {
                            "grading_key": [
                                {
                                    "task_id": "inline-002",
                                    "expected_answer": "x^2+12x+36",
                                    "solution_notes": "使用完全平方公式并保留交叉项。",
                                    "source_exercise_ref": "k12.math_8a_rjb_ch14_s2_t125",
                                }
                            ]
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            bundle = {
                "schema_version": "answer_submission_bundle.v1",
                "submission_id": "submission-20260711153000",
                "submission_source": "knowledge_module_html",
                "client_status": "submitted",
                "created_at": "2026-07-11T15:30:00+08:00",
                "submitted_at": "2026-07-11T15:31:00+08:00",
                "source_artifact": {
                    "artifact_kind": "knowledge_module",
                    "module_id": "knowledge-module-math-topic-cca14c282801",
                    "context_ref": "knowledge-modules/math/topic-cca14c282801/context.json",
                    "html_ref": "knowledge-modules/math/topic-cca14c282801/courseware.html",
                },
                "items": [
                    {
                        "submission_item_id": "item-0001",
                        "target_kind": "inline_knowledge_practice",
                        "subject": "math",
                        "linked_wrong_question_ids": ["math-0001"],
                        "question_snapshot": "计算 (x+6)^2。",
                        "grading_ref": {
                            "artifact_kind": "knowledge_module",
                            "module_id": "knowledge-module-math-topic-cca14c282801",
                            "context_ref": "knowledge-modules/math/topic-cca14c282801/context.json",
                            "inline_practice_key": "inline-002",
                            "source_exercise_ref": "k12.math_8a_rjb_ch14_s2_t125",
                        },
                        "answer_format": "text",
                        "student_answer": "x^2+12x+36",
                        "answered_at": "2026-07-11T15:31:00+08:00",
                    }
                ],
            }
            bundle_path = root / "knowledge-submission.json"
            bundle_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")

            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            prompt_path = root / "grading-prompt.md"
            prompt_result = self.run_build_grading_prompt(
                data_dir, bundle["submission_id"], prompt_path
            )
            self.assertEqual(prompt_result.returncode, 0, prompt_result.stderr)
            prompt = prompt_path.read_text(encoding="utf-8")
            self.assertIn("inline_knowledge_practice", prompt)
            self.assertIn("x^2+12x+36", prompt)
            self.assertIn("k12.math_8a_rjb_ch14_s2_t125", prompt)

            grading_path = root / "grading-result.json"
            grading_path.write_text(
                json.dumps(
                    {
                        "schema_version": "answer_grading_result.v1",
                        "submission_id": bundle["submission_id"],
                        "graded_at": "2026-07-11T15:32:00+08:00",
                        "items": [
                            {
                                "submission_item_id": "item-0001",
                                "is_correct": True,
                                "grading_notes": "展开正确。",
                                "confidence": 0.98,
                                "needs_review": False,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            applied = self.run_apply_grading(
                data_dir, bundle["submission_id"], grading_path
            )

            self.assertEqual(applied.returncode, 0, applied.stderr)
            bank = json.loads(
                (data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8")
            )
            self.assertEqual(bank[0]["correction"]["similar_practice_count"], 1)
            self.assertEqual(bank[0]["correction"]["similar_correct_count"], 1)

    def test_apply_grading_updates_electronic_correction_paper_original_and_stored_practice(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            self.prepare_practice_bank(data_dir)
            bundle = self.correction_paper_bundle()
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            grading = {
                "schema_version": "answer_grading_result.v1",
                "submission_id": bundle["submission_id"],
                "graded_at": "2026-06-30T22:40:00+08:00",
                "items": [
                    {
                        "submission_item_id": "item-0001",
                        "is_correct": True,
                        "grading_notes": "原题重做正确。",
                        "confidence": 0.95,
                        "needs_review": False,
                    },
                    {
                        "submission_item_id": "item-0002",
                        "is_correct": True,
                        "grading_notes": "举一反三正确。",
                        "confidence": 0.96,
                        "needs_review": False,
                    },
                ],
            }
            grading_path = root / "grading-result.json"
            grading_path.write_text(json.dumps(grading), encoding="utf-8")

            result = self.run_apply_grading(data_dir, bundle["submission_id"], grading_path)

            self.assertEqual(result.returncode, 0, result.stderr)
            mistake_bank = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            record = mistake_bank[0]
            self.assertEqual(record["correction"]["original_attempt_count"], 1)
            self.assertEqual(record["correction"]["original_correct_count"], 1)
            self.assertEqual(record["correction"]["similar_practice_count"], 1)
            self.assertEqual(record["correction"]["similar_correct_count"], 1)
            practice_bank = json.loads((data_dir / "practice-questions" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(len(practice_bank[0]["answer_attempts"]), 1)
            self.assertEqual(practice_bank[0]["answer_attempts"][0]["student_answer"], "7")
            processed_path = data_dir / "answer-submissions" / "processed" / f"{bundle['submission_id']}.json"
            self.assertTrue(processed_path.exists())
            processed = json.loads(processed_path.read_text(encoding="utf-8"))
            self.assertEqual(processed["grading_result"], grading)

    def test_apply_grading_is_idempotent_when_processed_submission_is_replayed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            bundle = self.valid_bundle()
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            grading = {
                "schema_version": "answer_grading_result.v1",
                "submission_id": bundle["submission_id"],
                "graded_at": "2026-06-30T21:20:00+08:00",
                "items": [
                    {
                        "submission_item_id": item["submission_item_id"],
                        "is_correct": True,
                        "grading_notes": "正确。",
                        "confidence": 0.99,
                        "needs_review": False,
                    }
                    for item in bundle["items"]
                ],
            }
            grading_path = root / "grading.json"
            grading_path.write_text(json.dumps(grading), encoding="utf-8")

            first = self.run_apply_grading(data_dir, bundle["submission_id"], grading_path)
            duplicate_inbox = (
                data_dir
                / "answer-submissions"
                / "inbox"
                / f"{bundle['submission_id']}.json"
            )
            duplicate_inbox.write_text(json.dumps(bundle), encoding="utf-8")
            second = self.run_apply_grading(data_dir, bundle["submission_id"], grading_path)

            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertTrue(json.loads(second.stdout)["reused"])
            self.assertFalse(duplicate_inbox.exists())
            bank = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(bank[0]["correction"]["original_attempt_count"], 1)
            self.assertEqual(bank[0]["correction"]["similar_practice_count"], 1)

    def test_apply_grading_recovers_after_side_effects_without_processed_marker(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            bundle = self.valid_bundle()
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            grading = {
                "schema_version": "answer_grading_result.v1",
                "submission_id": bundle["submission_id"],
                "graded_at": "2026-06-30T21:20:00+08:00",
                "items": [
                    {
                        "submission_item_id": item["submission_item_id"],
                        "is_correct": True,
                        "grading_notes": "正确。",
                        "confidence": 0.99,
                        "needs_review": False,
                    }
                    for item in bundle["items"]
                ],
            }
            grading_path = root / "grading.json"
            grading_path.write_text(json.dumps(grading), encoding="utf-8")
            first = self.run_apply_grading(data_dir, bundle["submission_id"], grading_path)
            self.assertEqual(first.returncode, 0, first.stderr)
            processed = (
                data_dir
                / "answer-submissions"
                / "processed"
                / f"{bundle['submission_id']}.json"
            )
            processed.unlink()
            inbox = (
                data_dir
                / "answer-submissions"
                / "inbox"
                / f"{bundle['submission_id']}.json"
            )
            inbox.write_text(json.dumps(bundle), encoding="utf-8")

            replayed = self.run_apply_grading(
                data_dir,
                bundle["submission_id"],
                grading_path,
            )

            self.assertEqual(replayed.returncode, 0, replayed.stderr)
            bank = json.loads(
                (data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8")
            )
            self.assertEqual(bank[0]["correction"]["original_attempt_count"], 1)
            self.assertEqual(bank[0]["correction"]["similar_practice_count"], 1)
            self.assertTrue(processed.is_file())
            self.assertFalse(inbox.exists())

    def test_agent_chat_inline_practice_uses_hidden_workflow_grading_context(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            workflow_id = "workflow-agent-chat-review-abcdef123456"
            context_ref = f"workflows/{workflow_id}/agent-chat-grading.json"
            context_path = data_dir / context_ref
            context_path.parent.mkdir(parents=True)
            context_path.write_text(
                json.dumps(
                    {
                        "schema_version": "agent_chat_grading_context.v1",
                        "workflow_id": workflow_id,
                        "tasks": [
                            {
                                "task_id": "task-0002",
                                "expected_answer": "7",
                                "solution_notes": "3+4=7",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            bundle = {
                "schema_version": "answer_submission_bundle.v1",
                "submission_id": "submission-agent-chat-20260716093000",
                "submission_source": "agent_chat_review",
                "client_status": "submitted",
                "created_at": "2026-07-16T09:30:00+08:00",
                "submitted_at": "2026-07-16T09:30:10+08:00",
                "source_artifact": {
                    "artifact_kind": "agent_chat_review",
                    "workflow_id": workflow_id,
                },
                "items": [
                    {
                        "submission_item_id": "item-0001",
                        "target_kind": "inline_agent_chat_practice",
                        "subject": "math",
                        "linked_wrong_question_ids": ["math-0001"],
                        "question_snapshot": "计算 3+4。",
                        "grading_ref": {
                            "artifact_kind": "agent_chat_review",
                            "workflow_id": workflow_id,
                            "task_id": "task-0002",
                            "context_ref": context_ref,
                        },
                        "answer_format": "text",
                        "student_answer": "7",
                        "answered_at": "2026-07-16T09:30:10+08:00",
                    }
                ],
            }
            bundle_path = root / "agent-chat.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")

            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)
            prompt_path = root / "grading.md"
            prompt_result = self.run_build_grading_prompt(
                data_dir, bundle["submission_id"], prompt_path
            )

            self.assertEqual(prompt_result.returncode, 0, prompt_result.stderr)
            prompt = prompt_path.read_text(encoding="utf-8")
            self.assertIn("inline_agent_chat_practice", prompt)
            self.assertIn('"expected_answer": "7"', prompt)
            self.assertIn("agent_chat_review", prompt)

    def test_normalizes_returned_scan_candidate_into_submission_bundle(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            returned = root / "returned.pdf"
            returned.write_bytes(b"%PDF-1.4\n")
            candidate = {
                "schema_version": "returned_scan_answers.v1",
                "correction_paper_id": "correction-paper-0001",
                "items": [
                    {
                        "submission_item_id": "item-0001",
                        "target_kind": "original_wrong_question",
                        "subject": "math",
                        "wrong_question_id": "math-0001",
                        "student_answer": "2",
                        "answered_at": "2026-07-16T10:00:00+08:00",
                        "extraction_confidence": 0.96,
                        "needs_review": False,
                    }
                ],
                "unanswered_item_reviews": [
                    {
                        "question_number": "2",
                        "subject": "math",
                        "wrong_question_id": "math-0002",
                        "question_status": "defective",
                        "issue_types": ["diagram_label_mismatch"],
                        "review_notes": "题干中的线段标记与配图位置不一致。",
                        "confidence": 0.98,
                    }
                ],
            }
            candidate_path = root / "scan-candidate.json"
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
            output = root / "normalized.json"

            result = subprocess.run(
                [
                    sys.executable,
                    str(SUBMISSION_INTAKE),
                    "normalize-scan",
                    "--data-dir",
                    str(data_dir),
                    "--candidate",
                    str(candidate_path),
                    "--returned-file",
                    str(returned),
                    "--output",
                    str(output),
                    "--now",
                    "2026-07-16T10:01:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            bundle = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(bundle["submission_source"], "correction_paper_scan")
            self.assertEqual(bundle["source_artifact"]["correction_paper_id"], "correction-paper-0001")
            self.assertEqual(bundle["items"][0]["extraction_confidence"], 0.96)
            summary = json.loads(result.stdout)
            self.assertEqual(
                summary["unanswered_item_reviews"][0]["question_status"],
                "defective",
            )

    def test_returned_scan_rejects_blank_answers_instead_of_counting_them_as_attempts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            returned = root / "returned.pdf"
            returned.write_bytes(b"%PDF-1.4\n")
            candidate = {
                "schema_version": "returned_scan_answers.v1",
                "correction_paper_id": "correction-paper-0001",
                "items": [
                    {
                        "submission_item_id": "item-0001",
                        "target_kind": "original_wrong_question",
                        "subject": "math",
                        "wrong_question_id": "math-0001",
                        "student_answer": "",
                        "answered_at": "2026-07-16T10:00:00+08:00",
                        "extraction_confidence": 0.99,
                        "needs_review": False,
                    }
                ],
            }
            candidate_path = root / "scan-candidate.json"
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
            output = root / "normalized.json"

            result = subprocess.run(
                [
                    sys.executable,
                    str(SUBMISSION_INTAKE),
                    "normalize-scan",
                    "--data-dir",
                    str(data_dir),
                    "--candidate",
                    str(candidate_path),
                    "--returned-file",
                    str(returned),
                    "--output",
                    str(output),
                    "--now",
                    "2026-07-16T10:01:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("blank answers must be omitted", result.stderr)
            self.assertFalse(output.exists())

    def test_returned_scan_requires_visible_mark_review_for_unanswered_mark_dependent_item(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            bank = data_dir / "mistake-bank"
            bank.mkdir(parents=True)
            math_record = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
            math_record["text_marks"] = []
            chinese_record = dict(math_record)
            chinese_record.update(
                {
                    "wrong_question_id": "chinese-0003",
                    "subject": "chinese",
                    "question_number": "8",
                    "context_text": "任城威王彰，字子文。少善射御，膂力过人。",
                    "original_question": "解释下列加点字：少善射御",
                    "formula_latex": [],
                    "student_answer": "善长",
                    "correct_answer": "擅长",
                    "knowledge_tags": [
                        {
                            "tag": "文言实词",
                            "subject": "chinese",
                            "confidence": 0.9,
                        }
                    ],
                    "text_marks": [
                        {
                            "field": "original_question",
                            "text": "善",
                            "occurrence": 1,
                            "style": "dot",
                        }
                    ],
                }
            )
            (bank / "math.json").write_text(
                json.dumps([math_record]), encoding="utf-8"
            )
            (bank / "chinese.json").write_text(
                json.dumps([chinese_record]), encoding="utf-8"
            )
            paper_dir = data_dir / "correction-papers"
            paper_dir.mkdir()
            (paper_dir / "index.json").write_text(
                json.dumps(
                    [
                        {
                            "correction_paper_id": "correction-paper-0008",
                            "generated_at": "2026-07-26T22:10:10+08:00",
                            "status": "generated",
                            "source_wrong_question_ids": [
                                "math-0001",
                                "chinese-0003",
                            ],
                            "practice_question_ids": [],
                            "output_pdf_ref": "correction-papers/files/correction-paper-0008.pdf",
                            "contains_answers": False,
                            "answer_attempts": [],
                        }
                    ]
                ),
                encoding="utf-8",
            )
            returned = root / "returned.pdf"
            returned.write_bytes(b"%PDF-1.4\n")
            candidate = {
                "schema_version": "returned_scan_answers.v1",
                "correction_paper_id": "correction-paper-0008",
                "items": [
                    {
                        "submission_item_id": "item-0001",
                        "target_kind": "original_wrong_question",
                        "subject": "math",
                        "wrong_question_id": "math-0001",
                        "student_answer": "2",
                        "answered_at": "2026-07-30T07:30:00+08:00",
                        "extraction_confidence": 0.99,
                        "needs_review": False,
                    }
                ],
                "unanswered_item_reviews": [],
            }
            candidate_path = root / "scan-candidate.json"
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
            output = root / "normalized.json"

            result = subprocess.run(
                [
                    sys.executable,
                    str(SUBMISSION_INTAKE),
                    "normalize-scan",
                    "--data-dir",
                    str(data_dir),
                    "--candidate",
                    str(candidate_path),
                    "--returned-file",
                    str(returned),
                    "--output",
                    str(output),
                    "--now",
                    "2026-07-30T07:31:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn(
                "unanswered mark-dependent item chinese-0003 requires text_mark_checks",
                result.stderr,
            )

            mark_check = {
                "field": "original_question",
                "text": "善",
                "occurrence": 1,
                "style": "dot",
                "visibility": "missing",
            }
            candidate["unanswered_item_reviews"] = [
                {
                    "question_number": "8",
                    "subject": "chinese",
                    "wrong_question_id": "chinese-0003",
                    "question_status": "answerable",
                    "issue_types": [],
                    "review_notes": "未显示加点，但仍判断可答。",
                    "confidence": 0.98,
                    "text_mark_checks": [mark_check],
                }
            ]
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
            contradictory = subprocess.run(
                [
                    sys.executable,
                    str(SUBMISSION_INTAKE),
                    "normalize-scan",
                    "--data-dir",
                    str(data_dir),
                    "--candidate",
                    str(candidate_path),
                    "--returned-file",
                    str(returned),
                    "--output",
                    str(output),
                    "--now",
                    "2026-07-30T07:31:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(contradictory.returncode, 0)
            self.assertIn(
                "must be defective with issue_type missing_text_marks",
                contradictory.stderr,
            )

            candidate["unanswered_item_reviews"][0].update(
                {
                    "question_status": "defective",
                    "issue_types": ["missing_text_marks"],
                }
            )
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
            accepted = subprocess.run(
                [
                    sys.executable,
                    str(SUBMISSION_INTAKE),
                    "normalize-scan",
                    "--data-dir",
                    str(data_dir),
                    "--candidate",
                    str(candidate_path),
                    "--returned-file",
                    str(returned),
                    "--output",
                    str(output),
                    "--now",
                    "2026-07-30T07:31:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            self.assertTrue(output.exists())

    def test_routes_agent_classified_returned_correction_paper_away_from_recognition(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            classification = root / "classification.json"
            classification.write_text(
                json.dumps(
                    {
                        "schema_version": "source_route_result.v1",
                        "document_kind": "peter_zhou_correction_paper",
                        "correction_paper_id": "correction-paper-0001",
                        "confidence": 0.97,
                        "needs_review": False,
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(SUBMISSION_INTAKE),
                    "route-source",
                    "--classification",
                    str(classification),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            route = json.loads(result.stdout)
            self.assertEqual(route["route"], "answer_grading")
            self.assertEqual(route["submission_source"], "correction_paper_scan")

    def test_mark_failed_preserves_original_submission_and_retry_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            self.prepare_mistake_bank(data_dir)
            bundle = self.correction_paper_bundle()
            bundle_path = root / "submission.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            imported = self.run_import(data_dir, bundle_path)
            self.assertEqual(imported.returncode, 0, imported.stderr)

            result = subprocess.run(
                [
                    sys.executable,
                    str(SUBMISSION_INTAKE),
                    "mark-failed",
                    "--data-dir",
                    str(data_dir),
                    "--submission-id",
                    bundle["submission_id"],
                    "--error-code",
                    "grading_context_missing",
                    "--message",
                    "缺少批改上下文",
                    "--retryable",
                    "true",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            failed = json.loads(
                (
                    data_dir
                    / "answer-submissions"
                    / "failed"
                    / f"{bundle['submission_id']}.json"
                ).read_text(encoding="utf-8")
            )
            self.assertEqual(failed["submission"], bundle)
            self.assertTrue(failed["error"]["retryable"])
            self.assertFalse(
                (
                    data_dir
                    / "answer-submissions"
                    / "inbox"
                    / f"{bundle['submission_id']}.json"
                ).exists()
            )


if __name__ == "__main__":
    unittest.main()
