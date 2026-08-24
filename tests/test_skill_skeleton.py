from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = ROOT / "skills" / "peter-zhou"


class PeterZhouSkillSkeletonTests(unittest.TestCase):
    def test_navigator_skill_routes_to_focused_subskills(self):
        skill = SKILL_ROOT / "SKILL.md"
        self.assertTrue(skill.exists(), "Peter Zhou navigator skill should exist")

        content = skill.read_text(encoding="utf-8")
        self.assertIn("Peter Zhou", content)
        self.assertRegex(content, re.compile(r"navigator|导航", re.IGNORECASE))

        for subskill in [
            "recognition",
            "mistake-bank",
            "explanation",
            "correction-practice",
            "knowledge-learning",
            "overview",
            "tv-display",
        ]:
            with self.subTest(subskill=subskill):
                self.assertIn(subskill, content)
                self.assertTrue(
                    (SKILL_ROOT / subskill / "SKILL.md").exists(),
                    f"{subskill} subskill should have its own SKILL.md",
                )

    def test_skill_package_excludes_reference_projects_and_local_data(self):
        skillignore = SKILL_ROOT / ".skillignore"
        self.assertTrue(skillignore.exists(), "skill package should define exclusions")

        content = skillignore.read_text(encoding="utf-8")
        for pattern in [
            ".reference-projects/",
            "data/",
            "tmp/",
            "recognition-runs/",
            "rendered-pages/",
            "mistake-crops/",
            "correction-paper-runs/",
        ]:
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, content)

    def test_audited_knowledge_graph_source_data_is_not_ignored(self):
        required = [
            SKILL_ROOT / "references" / "knowledge-graph-source" / "os-taxonomy" / "data" / "manifest.json",
            SKILL_ROOT
            / "references"
            / "knowledge-graph-source"
            / "k12-kgraph"
            / "data"
            / "subject_specific_KG"
            / "math.json",
            SKILL_ROOT
            / "references"
            / "knowledge-graph-source"
            / "k12-kgraph"
            / "data"
            / "afterclass_exercises"
            / "math_8a_rjb.json",
        ]
        for path in required:
            with self.subTest(path=path):
                self.assertTrue(path.is_file())
                ignored = subprocess.run(
                    ["git", "check-ignore", "-q", str(path)],
                    cwd=ROOT,
                    check=False,
                )
                self.assertEqual(ignored.returncode, 1, f"packaged source asset is ignored: {path}")

    def test_doctor_reports_capabilities_without_auto_install(self):
        doctor = SKILL_ROOT / "scripts" / "doctor.py"
        result = subprocess.run(
            [sys.executable, str(doctor), "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["skill"], "peter-zhou")
        self.assertFalse(payload["auto_install"])
        self.assertIn("checks", payload)
        self.assertTrue(any(check["name"] == "python" for check in payload["checks"]))
        self.assertTrue(any(check["name"] == "pillow" for check in payload["checks"]))
        self.assertTrue(any(check["name"] == "reportlab" for check in payload["checks"]))
        self.assertTrue(any(check["name"] == "pdf-font" for check in payload["checks"]))
        self.assertFalse(any(check["name"] == "ssh-client" for check in payload["checks"]))
        self.assertFalse(any(check["name"] == "scp-client" for check in payload["checks"]))

    def test_doctor_uses_configured_pdf_renderer_when_it_is_not_on_path(self):
        doctor = SKILL_ROOT / "scripts" / "doctor.py"
        with tempfile.TemporaryDirectory() as temp_dir:
            renderer = Path(temp_dir) / "pdftoppm"
            renderer.touch()
            env = {
                **os.environ,
                "PATH": "/usr/bin:/bin",
                "PETER_ZHOU_PDFTOPPM": str(renderer),
            }
            result = subprocess.run(
                [
                    sys.executable,
                    str(doctor),
                    "--workflow",
                    "paper_recognition_batch",
                    "--json",
                ],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        renderer_check = next(
            check for check in payload["checks"] if check["name"] == "pdf-renderer"
        )
        self.assertTrue(renderer_check["ok"])
        self.assertEqual(renderer_check["detail"], str(renderer))

    def test_doctor_reports_the_configured_adb_for_tv_display_without_installing_it(self):
        doctor = SKILL_ROOT / "scripts" / "doctor.py"
        with tempfile.TemporaryDirectory() as temp_dir:
            adb = Path(temp_dir) / "adb"
            adb.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            adb.chmod(0o755)
            env = {
                **os.environ,
                "PATH": "/usr/bin:/bin",
                "PETER_ZHOU_ADB": str(adb),
            }
            result = subprocess.run(
                [
                    sys.executable,
                    str(doctor),
                    "--workflow",
                    "tv_display",
                    "--json",
                ],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["auto_install"])
        adb_check = next(
            check for check in payload["checks"] if check["name"] == "android-platform-tools"
        )
        self.assertTrue(adb_check["ok"])
        self.assertEqual(adb_check["detail"], str(adb.resolve()))

    def test_smoke_test_exercises_deterministic_workflow(self):
        smoke_test = SKILL_ROOT / "scripts" / "smoke_test.py"
        result = subprocess.run(
            [sys.executable, str(smoke_test), "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["overview"]["total_wrong_count"], 1)
        self.assertTrue(payload["correction_paper_id"].startswith("correction-paper-"))
        self.assertGreaterEqual(payload["knowledge_graph_source_asset_count"], 12)
        self.assertEqual(payload["knowledge_graph_seed_counts"]["nodes"], 557)
        self.assertEqual(payload["chat_dashboard_schema"], "peter_zhou_chat_dashboard.v1")
        self.assertGreaterEqual(payload["chat_dashboard_action_count"], 4)

    def test_navigator_documents_guardrails_for_future_agents(self):
        content = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")

        for phrase in [
            "docs/agents/REFERENCE_ADAPTATION.md",
            "doctor.py",
            "runtime_config.py init",
            "runtime_config.py refresh",
        ]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)

        private_assumptions = [
            "dev" + "-hosts",
            "D:" + "\\deli",
            "k9" + "_source_sync.py",
            "Mac" + "Book",
        ]
        for private_assumption in private_assumptions:
            with self.subTest(private_assumption=private_assumption):
                self.assertNotIn(private_assumption, content)

    def test_navigator_documents_pure_skill_first_install_path(self):
        content = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")

        for phrase in [
            "pure skill",
            "npm",
            "doctor.py --json",
            "smoke_test.py --json",
            "learning_profile.py interview-prompt",
            "learning_profile.py upsert",
        ]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)

    def test_navigator_opens_live_chat_dashboard_for_general_use_and_status(self):
        content = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        overview = (SKILL_ROOT / "overview" / "SKILL.md").read_text(encoding="utf-8")
        metadata = (SKILL_ROOT / "agents" / "openai.yaml").read_text(encoding="utf-8")

        for phrase in [
            "chat_dashboard.py",
            "开始使用",
            "查看状态",
            "检查待入库试卷",
            "处理待入库试卷",
            "回复编号",
            "直接路由",
        ]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, content)
        self.assertIn("chat_dashboard.py", overview)
        self.assertIn("$peter-zhou", metadata)
        self.assertIn("学习驾驶舱", metadata)

    def test_navigator_routes_confirmed_product_problems_to_github_issues(self):
        navigator = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        reporting_path = SKILL_ROOT / "references" / "issue-reporting.md"

        self.assertTrue(reporting_path.is_file())
        self.assertIn("issue-reporting.md", navigator)
        reporting = reporting_path.read_text(encoding="utf-8")
        for phrase in [
            "用户确认",
            "gh issue list",
            "gh issue create",
            "needs-triage",
            "不得上传",
            "提交后",
        ]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, reporting)

    def test_standalone_skill_copy_passes_doctor_and_smoke(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            installed = Path(temp_dir) / "peter-zhou"
            shutil.copytree(
                SKILL_ROOT,
                installed,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )

            doctor = subprocess.run(
                [sys.executable, str(installed / "scripts" / "doctor.py"), "--json"],
                cwd=installed,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(doctor.returncode, 0, doctor.stderr)
            self.assertEqual(json.loads(doctor.stdout)["status"], "ok")

            smoke = subprocess.run(
                [sys.executable, str(installed / "scripts" / "smoke_test.py"), "--json"],
                cwd=installed,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(smoke.returncode, 0, smoke.stderr)
            self.assertEqual(json.loads(smoke.stdout)["status"], "ok")


if __name__ == "__main__":
    unittest.main()
