from __future__ import annotations

from pathlib import Path
import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "skills" / "peter-zhou" / "scripts" / "workflow.py"
RAW_FIXTURE = (
    ROOT / "skills" / "peter-zhou" / "references" / "fixtures" / "valid" / "raw_mistake.json"
)
RECOGNITION_FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "recognition_result.json"
)
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII="
)


class WorkflowTests(unittest.TestCase):
    def run_workflow(
        self, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        process_env = os.environ.copy()
        process_env["PETER_ZHOU_CONFIG"] = str(
            ROOT / ".test-runtime-config-not-present.json"
        )
        if env:
            process_env.update(env)
        return subprocess.run(
            [sys.executable, str(WORKFLOW), *args, "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            env=process_env,
        )

    def prepare_recognition(self, root: Path) -> tuple[Path, Path]:
        data_dir = root / "data"
        data_dir.mkdir()
        page = root / "page-001.png"
        manifest = {
            "paper_id": "2026620-152551",
            "source_file_name": "IMG_2026620_152551.pdf",
            "source_path": str(root / "IMG_2026620_152551.pdf"),
            "source_type": "pdf",
            "paper_name": "",
            "paper_date": "2026-06-20",
            "subject": "unknown",
            "status": "pending",
            "pages": [
                {
                    "page_number": 1,
                    "image_path": str(page),
                    "image_ref": "rendered-pages/2026620-152551/page-001.png",
                }
            ],
            "manifest_path": str(root / "source-manifest.json"),
        }
        manifest_path = root / "source-manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        source = {
            "file_name": "IMG_2026620_152551.pdf",
            "paper_id": "2026620-152551",
            "status": "new",
            "paper_name": "",
            "paper_date": "2026-06-20",
            "subject": "unknown",
            "processed_at": None,
            "confirmed_at": None,
            "retry_count": 0,
        }
        (data_dir / "source-documents.json").write_text(json.dumps([source]), encoding="utf-8")
        return data_dir, manifest_path

    def prepare_recognition_batch(
        self, root: Path
    ) -> tuple[Path, list[Path], list[Path]]:
        data_dir = root / "data"
        data_dir.mkdir()
        manifest_paths = []
        result_paths = []
        source_documents = []
        for index in range(1, 4):
            paper_id = f"batch-paper-{index:04d}"
            source_file_name = f"batch-paper-{index:04d}.pdf"
            page_path = root / f"{paper_id}-page-001.png"
            page_path.write_bytes(PNG_1X1)
            manifest_path = root / f"{paper_id}-manifest.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "paper_id": paper_id,
                        "source_file_name": source_file_name,
                        "source_path": str(root / source_file_name),
                        "source_type": "pdf",
                        "paper_name": "",
                        "paper_date": "2026-07-24",
                        "subject": "unknown",
                        "status": "pending",
                        "pages": [
                            {
                                "page_number": 1,
                                "image_path": str(page_path),
                                "image_ref": f"rendered-pages/{paper_id}/page-001.png",
                            }
                        ],
                        "manifest_path": str(manifest_path),
                    }
                ),
                encoding="utf-8",
            )
            result = json.loads(RECOGNITION_FIXTURE.read_text(encoding="utf-8"))
            result["paper_id"] = paper_id
            result["source_file_name"] = source_file_name
            result["wrong_questions"][0]["original_question"] = f"{index} + 1 = ?"
            result_path = root / f"{paper_id}-recognition.json"
            result_path.write_text(json.dumps(result), encoding="utf-8")
            manifest_paths.append(manifest_path)
            result_paths.append(result_path)
            source_documents.append(
                {
                    "file_name": source_file_name,
                    "paper_id": paper_id,
                    "status": "new",
                    "paper_name": "",
                    "paper_date": "2026-07-24",
                    "subject": "unknown",
                    "processed_at": None,
                    "confirmed_at": None,
                    "retry_count": 0,
                }
            )
        (data_dir / "source-documents.json").write_text(
            json.dumps(source_documents), encoding="utf-8"
        )
        return data_dir, manifest_paths, result_paths

    def prepare_answer_submission(self, root: Path) -> tuple[Path, Path, Path]:
        data_dir = root / "data"
        bank = data_dir / "mistake-bank"
        bank.mkdir(parents=True)
        raw = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        (bank / "math.json").write_text(json.dumps([raw]), encoding="utf-8")
        bundle = {
            "schema_version": "answer_submission_bundle.v1",
            "submission_id": "submission-workflow-20260716090000",
            "submission_source": "agent_chat_review",
            "client_status": "submitted",
            "created_at": "2026-07-16T09:00:00+08:00",
            "submitted_at": "2026-07-16T09:00:10+08:00",
            "source_artifact": {
                "artifact_kind": "agent_chat_review",
                "workflow_id": "workflow-agent-chat-review-123456789abc",
            },
            "items": [
                {
                    "submission_item_id": "item-0001",
                    "target_kind": "original_wrong_question",
                    "subject": "math",
                    "wrong_question_id": "math-0001",
                    "answer_format": "text",
                    "student_answer": "2",
                    "answered_at": "2026-07-16T09:00:10+08:00",
                }
            ],
        }
        bundle_path = root / "bundle.json"
        bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
        grading = {
            "schema_version": "answer_grading_result.v1",
            "submission_id": bundle["submission_id"],
            "graded_at": "2026-07-16T09:01:00+08:00",
            "items": [
                {
                    "submission_item_id": "item-0001",
                    "is_correct": True,
                    "grading_notes": "回答正确。",
                    "confidence": 0.99,
                    "needs_review": False,
                }
            ],
        }
        grading_path = root / "grading.json"
        grading_path.write_text(json.dumps(grading), encoding="utf-8")
        return data_dir, bundle_path, grading_path

    def prepare_correction_paper(self, root: Path) -> tuple[Path, Path]:
        data_dir = root / "data"
        bank = data_dir / "mistake-bank"
        bank.mkdir(parents=True)
        asset_dir = data_dir / "student-assets"
        crop_dir = data_dir / "mistake-crops"
        asset_dir.mkdir()
        crop_dir.mkdir()

        visual = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        visual.update(
            {
                "wrong_question_id": "math-0001",
                "question_kind": "visual",
                "original_question": "如图，AB=m，EF=n，求CD。",
                "crop_image_ref": "mistake-crops/paper__math-0001.png",
                "student_facing_assets": [
                    {
                        "asset_type": "geometry",
                        "title": "几何图",
                        "content": "AB=m，EF=n。",
                        "asset_ref": "student-assets/paper__math-0001__asset-001.png",
                    }
                ],
            }
        )
        text = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        text.update(
            {
                "wrong_question_id": "math-0002",
                "question_kind": "text",
                "original_question": "计算 1+1。",
                "crop_image_ref": "mistake-crops/paper__math-0002.png",
                "student_facing_assets": [],
            }
        )
        (asset_dir / "paper__math-0001__asset-001.png").write_bytes(PNG_1X1)
        (crop_dir / "paper__math-0001.png").write_bytes(PNG_1X1)
        (crop_dir / "paper__math-0002.png").write_bytes(PNG_1X1)
        (bank / "math.json").write_text(json.dumps([visual, text]), encoding="utf-8")
        candidate = root / "candidate.json"
        candidate.write_text(json.dumps({"practice_questions": []}), encoding="utf-8")
        return data_dir, candidate

    def test_correction_paper_requires_agent_printability_review_and_excludes_rejected_item(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, candidate = self.prepare_correction_paper(root)

            started_result = self.run_workflow(
                "start",
                "--kind",
                "correction_paper",
                "--data-dir",
                str(data_dir),
                "--candidate",
                str(candidate),
                "--max-wrong",
                "2",
                "--now",
                "2026-07-17T17:30:00+08:00",
            )

            self.assertEqual(started_result.returncode, 0, started_result.stderr)
            started = json.loads(started_result.stdout)
            self.assertEqual(started["status"], "waiting_for_agent")
            self.assertEqual(started["current_step"], "printability_review")
            self.assertEqual(
                started["next_action"]["required_output_schema"],
                "correction_printability_review.v1",
            )
            prompt = Path(started["next_action"]["instructions_ref"]).read_text(encoding="utf-8")
            self.assertIn("题干、选项、上下文和配图", prompt)
            self.assertIn("math-0001", prompt)
            self.assertIn("math-0002", prompt)

            review = root / "printability-review.json"
            review.write_text(
                json.dumps(
                    {
                        "schema_version": "correction_printability_review.v1",
                        "items": [
                            {
                                "wrong_question_id": "math-0001",
                                "status": "rejected",
                                "issue_types": ["visual_label_mismatch"],
                                "review_notes": "图中 m、n 标注位置与题干不一致。",
                            },
                            {
                                "wrong_question_id": "math-0002",
                                "status": "approved",
                                "issue_types": [],
                                "review_notes": "题干完整且可独立作答。",
                            },
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            resumed_result = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(review),
                "--now",
                "2026-07-17T17:31:00+08:00",
            )

            self.assertEqual(resumed_result.returncode, 0, resumed_result.stderr)
            resumed = json.loads(resumed_result.stdout)
            self.assertEqual(resumed["status"], "completed")
            papers = json.loads(
                (data_dir / "correction-papers" / "index.json").read_text(encoding="utf-8")
            )
            self.assertEqual(papers[0]["source_wrong_question_ids"], ["math-0002"])
            records = json.loads(
                (data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8")
            )
            reviews = {item["wrong_question_id"]: item["print_review"] for item in records}
            self.assertEqual(reviews["math-0001"]["status"], "rejected")
            self.assertEqual(reviews["math-0002"]["status"], "approved")

    def test_correction_paper_workflow_generates_and_validates_practice_candidate(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, _ = self.prepare_correction_paper(root)

            started_result = self.run_workflow(
                "start",
                "--kind",
                "correction_paper",
                "--data-dir",
                str(data_dir),
                "--max-wrong",
                "2",
                "--now",
                "2026-07-19T12:00:00+08:00",
            )
            self.assertEqual(started_result.returncode, 0, started_result.stderr)
            started = json.loads(started_result.stdout)
            self.assertEqual(started["current_step"], "printability_review")

            review = root / "printability-review.json"
            review.write_text(
                json.dumps(
                    {
                        "schema_version": "correction_printability_review.v1",
                        "items": [
                            {
                                "wrong_question_id": wrong_question_id,
                                "status": "approved",
                                "issue_types": [],
                                "review_notes": "题干与配图完整。",
                            }
                            for wrong_question_id in ["math-0001", "math-0002"]
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            reviewed_result = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(review),
                "--now",
                "2026-07-19T12:01:00+08:00",
            )

            self.assertEqual(reviewed_result.returncode, 0, reviewed_result.stderr)
            reviewed = json.loads(reviewed_result.stdout)
            self.assertEqual(reviewed["status"], "waiting_for_agent")
            self.assertEqual(reviewed["current_step"], "generate_practice")
            self.assertEqual(
                reviewed["next_action"]["required_output_schema"],
                "correction_practice_candidate.v1",
            )
            prompt = Path(reviewed["next_action"]["instructions_ref"]).read_text(encoding="utf-8")
            self.assertIn("linked_wrong_question_ids", prompt)
            self.assertIn("math-0001", prompt)

            candidate = root / "generated-practice.json"
            candidate.write_text(
                json.dumps(
                    {
                        "schema_version": "correction_practice_candidate.v1",
                        "practice_questions": [
                            {
                                "subject": "math",
                                "linked_wrong_question_ids": ["math-0001", "math-0002"],
                                "question": "计算 2+3。",
                                "expected_answer": "5",
                                "solution_notes": "二加三等于五。",
                                "difficulty_tier": "basic",
                                "knowledge_tags": [
                                    {
                                        "tag": "整数加法",
                                        "subject": "math",
                                        "confidence": 0.9,
                                    }
                                ],
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            completed_result = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(candidate),
                "--now",
                "2026-07-19T12:02:00+08:00",
            )

            self.assertEqual(completed_result.returncode, 0, completed_result.stderr)
            completed = json.loads(completed_result.stdout)
            self.assertEqual(completed["status"], "completed")
            self.assertTrue((data_dir / "practice-questions" / "math.json").is_file())

    def test_empty_correction_selection_completes_without_agent_task(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"

            result = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "correction_paper",
                "--now",
                "2026-07-16T09:00:00+08:00",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "completed")
            self.assertIsNone(payload["next_action"])
            self.assertEqual(
                payload["result_summary"],
                {
                    "outcome": "no_op",
                    "reason": "no_eligible_correction_questions",
                    "selected_count": 0,
                },
            )

    def test_recognition_workflow_waits_for_agent_and_resumes_without_repeating_start(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_recognition(root)

            started = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition",
                "--source-manifest",
                str(manifest_path),
                "--now",
                "2026-07-16T08:00:00+08:00",
            )
            self.assertEqual(started.returncode, 0, started.stderr)
            payload = json.loads(started.stdout)
            self.assertEqual(payload["schema_version"], "workflow_result.v1")
            self.assertEqual(payload["status"], "waiting_for_agent")
            self.assertEqual(payload["current_step"], "native_vision")
            self.assertEqual(payload["next_action"]["required_output_schema"], "recognition_result.v1")
            self.assertTrue(Path(payload["next_action"]["instructions_ref"]).is_file())

            repeated = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition",
                "--source-manifest",
                str(manifest_path),
                "--now",
                "2026-07-16T08:05:00+08:00",
            )
            self.assertEqual(repeated.returncode, 0, repeated.stderr)
            self.assertEqual(json.loads(repeated.stdout)["workflow_id"], payload["workflow_id"])

            resumed = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                payload["workflow_id"],
                "--agent-output",
                str(RECOGNITION_FIXTURE),
                "--now",
                "2026-07-16T08:10:00+08:00",
            )
            self.assertEqual(resumed.returncode, 0, resumed.stderr)
            completed = json.loads(resumed.stdout)
            self.assertEqual(completed["status"], "waiting_for_user_review")
            self.assertEqual(completed["current_step"], "review")
            self.assertEqual(completed["artifacts"][0]["kind"], "recognition_result")
            mistakes = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(len(mistakes), 1)

    def test_workflow_cache_is_isolated_by_agent_model_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_recognition(root)
            common = [
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition",
                "--source-manifest",
                str(manifest_path),
            ]

            codex = self.run_workflow(
                *common,
                "--agent-model-identity",
                "codex:gpt-5.6",
                "--now",
                "2026-07-24T08:00:00+08:00",
            )
            kimi = self.run_workflow(
                *common,
                "--agent-model-identity",
                "kimi:k2.5",
                "--now",
                "2026-07-24T08:01:00+08:00",
            )
            codex_again = self.run_workflow(
                *common,
                "--agent-model-identity",
                "codex:gpt-5.6",
                "--now",
                "2026-07-24T08:02:00+08:00",
            )

            self.assertEqual(codex.returncode, 0, codex.stderr)
            self.assertEqual(kimi.returncode, 0, kimi.stderr)
            self.assertEqual(codex_again.returncode, 0, codex_again.stderr)
            codex_payload = json.loads(codex.stdout)
            kimi_payload = json.loads(kimi.stdout)
            codex_again_payload = json.loads(codex_again.stdout)
            self.assertNotEqual(
                codex_payload["workflow_id"], kimi_payload["workflow_id"]
            )
            self.assertEqual(
                codex_again_payload["workflow_id"], codex_payload["workflow_id"]
            )
            self.assertTrue(codex_again_payload["reused"])
            run = json.loads(
                (
                    data_dir
                    / "workflows"
                    / codex_payload["workflow_id"]
                    / "run.json"
                ).read_text(encoding="utf-8")
            )
            self.assertEqual(run["inputs"]["agent_model_identity"], "codex:gpt-5.6")

    def test_recognition_batch_exposes_one_paper_at_a_time_and_advances_after_each_resume(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_paths, result_paths = self.prepare_recognition_batch(root)

            start_args = [
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition_batch",
            ]
            for manifest_path in manifest_paths:
                start_args.extend(["--source-manifest", str(manifest_path)])
            start_args.extend(["--now", "2026-07-24T09:00:00+08:00"])
            started_result = self.run_workflow(*start_args)

            self.assertEqual(started_result.returncode, 0, started_result.stderr)
            payload = json.loads(started_result.stdout)
            self.assertEqual(payload["status"], "waiting_for_agent")
            self.assertEqual(payload["current_step"], "native_vision")
            self.assertIn(
                str(manifest_paths[0].resolve()), payload["next_action"]["input_refs"]
            )
            self.assertNotIn(
                str(manifest_paths[1].resolve()), payload["next_action"]["input_refs"]
            )
            workflow_id = payload["workflow_id"]

            for index, result_path in enumerate(result_paths):
                resumed_result = self.run_workflow(
                    "resume",
                    "--data-dir",
                    str(data_dir),
                    "--workflow-id",
                    workflow_id,
                    "--agent-output",
                    str(result_path),
                    "--now",
                    f"2026-07-24T09:0{index + 1}:00+08:00",
                )
                self.assertEqual(resumed_result.returncode, 0, resumed_result.stderr)
                payload = json.loads(resumed_result.stdout)
                if index < 2:
                    self.assertEqual(payload["status"], "waiting_for_agent")
                    self.assertIn(
                        str(manifest_paths[index + 1].resolve()),
                        payload["next_action"]["input_refs"],
                    )
                    for other in manifest_paths:
                        if other != manifest_paths[index + 1]:
                            self.assertNotIn(
                                str(other.resolve()), payload["next_action"]["input_refs"]
                            )

            self.assertEqual(payload["status"], "completed")
            self.assertIsNone(payload["next_action"])
            self.assertEqual(payload["result_summary"]["total_count"], 3)
            self.assertEqual(payload["result_summary"]["completed_count"], 3)
            self.assertEqual(payload["result_summary"]["needs_review_count"], 3)
            self.assertEqual(payload["result_summary"]["failed_count"], 0)
            self.assertEqual(len(payload["result_summary"]["items"]), 3)
            mistakes = json.loads(
                (data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8")
            )
            self.assertEqual(len(mistakes), 3)
            run = json.loads(
                (
                    data_dir
                    / "workflows"
                    / workflow_id
                    / "run.json"
                ).read_text(encoding="utf-8")
            )
            self.assertEqual(
                len(run["performance_metrics"]["script_calls"]),
                4,
            )

    def test_recognition_batch_isolates_a_failed_paper_and_reuses_interrupted_progress(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_paths, result_paths = self.prepare_recognition_batch(root)
            start_args = [
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition_batch",
            ]
            for manifest_path in manifest_paths:
                start_args.extend(["--source-manifest", str(manifest_path)])
            start_args.extend(["--now", "2026-07-24T10:00:00+08:00"])

            started = self.run_workflow(*start_args)
            self.assertEqual(started.returncode, 0, started.stderr)
            workflow_id = json.loads(started.stdout)["workflow_id"]
            first = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                workflow_id,
                "--agent-output",
                str(result_paths[0]),
                "--now",
                "2026-07-24T10:01:00+08:00",
            )
            self.assertEqual(first.returncode, 0, first.stderr)

            restarted = self.run_workflow(*start_args)
            self.assertEqual(restarted.returncode, 0, restarted.stderr)
            restarted_payload = json.loads(restarted.stdout)
            self.assertTrue(restarted_payload["reused"])
            self.assertEqual(restarted_payload["workflow_id"], workflow_id)
            self.assertIn(
                str(manifest_paths[1].resolve()),
                restarted_payload["next_action"]["input_refs"],
            )

            invalid_result = root / "invalid-recognition.json"
            invalid_result.write_text("{}", encoding="utf-8")
            no_fallback_env = dict(os.environ)
            no_fallback_env.pop("ARK_API_KEY", None)
            no_fallback_env["PETER_ZHOU_ENV"] = str(root / "missing.env")
            failed_middle = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                workflow_id,
                "--agent-output",
                str(invalid_result),
                "--now",
                "2026-07-24T10:02:00+08:00",
                env=no_fallback_env,
            )
            self.assertEqual(failed_middle.returncode, 0, failed_middle.stderr)
            failed_payload = json.loads(failed_middle.stdout)
            self.assertEqual(failed_payload["status"], "waiting_for_agent")
            self.assertIn(
                str(manifest_paths[2].resolve()),
                failed_payload["next_action"]["input_refs"],
            )

            finished = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                workflow_id,
                "--agent-output",
                str(result_paths[2]),
                "--now",
                "2026-07-24T10:03:00+08:00",
            )
            self.assertEqual(finished.returncode, 0, finished.stderr)
            payload = json.loads(finished.stdout)
            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["result_summary"]["completed_count"], 2)
            self.assertEqual(payload["result_summary"]["failed_count"], 1)
            self.assertEqual(
                [item["outcome"] for item in payload["result_summary"]["items"]],
                ["completed", "failed", "completed"],
            )
            sources = json.loads(
                (data_dir / "source-documents.json").read_text(encoding="utf-8")
            )
            self.assertEqual(
                [source["status"] for source in sources],
                ["processed", "failed", "processed"],
            )
            mistakes = json.loads(
                (data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8")
            )
            self.assertEqual(len(mistakes), 2)

            reused = self.run_workflow(*start_args)
            self.assertEqual(reused.returncode, 0, reused.stderr)
            reused_payload = json.loads(reused.stdout)
            self.assertTrue(reused_payload["reused"])
            self.assertEqual(reused_payload["status"], "completed")
            mistakes_after_reuse = json.loads(
                (data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8")
            )
            self.assertEqual(mistakes_after_reuse, mistakes)

    def test_recognition_batch_reconciles_a_child_completed_before_parent_save(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_paths, result_paths = self.prepare_recognition_batch(root)
            start_args = [
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition_batch",
            ]
            for manifest_path in manifest_paths:
                start_args.extend(["--source-manifest", str(manifest_path)])

            started = self.run_workflow(
                *start_args, "--now", "2026-07-24T10:10:00+08:00"
            )
            self.assertEqual(started.returncode, 0, started.stderr)
            parent_id = json.loads(started.stdout)["workflow_id"]
            parent_path = data_dir / "workflows" / parent_id / "run.json"
            parent_before_crash = json.loads(parent_path.read_text(encoding="utf-8"))
            child_id = parent_before_crash["inputs"]["current_child_workflow_id"]

            child_completed = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                child_id,
                "--agent-output",
                str(result_paths[0]),
                "--now",
                "2026-07-24T10:11:00+08:00",
            )
            self.assertEqual(child_completed.returncode, 0, child_completed.stderr)
            self.assertEqual(
                json.loads(parent_path.read_text(encoding="utf-8")),
                parent_before_crash,
            )

            recovered = self.run_workflow(
                *start_args, "--now", "2026-07-24T10:12:00+08:00"
            )
            self.assertEqual(recovered.returncode, 0, recovered.stderr)
            payload = json.loads(recovered.stdout)
            self.assertTrue(payload["reused"])
            self.assertEqual(payload["workflow_id"], parent_id)
            self.assertEqual(payload["result_summary"]["completed_count"], 1)
            self.assertEqual(len(payload["result_summary"]["items"]), 1)
            self.assertEqual(
                payload["result_summary"]["items"][0]["child_workflow_id"],
                child_id,
            )
            self.assertIn(
                str(manifest_paths[1].resolve()), payload["next_action"]["input_refs"]
            )
            mistakes = json.loads(
                (data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8")
            )
            self.assertEqual(len(mistakes), 1)

    def test_recognition_batch_resume_reconciles_completed_child_without_agent_output(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_paths, result_paths = self.prepare_recognition_batch(root)
            start_args = [
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition_batch",
            ]
            for manifest_path in manifest_paths:
                start_args.extend(["--source-manifest", str(manifest_path)])
            started = self.run_workflow(
                *start_args, "--now", "2026-07-24T10:20:00+08:00"
            )
            self.assertEqual(started.returncode, 0, started.stderr)
            parent_id = json.loads(started.stdout)["workflow_id"]
            parent = json.loads(
                (
                    data_dir / "workflows" / parent_id / "run.json"
                ).read_text(encoding="utf-8")
            )
            child_id = parent["inputs"]["current_child_workflow_id"]
            child_completed = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                child_id,
                "--agent-output",
                str(result_paths[0]),
                "--now",
                "2026-07-24T10:21:00+08:00",
            )
            self.assertEqual(child_completed.returncode, 0, child_completed.stderr)

            recovered = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                parent_id,
                "--now",
                "2026-07-24T10:22:00+08:00",
            )

            self.assertEqual(recovered.returncode, 0, recovered.stderr)
            payload = json.loads(recovered.stdout)
            self.assertEqual(payload["result_summary"]["completed_count"], 1)
            self.assertEqual(len(payload["result_summary"]["items"]), 1)
            self.assertIn(
                str(manifest_paths[1].resolve()), payload["next_action"]["input_refs"]
            )

    def test_recognition_batch_refresh_starts_fresh_child_workflows(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_paths, result_paths = self.prepare_recognition_batch(root)
            start_args = [
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition_batch",
            ]
            for manifest_path in manifest_paths:
                start_args.extend(["--source-manifest", str(manifest_path)])

            started = self.run_workflow(
                *start_args, "--now", "2026-07-24T11:00:00+08:00"
            )
            payload = json.loads(started.stdout)
            original_parent_id = payload["workflow_id"]
            original_child_id = json.loads(
                (
                    data_dir
                    / "workflows"
                    / original_parent_id
                    / "run.json"
                ).read_text(encoding="utf-8")
            )["inputs"]["current_child_workflow_id"]
            for index, result_path in enumerate(result_paths):
                resumed = self.run_workflow(
                    "resume",
                    "--data-dir",
                    str(data_dir),
                    "--workflow-id",
                    original_parent_id,
                    "--agent-output",
                    str(result_path),
                    "--now",
                    f"2026-07-24T11:0{index + 1}:00+08:00",
                )
                self.assertEqual(resumed.returncode, 0, resumed.stderr)

            refreshed = self.run_workflow(
                *start_args,
                "--refresh",
                "--now",
                "2026-07-24T11:10:00+08:00",
            )
            self.assertEqual(refreshed.returncode, 0, refreshed.stderr)
            refreshed_payload = json.loads(refreshed.stdout)
            self.assertEqual(refreshed_payload["status"], "waiting_for_agent")
            self.assertNotEqual(refreshed_payload["workflow_id"], original_parent_id)
            refreshed_run = json.loads(
                (
                    data_dir
                    / "workflows"
                    / refreshed_payload["workflow_id"]
                    / "run.json"
                ).read_text(encoding="utf-8")
            )
            self.assertNotEqual(
                refreshed_run["inputs"]["current_child_workflow_id"],
                original_child_id,
            )

    def test_recognition_batch_reports_an_existing_active_child_as_reused(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_paths, result_paths = self.prepare_recognition_batch(root)
            child = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition",
                "--source-manifest",
                str(manifest_paths[0]),
                "--now",
                "2026-07-24T12:00:00+08:00",
            )
            self.assertEqual(child.returncode, 0, child.stderr)

            start_args = [
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition_batch",
            ]
            for manifest_path in manifest_paths:
                start_args.extend(["--source-manifest", str(manifest_path)])
            batch = self.run_workflow(
                *start_args, "--now", "2026-07-24T12:01:00+08:00"
            )
            self.assertEqual(batch.returncode, 0, batch.stderr)
            workflow_id = json.loads(batch.stdout)["workflow_id"]
            payload = None
            for index, result_path in enumerate(result_paths):
                resumed = self.run_workflow(
                    "resume",
                    "--data-dir",
                    str(data_dir),
                    "--workflow-id",
                    workflow_id,
                    "--agent-output",
                    str(result_path),
                    "--now",
                    f"2026-07-24T12:0{index + 2}:00+08:00",
                )
                self.assertEqual(resumed.returncode, 0, resumed.stderr)
                payload = json.loads(resumed.stdout)

            self.assertIsNotNone(payload)
            self.assertEqual(payload["result_summary"]["skipped_reused_count"], 1)
            self.assertTrue(payload["result_summary"]["items"][0]["reused"])

    def test_answer_grading_workflow_is_exactly_once_across_repeated_resume(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, bundle_path, grading_path = self.prepare_answer_submission(root)

            started = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "answer_grading",
                "--submission-file",
                str(bundle_path),
                "--now",
                "2026-07-16T09:00:00+08:00",
            )
            self.assertEqual(started.returncode, 0, started.stderr)
            payload = json.loads(started.stdout)
            self.assertEqual(payload["status"], "completed")
            self.assertIsNone(payload["current_step"])

            first = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                payload["workflow_id"],
                "--agent-output",
                str(grading_path),
                "--now",
                "2026-07-16T09:01:00+08:00",
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(json.loads(first.stdout)["status"], "completed")
            self.assertTrue(json.loads(first.stdout)["reused"])

            second = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                payload["workflow_id"],
                "--agent-output",
                str(grading_path),
                "--now",
                "2026-07-16T09:02:00+08:00",
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertTrue(json.loads(second.stdout)["reused"])
            bank = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(bank[0]["correction"]["original_attempt_count"], 1)
            self.assertEqual(bank[0]["correction"]["original_correct_count"], 1)

    def test_home_control_failure_does_not_roll_back_completed_grading(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, bundle_path, _ = self.prepare_answer_submission(root)
            source_dir = root / "papers"
            source_dir.mkdir()
            config_path = root / "config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "schema_version": "peter_zhou_runtime_config.v1",
                        "data_dir": str(data_dir),
                        "source": {"type": "local", "directory": str(source_dir)},
                        "home_control": {
                            "schema_version": "peter_zhou_home_control_config.v1",
                            "enabled": True,
                            "timezone": "Asia/Shanghai",
                            "daily_mastery_threshold": 1.0,
                            "services": [
                                {
                                    "service_key": "entertainment",
                                    "scope": "whole_lan",
                                    "ikuai_rule_id": "PZ_BLOCK_ENTERTAINMENT",
                                }
                            ],
                            "router": {
                                "type": "ikuai_local_api",
                                "base_url": "http://127.0.0.1:9",
                                "username": "admin",
                                "credential": {
                                    "type": "environment",
                                    "name": "TEST_IKUAI_PASSWORD",
                                },
                                "rule_bindings": [
                                    {
                                        "rule_id": "PZ_BLOCK_ENTERTAINMENT",
                                        "func_name": "acl_l7",
                                        "tag_name": "entertainment",
                                    }
                                ],
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )

            result = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "answer_grading",
                "--submission-file",
                str(bundle_path),
                "--now",
                "2026-07-16T09:00:00+08:00",
                env={
                    "PETER_ZHOU_CONFIG": str(config_path),
                    "TEST_IKUAI_PASSWORD": "test-secret",
                },
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["learning_access"]["status"], "failed")
            bank = json.loads(
                (data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8")
            )
            self.assertEqual(bank[0]["correction"]["original_correct_count"], 1)
            self.assertTrue(
                (data_dir / "answer-submissions" / "processed" / "submission-workflow-20260716090000.json").is_file()
            )

    def test_answer_grading_workflow_sends_only_nonmatching_answer_to_agent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, bundle_path, grading_path = self.prepare_answer_submission(root)
            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
            bundle["items"][0]["student_answer"] = "1"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            grading = json.loads(grading_path.read_text(encoding="utf-8"))
            grading["items"][0]["is_correct"] = False
            grading["items"][0]["grading_notes"] = "与标准答案不一致。"
            grading_path.write_text(json.dumps(grading), encoding="utf-8")

            started = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "answer_grading",
                "--submission-file",
                str(bundle_path),
                "--now",
                "2026-07-16T09:00:00+08:00",
            )

            self.assertEqual(started.returncode, 0, started.stderr)
            payload = json.loads(started.stdout)
            self.assertEqual(payload["status"], "waiting_for_agent")
            prompt = Path(payload["next_action"]["instructions_ref"]).read_text(
                encoding="utf-8"
            )
            self.assertIn('"student_answer": "1"', prompt)
            self.assertIn('"correct_answer": "2"', prompt)
            completed = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                payload["workflow_id"],
                "--agent-output",
                str(grading_path),
                "--now",
                "2026-07-16T09:01:00+08:00",
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(completed.stdout)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["result_summary"]["incorrect_count"], 1)

    def test_status_and_list_return_uniform_workflow_envelopes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_recognition(root)
            started = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition",
                "--source-manifest",
                str(manifest_path),
            )
            started_payload = json.loads(started.stdout)
            workflow_id = started_payload["workflow_id"]
            run = json.loads(
                (
                    data_dir
                    / "workflows"
                    / workflow_id
                    / "run.json"
                ).read_text(encoding="utf-8")
            )
            self.assertRegex(
                run["created_at"],
                r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$",
            )

            status = self.run_workflow(
                "status", "--data-dir", str(data_dir), "--workflow-id", workflow_id
            )
            listed = self.run_workflow("list", "--data-dir", str(data_dir))

            self.assertEqual(status.returncode, 0, status.stderr)
            self.assertEqual(json.loads(status.stdout)["workflow_id"], workflow_id)
            self.assertEqual(listed.returncode, 0, listed.stderr)
            list_payload = json.loads(listed.stdout)
            self.assertEqual(list_payload["schema_version"], "workflow_result.v1")
            self.assertEqual(list_payload["workflow_kind"], "workflow_list")
            self.assertEqual(list_payload["runs"][0]["workflow_id"], workflow_id)

    def test_metrics_report_records_agent_task_sizes_without_student_content(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_recognition(root)
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["preparation_metrics"] = {
                "rendered_pages_cache_hit": False,
                "pdf_render_ms": 321,
            }
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            page_path = Path(manifest["pages"][0]["image_path"])
            page_path.write_bytes(PNG_1X1)

            started = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition",
                "--source-manifest",
                str(manifest_path),
                "--now",
                "2026-07-16T08:00:00+08:00",
            )
            self.assertEqual(started.returncode, 0, started.stderr)
            workflow_id = json.loads(started.stdout)["workflow_id"]

            repeated = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition",
                "--source-manifest",
                str(manifest_path),
                "--now",
                "2026-07-16T08:05:00+08:00",
            )
            self.assertEqual(repeated.returncode, 0, repeated.stderr)
            self.assertTrue(json.loads(repeated.stdout)["reused"])

            resumed = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                workflow_id,
                "--agent-output",
                str(RECOGNITION_FIXTURE),
                "--now",
                "2026-07-16T08:10:00+08:00",
            )
            self.assertEqual(resumed.returncode, 0, resumed.stderr)

            metrics_result = self.run_workflow(
                "metrics",
                "--data-dir",
                str(data_dir),
            )
            self.assertEqual(metrics_result.returncode, 0, metrics_result.stderr)
            metrics = json.loads(metrics_result.stdout)
            self.assertEqual(metrics["schema_version"], "workflow_metrics_report.v1")
            recognition = metrics["workflow_kinds"]["paper_recognition"]
            self.assertEqual(recognition["run_count"], 1)
            self.assertEqual(recognition["script_call_count"], 3)
            self.assertEqual(recognition["agent_task_count"], 1)
            self.assertEqual(recognition["agent_task_types"], {"native_vision": 1})
            self.assertEqual(recognition["agent_wait_ms"], 600000)
            self.assertEqual(
                recognition["agent_output_bytes"],
                RECOGNITION_FIXTURE.stat().st_size,
            )
            self.assertGreater(recognition["prompt_bytes"], 0)
            self.assertEqual(recognition["image_count"], 1)
            self.assertEqual(recognition["image_bytes"], len(PNG_1X1))
            self.assertEqual(recognition["user_wait_count"], 1)
            self.assertEqual(recognition["cache_hits"], 1)
            self.assertEqual(recognition["cache_misses"], 2)
            self.assertEqual(recognition["external_call_count"], 1)
            self.assertEqual(recognition["external_duration_ms"], 321)
            self.assertEqual(
                recognition["external_adapters"]["pdftoppm"],
                {"call_count": 1, "duration_ms": 321, "failure_count": 0},
            )
            native_vision = recognition["steps"]["native_vision"]
            self.assertEqual(native_vision["agent_task_count"], 1)
            self.assertEqual(native_vision["agent_wait_ms"], 600000)
            self.assertEqual(
                native_vision["agent_output_bytes"],
                RECOGNITION_FIXTURE.stat().st_size,
            )
            self.assertEqual(native_vision["image_count"], 1)
            self.assertEqual(native_vision["image_bytes"], len(PNG_1X1))
            review = recognition["steps"]["review"]
            self.assertEqual(review["user_wait_count"], 1)
            serialized = json.dumps(metrics, ensure_ascii=False)
            self.assertNotIn("original_question", serialized)
            self.assertNotIn("student_answer", serialized)
            self.assertNotIn("instructions_ref", serialized)

    def test_status_rejects_metrics_with_student_content_fields(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_recognition(root)
            started = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition",
                "--source-manifest",
                str(manifest_path),
                "--now",
                "2026-07-16T08:00:00+08:00",
            )
            self.assertEqual(started.returncode, 0, started.stderr)
            workflow_id = json.loads(started.stdout)["workflow_id"]
            run_path = data_dir / "workflows" / workflow_id / "run.json"
            run = json.loads(run_path.read_text(encoding="utf-8"))
            run["performance_metrics"]["student_answer"] = "不应进入运行指标"
            run_path.write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")

            status = self.run_workflow(
                "status",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                workflow_id,
            )
            self.assertEqual(status.returncode, 1)
            payload = json.loads(status.stdout)
            self.assertEqual(payload["error"]["code"], "validation_error")
            self.assertNotIn("不应进入运行指标", status.stdout)

    def test_status_rejects_student_content_hidden_in_metric_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_recognition(root)
            started = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "paper_recognition",
                "--source-manifest",
                str(manifest_path),
                "--now",
                "2026-07-16T08:00:00+08:00",
            )
            self.assertEqual(started.returncode, 0, started.stderr)
            workflow_id = json.loads(started.stdout)["workflow_id"]
            run_path = data_dir / "workflows" / workflow_id / "run.json"
            run = json.loads(run_path.read_text(encoding="utf-8"))
            run["performance_metrics"]["script_calls"][0][
                "operation"
            ] = "student_answer=不应进入指标值"
            run_path.write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")

            status = self.run_workflow(
                "status",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                workflow_id,
            )
            self.assertEqual(status.returncode, 1)
            self.assertNotIn("不应进入指标值", status.stdout)

    def prepare_chat_review_data(self, root: Path) -> Path:
        data_dir = root / "data"
        bank = data_dir / "mistake-bank"
        bank.mkdir(parents=True)
        recent = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        recent["wrong_question_id"] = "math-0001"
        recent["question_number"] = "1"
        recent["correction"]["last_attempt_at"] = "2026-07-15T10:00:00+08:00"
        older = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        older["wrong_question_id"] = "math-0002"
        older["question_number"] = "2"
        older["original_question"] = "计算 3 + 4。"
        older["correct_answer"] = "7"
        older["student_answer"] = "6"
        older["simple_mistake_analysis"] = "把 3+4 算成 6。"
        older["knowledge_tags"] = [
            {"tag": "整数加法", "subject": "math", "confidence": 0.95}
        ]
        older["correction"]["last_attempt_at"] = None
        (bank / "math.json").write_text(
            json.dumps([recent, older], ensure_ascii=False), encoding="utf-8"
        )
        return data_dir

    def transfer_candidate(self, root: Path) -> Path:
        path = root / "transfer.json"
        path.write_text(
            json.dumps(
                {
                    "schema_version": "agent_chat_transfer_candidate.v1",
                    "tasks": [
                        {
                            "task_id": f"task-{index:04d}",
                            "subject": "math",
                            "linked_wrong_question_ids": ["math-0002"],
                            "question": question,
                            "expected_answer": answer,
                            "solution_notes": note,
                        }
                        for index, (question, answer, note) in enumerate(
                            [
                                ("计算 5+6。", "11", "五加六等于十一。"),
                                ("计算 8+7。", "15", "八加七等于十五。"),
                                ("小明有 9 支笔，又得到 4 支，共有多少支？", "13 支", "九加四等于十三。"),
                            ],
                            start=2,
                        )
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return path

    def grading_result(
        self, root: Path, submission_id: str, *, correct: bool = True
    ) -> Path:
        path = root / f"{submission_id}-grading.json"
        path.write_text(
            json.dumps(
                {
                    "schema_version": "answer_grading_result.v1",
                    "submission_id": submission_id,
                    "graded_at": "2026-07-16T11:02:00+08:00",
                    "items": [
                        {
                            "submission_item_id": "item-0001",
                            "is_correct": correct,
                            "grading_notes": "回答正确。" if correct else "再检查加法。",
                            "confidence": 0.99,
                            "needs_review": False,
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return path

    def chat_item_grading(
        self,
        root: Path,
        task_id: str,
        *,
        correct: bool = True,
        needs_review: bool = False,
    ) -> Path:
        path = root / f"{task_id}-inline-grading.json"
        path.write_text(
            json.dumps(
                {
                    "schema_version": "agent_chat_item_grading.v1",
                    "task_id": task_id,
                    "is_correct": correct,
                    "grading_notes": "回答正确。" if correct else "再检查加法。",
                    "confidence": 0.99,
                    "needs_review": needs_review,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return path

    def test_agent_chat_needs_review_waits_for_user_before_applying_grading(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_chat_review_data(root)
            started = json.loads(
                self.run_workflow(
                    "start",
                    "--data-dir",
                    str(data_dir),
                    "--kind",
                    "agent_chat_review",
                    "--now",
                    "2026-07-16T11:00:00+08:00",
                ).stdout
            )
            planned = json.loads(
                self.run_workflow(
                    "resume",
                    "--data-dir",
                    str(data_dir),
                    "--workflow-id",
                    started["workflow_id"],
                    "--agent-output",
                    str(self.transfer_candidate(root)),
                    "--now",
                    "2026-07-16T11:00:30+08:00",
                ).stdout
            )
            task_id = planned["next_action"]["question"]["task_id"]

            deferred = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--student-answer",
                "7",
                "--agent-output",
                str(
                    self.chat_item_grading(
                        root,
                        task_id,
                        needs_review=True,
                    )
                ),
                "--now",
                "2026-07-16T11:01:00+08:00",
            )

            self.assertEqual(deferred.returncode, 0, deferred.stderr)
            review = json.loads(deferred.stdout)
            self.assertEqual(review["status"], "waiting_for_user_review")
            self.assertEqual(review["current_step"], "grading_review")
            self.assertEqual(review["next_action"]["kind"], "user_review")
            candidate = Path(review["next_action"]["candidate_ref"])
            self.assertTrue(candidate.is_file())
            submission_id = next(
                item["submission_id"]
                for item in review["artifacts"]
                if item["kind"] == "answer_submission"
            )
            inbox = (
                data_dir
                / "answer-submissions"
                / "inbox"
                / f"{submission_id}.json"
            )
            self.assertTrue(inbox.is_file())
            self.assertFalse(
                (
                    data_dir
                    / "answer-submissions"
                    / "processed"
                    / f"{submission_id}.json"
                ).exists()
            )
            reviewed_payload = json.loads(candidate.read_text(encoding="utf-8"))
            reviewed_payload["items"][0]["needs_review"] = False
            reviewed_path = root / "reviewed-grading.json"
            reviewed_path.write_text(
                json.dumps(reviewed_payload, ensure_ascii=False),
                encoding="utf-8",
            )

            applied = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(reviewed_path),
                "--now",
                "2026-07-16T11:02:00+08:00",
            )

            self.assertEqual(applied.returncode, 0, applied.stderr)
            next_question = json.loads(applied.stdout)
            self.assertEqual(next_question["current_step"], "user_answer")
            self.assertFalse(inbox.exists())

    def test_agent_chat_review_grades_each_answer_with_one_resume(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_chat_review_data(root)
            started = json.loads(
                self.run_workflow(
                    "start",
                    "--data-dir",
                    str(data_dir),
                    "--kind",
                    "agent_chat_review",
                    "--now",
                    "2026-07-16T11:00:00+08:00",
                ).stdout
            )
            planned = json.loads(
                self.run_workflow(
                    "resume",
                    "--data-dir",
                    str(data_dir),
                    "--workflow-id",
                    started["workflow_id"],
                    "--agent-output",
                    str(self.transfer_candidate(root)),
                    "--now",
                    "2026-07-16T11:00:30+08:00",
                ).stdout
            )
            context_path = Path(planned["next_action"]["agent_context_ref"])
            private_context = json.loads(context_path.read_text(encoding="utf-8"))
            self.assertEqual(private_context["tasks"][0]["expected_answer"], "7")
            self.assertNotIn("expected_answer", json.dumps(planned["next_action"]["question"]))

            payload = planned
            for index, answer in enumerate(("7", "11", "15", "13"), start=1):
                task_id = payload["next_action"]["question"]["task_id"]
                resumed = self.run_workflow(
                    "resume",
                    "--data-dir",
                    str(data_dir),
                    "--workflow-id",
                    started["workflow_id"],
                    "--student-answer",
                    answer,
                    "--agent-output",
                    str(self.chat_item_grading(root, task_id)),
                    "--now",
                    f"2026-07-16T11:0{index}:00+08:00",
                )
                self.assertEqual(resumed.returncode, 0, resumed.stderr)
                payload = json.loads(resumed.stdout)

            self.assertEqual(payload["status"], "completed")
            metrics = json.loads(
                self.run_workflow("metrics", "--data-dir", str(data_dir)).stdout
            )
            review = metrics["workflow_kinds"]["agent_chat_review"]
            self.assertEqual(review["script_call_count"], 6)
            self.assertEqual(review["agent_task_count"], 5)
            self.assertEqual(review["steps"]["grading"]["agent_task_count"], 4)
            outcomes_ref = next(
                item["ref"]
                for item in payload["artifacts"]
                if item["kind"] == "review_summary"
            )
            summary = json.loads((data_dir / outcomes_ref).read_text(encoding="utf-8"))
            self.assertEqual(summary["answered_count"], 4)
            self.assertEqual(summary["correct_count"], 4)

    def test_agent_chat_review_runs_one_question_at_a_time_and_hides_answers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_chat_review_data(root)
            started = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "agent_chat_review",
                "--now",
                "2026-07-16T11:00:00+08:00",
            )
            self.assertEqual(started.returncode, 0, started.stderr)
            start_payload = json.loads(started.stdout)
            self.assertEqual(start_payload["status"], "waiting_for_agent")
            self.assertEqual(start_payload["current_step"], "generate_transfer")
            self.assertIn("math-0002", Path(start_payload["next_action"]["instructions_ref"]).read_text(encoding="utf-8"))

            transfer = self.transfer_candidate(root)
            planned = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                start_payload["workflow_id"],
                "--agent-output",
                str(transfer),
                "--now",
                "2026-07-16T11:00:30+08:00",
            )
            self.assertEqual(planned.returncode, 0, planned.stderr)
            question = json.loads(planned.stdout)
            self.assertEqual(question["status"], "waiting_for_user_review")
            self.assertEqual(question["current_step"], "user_answer")
            self.assertEqual(question["next_action"]["question"]["wrong_question_id"], "math-0002")
            visible = json.dumps(question["next_action"], ensure_ascii=False)
            self.assertIn("计算 3 + 4", visible)
            self.assertNotIn('"expected_answer"', visible)
            self.assertNotIn('"solution_notes"', visible)

            run_path = (
                data_dir / "workflows" / start_payload["workflow_id"] / "run.json"
            )
            legacy_run = json.loads(run_path.read_text(encoding="utf-8"))
            legacy_run["inputs"].pop("grading_context_path", None)
            legacy_run["next_action"].pop("agent_context_ref", None)
            legacy_run["next_action"].pop("agent_output_schema", None)
            run_path.write_text(
                json.dumps(legacy_run, ensure_ascii=False),
                encoding="utf-8",
            )

            submitted = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                start_payload["workflow_id"],
                "--student-answer",
                "7",
                "--now",
                "2026-07-16T11:01:00+08:00",
            )
            self.assertEqual(submitted.returncode, 0, submitted.stderr)
            grading_wait = json.loads(submitted.stdout)
            self.assertEqual(grading_wait["status"], "waiting_for_agent")
            self.assertEqual(grading_wait["current_step"], "grading")
            submission_id = next(
                item["submission_id"]
                for item in grading_wait["artifacts"]
                if item["kind"] == "answer_submission"
            )

            graded = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                start_payload["workflow_id"],
                "--agent-output",
                str(self.grading_result(root, submission_id)),
                "--now",
                "2026-07-16T11:02:00+08:00",
            )
            self.assertEqual(graded.returncode, 0, graded.stderr)
            next_question = json.loads(graded.stdout)
            self.assertEqual(next_question["current_step"], "user_answer")
            self.assertEqual(next_question["next_action"]["question"]["task_id"], "task-0002")
            self.assertNotIn("11", json.dumps(next_question["next_action"], ensure_ascii=False))
            feedback = next_question["next_action"]["previous_feedback"]
            self.assertTrue(feedback["is_correct"])
            self.assertEqual(feedback["received_answer"], "7")
            self.assertEqual(feedback["mastery_changes"][0]["after"], 1.0)
            self.assertEqual(feedback["mastery_changes"][0]["points_awarded"], 1.0)
            self.assertTrue(feedback["mastery_changes"][0]["currently_mastered"])
            self.assertFalse(feedback["mastery_changes"][0]["needs_repeat_correction"])
            bank = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            selected = next(item for item in bank if item["wrong_question_id"] == "math-0002")
            self.assertEqual(selected["correction"]["original_correct_count"], 1)
            metrics = json.loads(
                self.run_workflow("metrics", "--data-dir", str(data_dir)).stdout
            )
            self.assertEqual(
                metrics["workflow_kinds"]["agent_chat_review"]["user_wait_count"],
                2,
            )

    def test_agent_chat_review_prioritizes_latest_failed_original_redo(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_chat_review_data(root)
            bank_path = data_dir / "mistake-bank" / "math.json"
            records = json.loads(bank_path.read_text(encoding="utf-8"))
            reopened = records[1]
            reopened["correction"]["original_attempt_count"] = 2
            reopened["correction"]["original_correct_count"] = 1
            reopened["correction"]["last_attempt_at"] = "2026-07-19T10:00:00+08:00"
            reopened["original_attempts"] = [
                {
                    "attempt_id": "attempt-0001",
                    "subject": "math",
                    "parent_kind": "wrong-question",
                    "parent_id": "math-0002",
                    "answered_at": "2026-07-18T10:00:00+08:00",
                    "student_answer": "7",
                    "is_correct": True,
                    "evidence_ref": "answer-submission:first#item-0001",
                },
                {
                    "attempt_id": "attempt-0002",
                    "subject": "math",
                    "parent_kind": "wrong-question",
                    "parent_id": "math-0002",
                    "answered_at": "2026-07-19T10:00:00+08:00",
                    "student_answer": "6",
                    "is_correct": False,
                    "evidence_ref": "answer-submission:second#item-0001",
                },
            ]
            bank_path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")

            started = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "agent_chat_review",
                "--now",
                "2026-07-19T11:00:00+08:00",
            )

            self.assertEqual(started.returncode, 0, started.stderr)
            payload = json.loads(started.stdout)
            prompt = Path(payload["next_action"]["instructions_ref"]).read_text(encoding="utf-8")
            self.assertIn('"wrong_question_id": "math-0002"', prompt)

    def test_recognition_workflow_routes_returned_correction_paper_to_submission_intake(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_recognition(root)
            returned_file = root / "IMG_2026620_152551.pdf"
            returned_file.write_bytes(b"returned correction paper")
            bank = data_dir / "mistake-bank"
            bank.mkdir()
            raw = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
            (bank / "math.json").write_text(json.dumps([raw]), encoding="utf-8")
            (data_dir / "correction-papers").mkdir()
            (data_dir / "correction-papers" / "index.json").write_text(
                json.dumps(
                    [
                        {
                            "correction_paper_id": "correction-paper-0001",
                            "generated_at": "2026-07-15T08:00:00+08:00",
                            "status": "generated",
                            "source_wrong_question_ids": ["math-0001"],
                            "practice_question_ids": [],
                            "output_pdf_ref": "correction-papers/files/correction-paper-0001.pdf",
                            "contains_answers": False,
                            "answer_attempts": [],
                        }
                    ]
                ),
                encoding="utf-8",
            )
            started = json.loads(
                self.run_workflow(
                    "start",
                    "--data-dir",
                    str(data_dir),
                    "--kind",
                    "paper_recognition",
                    "--source-manifest",
                    str(manifest_path),
                ).stdout
            )
            self.assertEqual(started["current_step"], "source_classification")
            self.assertEqual(
                started["next_action"]["required_output_schema"],
                "source_route_result.v1",
            )
            self.assertEqual(
                started["next_action"]["input_refs"],
                [str(root / "page-001.png")],
            )
            classification = root / "classification.json"
            classification.write_text(
                json.dumps(
                    {
                        "schema_version": "source_route_result.v1",
                        "document_kind": "peter_zhou_correction_paper",
                        "correction_paper_id": "correction-paper-0001",
                        "confidence": 0.98,
                        "needs_review": False,
                    }
                ),
                encoding="utf-8",
            )

            routed = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(classification),
            )

            self.assertEqual(routed.returncode, 0, routed.stderr)
            payload = json.loads(routed.stdout)
            self.assertEqual(payload["current_step"], "returned_scan_extraction")
            self.assertEqual(
                payload["next_action"]["required_output_schema"],
                "returned_scan_answers.v1",
            )
            self.assertEqual(
                payload["next_action"]["input_refs"],
                [str(root / "page-001.png")],
            )
            self.assertNotIn(
                str(returned_file),
                payload["next_action"]["input_refs"],
            )
            prompt = Path(payload["next_action"]["instructions_ref"]).read_text(
                encoding="utf-8"
            )
            self.assertIn("printed page numbers", prompt)
            self.assertIn("unanswered_item_reviews", prompt)
            self.assertIn("Do not crop or save per-question screenshots", prompt)
            self.assertIn('"submission_item_id": "item-0001"', prompt)
            self.assertNotIn("Review every unanswered item", prompt)
            self.assertNotIn('"generated_at"', prompt)

    def test_returned_scan_prompt_requires_observation_of_expected_text_marks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_recognition(root)
            returned_file = root / "IMG_2026620_152551.pdf"
            returned_file.write_bytes(b"returned correction paper")
            record = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
            record.update(
                {
                    "wrong_question_id": "chinese-0003",
                    "subject": "chinese",
                    "question_number": "8",
                    "context_text": "任城威王彰，字子文。少善射御，膂力过人。",
                    "original_question": "解释下列加点字：少善射御",
                    "formula_latex": [],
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
            bank = data_dir / "mistake-bank"
            bank.mkdir()
            (bank / "chinese.json").write_text(
                json.dumps([record]), encoding="utf-8"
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
                            "source_wrong_question_ids": ["chinese-0003"],
                            "practice_question_ids": [],
                            "output_pdf_ref": "correction-papers/files/correction-paper-0008.pdf",
                            "contains_answers": False,
                            "answer_attempts": [],
                        }
                    ]
                ),
                encoding="utf-8",
            )
            started = json.loads(
                self.run_workflow(
                    "start",
                    "--data-dir",
                    str(data_dir),
                    "--kind",
                    "paper_recognition",
                    "--source-manifest",
                    str(manifest_path),
                ).stdout
            )
            classification = root / "classification.json"
            classification.write_text(
                json.dumps(
                    {
                        "schema_version": "source_route_result.v1",
                        "document_kind": "peter_zhou_correction_paper",
                        "correction_paper_id": "correction-paper-0008",
                        "confidence": 0.99,
                        "needs_review": False,
                    }
                ),
                encoding="utf-8",
            )

            routed = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(classification),
            )

            self.assertEqual(routed.returncode, 0, routed.stderr)
            payload = json.loads(routed.stdout)
            prompt = Path(payload["next_action"]["instructions_ref"]).read_text(
                encoding="utf-8"
            )
            self.assertIn('"expected_text_marks"', prompt)
            self.assertIn('"text": "善"', prompt)
            self.assertIn('"visibility": "visible | missing | unclear"', prompt)
            self.assertIn("missing_text_marks", prompt)

    def test_returned_correction_paper_completion_closes_the_source_queue(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_recognition(root)
            returned_file = root / "IMG_2026620_152551.pdf"
            returned_file.write_bytes(b"returned correction paper")
            bank = data_dir / "mistake-bank"
            bank.mkdir()
            raw = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
            (bank / "math.json").write_text(json.dumps([raw]), encoding="utf-8")
            (data_dir / "correction-papers").mkdir()
            correction_index = data_dir / "correction-papers" / "index.json"
            correction_index.write_text(
                json.dumps(
                    [
                        {
                            "correction_paper_id": "correction-paper-0001",
                            "generated_at": "2026-07-15T08:00:00+08:00",
                            "status": "generated",
                            "source_wrong_question_ids": ["math-0001"],
                            "practice_question_ids": [],
                            "output_pdf_ref": "correction-papers/files/correction-paper-0001.pdf",
                            "contains_answers": False,
                            "answer_attempts": [],
                        }
                    ]
                ),
                encoding="utf-8",
            )
            started = json.loads(
                self.run_workflow(
                    "start",
                    "--data-dir",
                    str(data_dir),
                    "--kind",
                    "paper_recognition",
                    "--source-manifest",
                    str(manifest_path),
                    "--now",
                    "2026-07-16T12:00:00+08:00",
                ).stdout
            )
            classification = root / "classification.json"
            classification.write_text(
                json.dumps(
                    {
                        "schema_version": "source_route_result.v1",
                        "document_kind": "peter_zhou_correction_paper",
                        "correction_paper_id": "correction-paper-0001",
                        "confidence": 0.99,
                        "needs_review": False,
                    }
                ),
                encoding="utf-8",
            )
            routed = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(classification),
                "--now",
                "2026-07-16T12:01:00+08:00",
            )
            self.assertEqual(routed.returncode, 0, routed.stderr)

            answers = root / "returned-answers.json"
            answers.write_text(
                json.dumps(
                    {
                        "schema_version": "returned_scan_answers.v1",
                        "correction_paper_id": "correction-paper-0001",
                        "items": [
                            {
                                "submission_item_id": "item-0001",
                                "target_kind": "original_wrong_question",
                                "subject": "math",
                                "wrong_question_id": "math-0001",
                                "student_answer": raw["correct_answer"],
                                "answered_at": "2026-07-16T12:02:00+08:00",
                                "answer_format": "text",
                                "extraction_confidence": 0.99,
                                "needs_review": False,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            grading_wait = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(answers),
                "--now",
                "2026-07-16T12:02:00+08:00",
            )
            self.assertEqual(grading_wait.returncode, 0, grading_wait.stderr)
            completed_payload = json.loads(grading_wait.stdout)
            self.assertEqual(completed_payload["status"], "completed")
            self.assertIsNone(completed_payload["next_action"])
            change = completed_payload["result_summary"]["items"][0]["mastery_changes"][0]
            self.assertEqual(change["points_awarded"], 1.0)
            self.assertTrue(change["currently_mastered"])
            self.assertFalse(change["needs_repeat_correction"])
            sources = json.loads(
                (data_dir / "source-documents.json").read_text(encoding="utf-8")
            )
            self.assertEqual(sources[0]["status"], "processed")
            self.assertEqual(sources[0]["processed_at"], "2026-07-16T12:02:00+08:00")
            papers = json.loads(correction_index.read_text(encoding="utf-8"))
            self.assertEqual(papers[0]["status"], "answered")

    def test_school_paper_classification_continues_to_full_recognition(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_recognition(root)
            paper_dir = data_dir / "correction-papers"
            paper_dir.mkdir()
            (paper_dir / "index.json").write_text(
                json.dumps(
                    [
                        {
                            "correction_paper_id": "correction-paper-0001",
                            "generated_at": "2026-07-15T08:00:00+08:00",
                            "status": "generated",
                            "source_wrong_question_ids": [],
                            "practice_question_ids": [],
                            "output_pdf_ref": "correction-papers/files/correction-paper-0001.pdf",
                            "contains_answers": False,
                            "answer_attempts": [],
                        }
                    ]
                ),
                encoding="utf-8",
            )
            started = json.loads(
                self.run_workflow(
                    "start",
                    "--data-dir",
                    str(data_dir),
                    "--kind",
                    "paper_recognition",
                    "--source-manifest",
                    str(manifest_path),
                ).stdout
            )
            route = root / "school-route.json"
            route.write_text(
                json.dumps(
                    {
                        "schema_version": "source_route_result.v1",
                        "document_kind": "school_paper",
                        "confidence": 0.99,
                        "needs_review": False,
                    }
                ),
                encoding="utf-8",
            )

            continued = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(route),
            )

            self.assertEqual(continued.returncode, 0, continued.stderr)
            payload = json.loads(continued.stdout)
            self.assertEqual(payload["current_step"], "native_vision")
            self.assertEqual(
                payload["next_action"]["required_output_schema"],
                "recognition_result.v1",
            )
            self.assertIn(
                str(manifest_path.resolve()),
                payload["next_action"]["input_refs"],
            )

    def test_returned_scan_grading_does_not_reread_the_full_issued_pdf(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_recognition(root)
            returned_file = root / "IMG_2026620_152551.pdf"
            returned_file.write_bytes(b"returned correction paper")
            raw = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
            bank = data_dir / "mistake-bank"
            bank.mkdir()
            (bank / "math.json").write_text(json.dumps([raw]), encoding="utf-8")
            paper_dir = data_dir / "correction-papers"
            paper_dir.mkdir()
            issued_pdf = paper_dir / "files" / "correction-paper-0001.pdf"
            issued_pdf.parent.mkdir()
            issued_pdf.write_bytes(b"%PDF-issued-paper")
            (paper_dir / "index.json").write_text(
                json.dumps(
                    [
                        {
                            "correction_paper_id": "correction-paper-0001",
                            "generated_at": "2026-07-15T08:00:00+08:00",
                            "status": "generated",
                            "source_wrong_question_ids": ["math-0001"],
                            "practice_question_ids": [],
                            "output_pdf_ref": "correction-papers/files/correction-paper-0001.pdf",
                            "contains_answers": False,
                            "answer_attempts": [],
                        }
                    ]
                ),
                encoding="utf-8",
            )
            started = json.loads(
                self.run_workflow(
                    "start",
                    "--data-dir",
                    str(data_dir),
                    "--kind",
                    "paper_recognition",
                    "--source-manifest",
                    str(manifest_path),
                ).stdout
            )
            classification = root / "classification.json"
            classification.write_text(
                json.dumps(
                    {
                        "schema_version": "source_route_result.v1",
                        "document_kind": "peter_zhou_correction_paper",
                        "correction_paper_id": "correction-paper-0001",
                        "confidence": 0.99,
                        "needs_review": False,
                    }
                ),
                encoding="utf-8",
            )
            self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(classification),
            )
            answers = root / "returned-answers.json"
            answers.write_text(
                json.dumps(
                    {
                        "schema_version": "returned_scan_answers.v1",
                        "correction_paper_id": "correction-paper-0001",
                        "items": [
                            {
                                "submission_item_id": "item-0001",
                                "target_kind": "original_wrong_question",
                                "subject": "math",
                                "wrong_question_id": "math-0001",
                                "student_answer": "需要语义判断的答案",
                                "answered_at": "2026-07-16T12:02:00+08:00",
                                "answer_format": "text",
                                "extraction_confidence": 0.99,
                                "needs_review": False,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            grading_wait = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(answers),
                "--now",
                "2026-07-16T12:02:00+08:00",
            )

            self.assertEqual(grading_wait.returncode, 0, grading_wait.stderr)
            payload = json.loads(grading_wait.stdout)
            self.assertEqual(payload["current_step"], "returned_scan_grading")
            self.assertEqual(len(payload["next_action"]["input_refs"]), 1)
            self.assertNotIn(
                str(issued_pdf),
                payload["next_action"]["input_refs"],
            )
            prompt = Path(payload["next_action"]["instructions_ref"]).read_text(
                encoding="utf-8"
            )
            self.assertNotIn("attached issued correction-paper PDF", prompt)

    def test_agent_chat_review_can_stop_without_creating_unanswered_attempts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_chat_review_data(root)
            started = json.loads(
                self.run_workflow(
                    "start",
                    "--data-dir",
                    str(data_dir),
                    "--kind",
                    "agent_chat_review",
                ).stdout
            )
            transfer = self.transfer_candidate(root)
            planned = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(transfer),
            )
            self.assertEqual(planned.returncode, 0, planned.stderr)

            stopped = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--stop",
            )

            self.assertEqual(stopped.returncode, 0, stopped.stderr)
            payload = json.loads(stopped.stdout)
            self.assertEqual(payload["status"], "completed")
            summary = json.loads(
                (data_dir / payload["artifacts"][-1]["ref"]).read_text(encoding="utf-8")
            )
            self.assertEqual(summary["answered_count"], 0)
            bank = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            self.assertTrue(all(not item["original_attempts"] for item in bank))

    def test_explanation_workflow_prepares_one_bounded_agent_task(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            bank = data_dir / "mistake-bank"
            bank.mkdir(parents=True)
            raw = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
            crop = data_dir / raw["crop_image_ref"]
            crop.parent.mkdir(parents=True)
            crop.write_bytes(PNG_1X1)
            (bank / "math.json").write_text(json.dumps([raw]), encoding="utf-8")

            result = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "mistake_explanation",
                "--wrong-question-id",
                "math-0001",
                "--now",
                "2026-07-16T12:00:00+08:00",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "waiting_for_agent")
            self.assertEqual(payload["current_step"], "generate_explanation")
            self.assertEqual(
                payload["next_action"]["required_output_schema"],
                "explanation_draft.v2",
            )
            self.assertEqual(
                payload["next_action"]["input_refs"],
                [str(crop.resolve())],
            )
            prompt = Path(payload["next_action"]["instructions_ref"]).read_text(encoding="utf-8")
            self.assertIn("math-0001", prompt)
            self.assertIn("crop_image_path", prompt)
            run = json.loads(
                (
                    data_dir
                    / "workflows"
                    / payload["workflow_id"]
                    / "run.json"
                ).read_text(encoding="utf-8")
            )
            task = run["performance_metrics"]["agent_tasks"][0]
            self.assertEqual(task["task_type"], "native_vision")
            self.assertEqual(task["image_count"], 1)
            self.assertEqual(task["image_bytes"], len(PNG_1X1))

    def test_explanation_workflow_can_render_when_xiaohei_generation_is_unavailable(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            bank = data_dir / "mistake-bank"
            bank.mkdir(parents=True)
            raw = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
            crop = data_dir / raw["crop_image_ref"]
            crop.parent.mkdir(parents=True)
            crop.write_bytes(PNG_1X1)
            (bank / "math.json").write_text(json.dumps([raw]), encoding="utf-8")
            started = json.loads(
                self.run_workflow(
                    "start",
                    "--data-dir",
                    str(data_dir),
                    "--kind",
                    "mistake_explanation",
                    "--wrong-question-id",
                    "math-0001",
                    "--now",
                    "2026-07-16T12:00:00+08:00",
                ).stdout
            )
            draft = root / "explanation-draft.json"
            draft.write_text(
                json.dumps(
                    {
                        "schema_version": "explanation_draft.v2",
                        "summary": "本题要理解两个数量合并。",
                        "visual_evidence": {
                            "crop_reading": "截图中学生把 1+1 写成 3。",
                            "record_consistency": "consistent",
                            "comparison": "截图与记录一致。",
                        },
                        "core_concept_analysis": {
                            "core_knowledge_point": "加法的计数含义",
                            "first_principle": "加法是把两个数量集合合并。",
                            "examiner_intent": "检查学生是否理解数量来源。",
                            "why_this_question_tests_it": "小数字容易诱发猜答案。",
                            "invariant_across_variants": "每个单位都必须有来源。",
                            "extension_to_this_question": "本题只有两个单位。",
                        },
                        "student_reasoning_reconstruction": {
                            "likely_steps": ["学生凭感觉写了 3。"],
                            "misapplied_rule": "没有逐个计数。",
                            "why_it_looked_reasonable": "题目很简单。",
                            "missing_check": "没有检查第三个单位从哪里来。",
                        },
                        "root_cause": "学生没有逐个对应数量。",
                        "solution_summary": "两个单位合并得到 2。",
                        "trap_analysis": {
                            "wrong_vs_right": "错法猜答案；正法数单位。",
                            "method": "逐个计数再写结果。",
                            "common_trap": "题目简单时跳过检查。",
                        },
                        "teaching_sequence": [
                            {
                                "step_id": "step-1",
                                "title": "数清单位",
                                "goal": "确认数量来源。",
                                "teacher_explanation": "一个加一个是两个。",
                                "student_action": "指出两个单位。",
                                "reveal": "答案是 2。",
                            }
                        ],
                        "interactive_checks": [
                            {
                                "check_id": "check-1",
                                "check_kind": "short_answer",
                                "question": "为什么不是 3？",
                                "expected_answer": "因为只有两个单位。",
                                "feedback": "检查单位来源。",
                            }
                        ],
                        "transfer_practice_questions": [
                            {
                                "practice_id": "practice-1",
                                "question": "2+1 等于多少？",
                                "expected_answer": "3",
                                "solution_notes": "两个加一个是三个。",
                                "difficulty_tier": "near_transfer",
                            },
                            {
                                "practice_id": "practice-2",
                                "question": "1+2 等于多少？",
                                "expected_answer": "3",
                                "solution_notes": "一个加两个是三个。",
                                "difficulty_tier": "far_transfer",
                            },
                        ],
                        "dynamic_visual_plan": None,
                        "xiaohei_comic": {
                            "structure_type": "multi-panel-mistake-comic",
                            "core_idea": "小黑从猜答案回到计数。",
                            "prompt": "画一张小黑逐个计数的多格漫画。",
                            "alt_text": "小黑逐个计数。",
                        },
                        "model": {
                            "provider": "native-agent",
                            "model": "agent-vision",
                            "fallback_used": False,
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            waiting = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--agent-output",
                str(draft),
                "--now",
                "2026-07-16T12:01:00+08:00",
            )
            self.assertEqual(waiting.returncode, 0, waiting.stderr or waiting.stdout)
            self.assertEqual(json.loads(waiting.stdout)["current_step"], "generate_xiaohei")

            fallback = self.run_workflow(
                "resume",
                "--data-dir",
                str(data_dir),
                "--workflow-id",
                started["workflow_id"],
                "--skip-optional-asset",
                "--now",
                "2026-07-16T12:02:00+08:00",
            )

            self.assertEqual(fallback.returncode, 0, fallback.stderr)
            completed = json.loads(fallback.stdout)
            self.assertEqual(completed["status"], "completed")
            self.assertIn("skip_xiaohei", completed["completed_steps"])
            page_ref = next(
                item["ref"]
                for item in completed["artifacts"]
                if item["kind"] == "explanation_page"
            )
            self.assertTrue((data_dir / page_ref).is_file())

    def test_knowledge_workflow_waits_only_for_graph_teaching_draft(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            data_dir.mkdir()
            selection = root / "selection.json"
            practice = root / "practice.json"
            selection.write_text(
                json.dumps(
                    {
                        "schema_version": "knowledge_subgraph_selection.v1",
                        "topic_id": "math.demo",
                        "graph_version": "demo-v1",
                        "selected_node_ids": ["pz.math.demo.core"],
                    }
                ),
                encoding="utf-8",
            )
            practice.write_text(
                json.dumps(
                    {
                        "schema_version": "knowledge_practice_selection.v1",
                        "student_tasks": [],
                    }
                ),
                encoding="utf-8",
            )

            result = self.run_workflow(
                "start",
                "--data-dir",
                str(data_dir),
                "--kind",
                "knowledge_courseware",
                "--subject",
                "math",
                "--system-topic",
                "演示知识点",
                "--knowledge-selection",
                str(selection),
                "--knowledge-practice",
                str(practice),
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "waiting_for_agent")
            self.assertEqual(payload["current_step"], "teaching_draft")
            self.assertEqual(
                payload["next_action"]["required_output_schema"],
                "graph_teaching_draft.v1",
            )
            prompt = Path(payload["next_action"]["instructions_ref"]).read_text(encoding="utf-8")
            self.assertIn("graph_teaching_draft.v1", prompt)
            self.assertIn("math.demo", prompt)


if __name__ == "__main__":
    unittest.main()
