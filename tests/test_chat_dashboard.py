from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "skills" / "peter-zhou" / "scripts" / "chat_dashboard.py"
RAW_FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "raw_mistake.json"
)
SOURCE_FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "source_document.json"
)


class ChatDashboardTests(unittest.TestCase):
    def run_dashboard(
        self,
        data_dir: Path,
        *extra: str,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(DASHBOARD),
                "--data-dir",
                str(data_dir),
                "--top-n",
                "3",
                *extra,
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

    def prepare_data(self, root: Path) -> Path:
        data_dir = root / "data"
        mistake_dir = data_dir / "mistake-bank"
        mistake_dir.mkdir(parents=True)

        mastered = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        mastered["wrong_question_id"] = "math-0001"
        mastered["correction"]["original_correct_count"] = 1
        unmastered = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        unmastered["wrong_question_id"] = "math-0002"
        unmastered["question_number"] = "2"
        (mistake_dir / "math.json").write_text(
            json.dumps([mastered, unmastered], ensure_ascii=False),
            encoding="utf-8",
        )

        source = json.loads(SOURCE_FIXTURE.read_text(encoding="utf-8"))
        source.update(
            {
                "status": "processed",
                "paper_name": "数学练习",
                "processed_at": "2026-07-12T09:00:00+08:00",
            }
        )
        pending = json.loads(SOURCE_FIXTURE.read_text(encoding="utf-8"))
        pending.update(
            {
                "file_name": "IMG_20260712_pending.pdf",
                "paper_id": "20260712-pending",
                "paper_date": "2026-07-12",
                "status": "new",
            }
        )
        (data_dir / "source-documents.json").write_text(
            json.dumps([source, pending], ensure_ascii=False),
            encoding="utf-8",
        )
        return data_dir

    def test_populated_dashboard_is_compact_chat_markdown(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))

            result = self.run_dashboard(data_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            markdown = result.stdout
            self.assertIn("🧭 Peter Zhou 学习驾驶舱", markdown)
            self.assertIn("错题 **2**", markdown)
            self.assertIn("已掌握 **1**", markdown)
            self.assertIn("掌握总分 **1**", markdown)
            self.assertIn("学习进度 **50%**", markdown)
            self.assertIn("📐 数学", markdown)
            self.assertIn("integer addition", markdown)
            self.assertIn("📥 待入库 **1**", markdown)
            self.assertIn("📥 待审核试卷 **1** 份", markdown)
            self.assertIn("1. 📥 处理待入库试卷", markdown)
            self.assertIn("2. ✅ 审核待确认试卷", markdown)
            self.assertIn("3. 📝 生成订正卷", markdown)
            self.assertIn("⏱ 今日 10 分钟复习", markdown)
            self.assertIn("回复编号或直接说出操作", markdown)
            self.assertLess(len(markdown.splitlines()), 40)

            dashboard = json.loads(self.run_dashboard(data_dir, "--json").stdout)
            self.assertEqual(dashboard["markdown"], markdown)
            self.assertEqual(dashboard["overview"]["total_mastery_score"], 1.0)
            correction = next(
                action
                for action in dashboard["actions"]
                if action["action_id"] == "generate_correction_paper"
            )
            self.assertEqual(correction["workflow_kind"], "correction_paper")
            self.assertEqual(correction["execution"]["kind"], "workflow")
            self.assertEqual(
                correction["execution"]["argv"],
                [
                    "python3",
                    "skills/peter-zhou/scripts/workflow.py",
                    "start",
                    "--data-dir",
                    str(data_dir.resolve()),
                    "--kind",
                    "correction_paper",
                    "--json",
                ],
            )
            self.assertEqual(correction["prompt"], "按掌握度从低到高生成订正卷")

    def test_dashboard_reads_learning_access_progress_without_router_calls(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_data(root)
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
                            "daily_mastery_threshold": 10.0,
                            "services": [
                                {
                                    "service_key": "entertainment",
                                    "scope": "whole_lan",
                                    "ikuai_rule_id": "PZ_BLOCK_ENTERTAINMENT",
                                }
                            ],
                        },
                    }
                ),
                encoding="utf-8",
            )
            state_dir = data_dir / "home-control"
            state_dir.mkdir()
            (state_dir / "learning-access-state.json").write_text(
                json.dumps(
                    {
                        "schema_version": "learning_access_state.v1",
                        "local_date": "2026-08-25",
                        "day_start_mastery_score": 0.0,
                        "last_total_mastery_score": 1.0,
                        "updated_at": "2026-08-25T07:00:00+08:00",
                    }
                ),
                encoding="utf-8",
            )
            (state_dir / "home-control-state.json").write_text(
                json.dumps(
                    {
                        "schema_version": "home_control_state.v1",
                        "last_verified_state": "locked",
                        "last_verified_at": "2026-08-25T07:00:00+08:00",
                        "last_control_status": "verified",
                    }
                ),
                encoding="utf-8",
            )

            result = self.run_dashboard(
                data_dir,
                "--at",
                "2026-08-25T08:00:00+08:00",
                "--json",
                env={**os.environ, "PETER_ZHOU_CONFIG": str(config_path)},
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            dashboard = json.loads(result.stdout)
            self.assertEqual(dashboard["learning_access"]["daily_mastery_delta"], 1.0)
            self.assertEqual(dashboard["learning_access"]["remaining_points"], 9.0)
            self.assertEqual(
                dashboard["learning_access"]["last_verified_state"], "locked"
            )
            self.assertIn("今日解锁进度 **1/10**", dashboard["markdown"])
            self.assertIn("上次验证 **阻断中**", dashboard["markdown"])
            html_path = root / "dashboard" / "minecraft" / "index.html"
            rendered = self.run_dashboard(
                data_dir,
                "--at",
                "2026-08-25T08:00:00+08:00",
                "--minecraft-html",
                str(html_path),
                env={**os.environ, "PETER_ZHOU_CONFIG": str(config_path)},
            )
            self.assertEqual(rendered.returncode, 0, rendered.stderr)
            markup = html_path.read_text(encoding="utf-8")
            self.assertIn("今日解锁 1/10", markup)
            self.assertIn("网络状态 阻断中", markup)

    def test_empty_dashboard_starts_with_onboarding_actions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"

            result = self.run_dashboard(data_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("错题库还是空的", result.stdout)
            self.assertIn("📥 待入库 **0**", result.stdout)
            self.assertIn("🔄 检查待入库试卷", result.stdout)
            self.assertIn("📷 识别新试卷", result.stdout)
            self.assertIn("🪪 初始化学习档案", result.stdout)
            dashboard = json.loads(self.run_dashboard(data_dir, "--json").stdout)
            refresh = next(
                action
                for action in dashboard["actions"]
                if action["action_id"] == "refresh_sources"
            )
            self.assertIsNone(refresh["workflow_kind"])
            self.assertEqual(refresh["execution"]["kind"], "script")
            self.assertEqual(
                refresh["execution"]["argv"],
                [
                    "python3",
                    "skills/peter-zhou/scripts/runtime_config.py",
                    "refresh",
                    "--json",
                ],
            )

    def test_pending_prepared_sources_use_one_batch_workflow_action(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            manifest_dir = data_dir / "source-manifests"
            manifest_dir.mkdir()
            manifest_path = manifest_dir / "20260712-pending.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "paper_id": "20260712-pending",
                        "source_file_name": "IMG_20260712_pending.pdf",
                    }
                ),
                encoding="utf-8",
            )

            dashboard = json.loads(self.run_dashboard(data_dir, "--json").stdout)
            action = next(
                item
                for item in dashboard["actions"]
                if item["action_id"] == "process_pending_sources"
            )

            self.assertEqual(action["workflow_kind"], "paper_recognition_batch")
            self.assertEqual(action["execution"]["kind"], "workflow")
            self.assertEqual(
                action["execution"]["argv"],
                [
                    "python3",
                    "skills/peter-zhou/scripts/workflow.py",
                    "start",
                    "--data-dir",
                    str(data_dir.resolve()),
                    "--kind",
                    "paper_recognition_batch",
                    "--source-manifest",
                    str(manifest_path.resolve()),
                    "--json",
                ],
            )

    def test_dashboard_marks_questions_reopened_by_latest_wrong_redo(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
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

            result = self.run_dashboard(data_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("🔁 再次订正 **1**", result.stdout)

    def test_dashboard_links_only_existing_local_assets(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            pdf_path = data_dir / "correction-papers" / "files" / "correction-paper-0001.pdf"
            pdf_path.parent.mkdir(parents=True)
            pdf_path.write_bytes(b"%PDF-1.4\n")
            (pdf_path.parent.parent / "index.json").write_text(
                json.dumps(
                    [
                        {
                            "correction_paper_id": "correction-paper-0001",
                            "generated_at": "2026-07-12T10:00:00+08:00",
                            "status": "generated",
                            "source_wrong_question_ids": ["math-0002"],
                            "practice_question_ids": [],
                            "output_pdf_ref": "correction-papers/files/correction-paper-0001.pdf",
                            "contains_answers": False,
                            "answer_attempts": [],
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            result = self.run_dashboard(data_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("📎 最近资产", result.stdout)
            self.assertIn(f"]({pdf_path.resolve()})", result.stdout)

            pdf_path.unlink()
            without_file = self.run_dashboard(data_dir)
            self.assertEqual(without_file.returncode, 0, without_file.stderr)
            self.assertNotIn("📎 最近资产", without_file.stdout)

    def test_dashboard_discovers_only_validated_courseware_with_existing_html(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            valid_dir = data_dir / "knowledge-modules" / "math" / "topic-123456789abc"
            valid_dir.mkdir(parents=True)
            valid_html = valid_dir / "courseware.html"
            valid_html.write_text("<!doctype html><title>幂等于 1</title>", encoding="utf-8")
            (valid_dir / "courseware-metadata.json").write_text(
                json.dumps(
                    {
                        "module_id": "knowledge-module-math-topic-123456789abc",
                        "subject": "math",
                        "system_topic": "幂等于 1 的条件与分类讨论",
                        "html_ref": "knowledge-modules/math/topic-123456789abc/courseware.html",
                        "generated_at": "2026-07-13T20:00:00+08:00",
                        "status": "rendered_and_validated",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            unvalidated_dir = data_dir / "knowledge-modules" / "math" / "topic-aaaaaaaaaaaa"
            unvalidated_dir.mkdir(parents=True)
            (unvalidated_dir / "courseware.html").write_text("old", encoding="utf-8")
            (unvalidated_dir / "courseware-metadata.json").write_text(
                json.dumps(
                    {
                        "module_id": "knowledge-module-math-topic-aaaaaaaaaaaa",
                        "subject": "math",
                        "system_topic": "未通过校验的课程",
                        "html_ref": "knowledge-modules/math/topic-aaaaaaaaaaaa/courseware.html",
                        "generated_at": "2026-07-14T20:00:00+08:00",
                        "status": "rendered",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            missing_html_dir = data_dir / "knowledge-modules" / "math" / "topic-bbbbbbbbbbbb"
            missing_html_dir.mkdir(parents=True)
            (missing_html_dir / "courseware-metadata.json").write_text(
                json.dumps(
                    {
                        "module_id": "knowledge-module-math-topic-bbbbbbbbbbbb",
                        "subject": "math",
                        "system_topic": "文件缺失课程",
                        "html_ref": "knowledge-modules/math/topic-bbbbbbbbbbbb/courseware.html",
                        "generated_at": "2026-07-15T20:00:00+08:00",
                        "status": "rendered_and_validated",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            outside_html = data_dir.parent / "outside.html"
            outside_html.write_text("must not be linked", encoding="utf-8")
            escaped_dir = data_dir / "knowledge-modules" / "math" / "topic-cccccccccccc"
            escaped_dir.mkdir(parents=True)
            (escaped_dir / "courseware-metadata.json").write_text(
                json.dumps(
                    {
                        "module_id": "knowledge-module-math-topic-cccccccccccc",
                        "subject": "math",
                        "system_topic": "越界课程",
                        "html_ref": "../outside.html",
                        "generated_at": "2026-07-16T20:00:00+08:00",
                        "status": "rendered_and_validated",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            json_result = self.run_dashboard(data_dir, "--json")
            self.assertEqual(json_result.returncode, 0, json_result.stderr)
            dashboard = json.loads(json_result.stdout)
            self.assertEqual(dashboard["knowledge_module_count"], 1)
            self.assertEqual(
                [item["system_topic"] for item in dashboard["knowledge_modules"]],
                ["幂等于 1 的条件与分类讨论"],
            )
            self.assertEqual(dashboard["knowledge_modules"][0]["storage_scope"], "runtime_data")

            markdown_result = self.run_dashboard(data_dir)
            self.assertEqual(markdown_result.returncode, 0, markdown_result.stderr)
            self.assertIn("🧠 已归档课程", markdown_result.stdout)
            self.assertIn("系统学习：幂等于 1 的条件与分类讨论", markdown_result.stdout)
            self.assertIn(f"]({valid_html.resolve()})", markdown_result.stdout)
            self.assertNotIn("未通过校验的课程", markdown_result.stdout)
            self.assertNotIn("文件缺失课程", markdown_result.stdout)
            self.assertNotIn("越界课程", markdown_result.stdout)

    def test_renders_minecraft_world_dashboard_from_the_same_live_data(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_data(root)
            output_path = root / "preview" / "minecraft-dashboard.html"

            result = self.run_dashboard(
                data_dir,
                "--minecraft-html",
                str(output_path),
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), str(output_path.resolve()))
            markup = output_path.read_text(encoding="utf-8")
            self.assertIn("知识世界", markup)
            self.assertIn("已修复 1 / 2", markup)
            self.assertIn("掌握总分 1", markup)
            self.assertIn("再次订正 0", markup)
            self.assertIn("数学红石矿区", markup)
            self.assertIn("integer addition", markup)
            self.assertIn("今日冒险", markup)
            self.assertIn('data-copy-prompt="开始今日 10 分钟对话订正"', markup)
            self.assertIn('data-copy-prompt="按掌握度从低到高生成订正卷"', markup)
            for action in json.loads(self.run_dashboard(data_dir, "--json").stdout)["actions"]:
                self.assertIn(
                    f'data-copy-prompt="{action["prompt"]}"',
                    markup,
                )
                self.assertIn(
                    f'data-action-id="{action["action_id"]}"',
                    markup,
                )
            self.assertIn("回到 Agent 对话执行", markup)
            self.assertIn("prefers-reduced-motion", markup)
            self.assertIn("--world-panel-height: 340px", markup)
            self.assertIn("height: var(--world-panel-height)", markup)
            self.assertNotIn("{{", markup)
            self.assertNotIn("javascript:", markup)

    def test_minecraft_dashboard_links_only_existing_assets(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_data(root)
            output_path = root / "minecraft-dashboard.html"
            pdf_path = data_dir / "correction-papers" / "files" / "correction-paper-0001.pdf"
            pdf_path.parent.mkdir(parents=True)
            pdf_path.write_bytes(b"%PDF-1.4\n")
            (pdf_path.parent.parent / "index.json").write_text(
                json.dumps(
                    [
                        {
                            "correction_paper_id": "correction-paper-0001",
                            "generated_at": "2026-07-12T10:00:00+08:00",
                            "status": "generated",
                            "source_wrong_question_ids": ["math-0002"],
                            "practice_question_ids": [],
                            "output_pdf_ref": "correction-papers/files/correction-paper-0001.pdf",
                            "contains_answers": False,
                            "answer_attempts": [],
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            result = self.run_dashboard(data_dir, "--minecraft-html", str(output_path))

            self.assertEqual(result.returncode, 0, result.stderr)
            markup = output_path.read_text(encoding="utf-8")
            self.assertIn(pdf_path.resolve().as_uri(), markup)

            pdf_path.unlink()
            result = self.run_dashboard(data_dir, "--minecraft-html", str(output_path))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(pdf_path.resolve().as_uri(), output_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
