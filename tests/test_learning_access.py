from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from http.server import ThreadingHTTPServer
from tests.test_dlna_notice import FakeRendererHandler
from tests.test_ikuai_control import FakeIKuaiHandler


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "peter-zhou" / "scripts" / "learning_access.py"
sys.path.insert(0, str(SCRIPT.parent))
from learning_access import refresh as internal_refresh
RAW_FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "raw_mistake.json"
)


class LearningAccessTests(unittest.TestCase):
    def test_cli_rejects_caller_supplied_grading_points(self):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "refresh",
                "--config",
                "private-config.json",
                "--at",
                "2026-08-25T08:00:00+08:00",
                "--trigger",
                "grading",
                "--adapter",
                "ikuai",
                "--awarded-points",
                "10",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid choice", result.stderr)

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_cli_with_env(
        self, env: dict[str, str], *args: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def write_processed_submission(
        self,
        data_dir: Path,
        submission_id: str,
        processed_at: str,
        points: list[float],
    ) -> None:
        path = data_dir / "answer-submissions" / "processed" / f"{submission_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "schema_version": "answer_submission_processed.v1",
                    "processed_at": processed_at,
                    "grading_summary": {
                        "items": [
                            {
                                "mastery_changes": [
                                    {
                                        "wrong_question_id": f"math-{index + 1:04d}",
                                        "points_awarded": point,
                                    }
                                    for index, point in enumerate(points)
                                ]
                            }
                        ]
                    },
                }
            ),
            encoding="utf-8",
        )

    def write_mastery_score(self, data_dir: Path, score: int) -> None:
        record = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        record["wrong_question_id"] = "math-0001"
        record["correction"]["original_attempt_count"] = score
        record["correction"]["original_correct_count"] = score
        path = data_dir / "mistake-bank" / "math.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([record], ensure_ascii=False), encoding="utf-8")

    def write_config(self, root: Path, data_dir: Path) -> Path:
        source_dir = root / "papers"
        source_dir.mkdir()
        config_path = root / "config.json"
        config_path.write_text(
            json.dumps(
                {
                    "schema_version": "peter_zhou_runtime_config.v1",
                    "data_dir": str(data_dir),
                    "source": {
                        "type": "local",
                        "directory": str(source_dir),
                    },
                    "home_control": {
                        "schema_version": "peter_zhou_home_control_config.v1",
                        "enabled": True,
                        "timezone": "Asia/Shanghai",
                        "daily_mastery_threshold": 10.0,
                        "services": [
                            {
                                "service_key": "bilibili",
                                "scope": "whole_lan",
                                "ikuai_rule_id": "PZ_BLOCK_BILIBILI",
                            },
                            {
                                "service_key": "delta_force",
                                "scope": "whole_lan",
                                "ikuai_rule_id": "PZ_BLOCK_DELTA_FORCE",
                            },
                        ],
                    },
                }
            ),
            encoding="utf-8",
        )
        return config_path

    def test_evaluate_unlocks_all_whole_lan_services_at_ten_daily_mastery_points(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            config_path = self.write_config(root, data_dir)
            self.write_mastery_score(data_dir, 20)

            baseline = self.run_cli(
                "evaluate",
                "--config",
                str(config_path),
                "--at", "2026-07-24T08:00:00+08:00",
                "--json",
            )
            self.assertEqual(baseline.returncode, 0, baseline.stderr)
            self.assertEqual(json.loads(baseline.stdout)["daily_mastery_delta"], 0.0)

            self.write_mastery_score(data_dir, 29)
            locked = self.run_cli(
                "evaluate",
                "--config",
                str(config_path),
                "--at", "2026-07-24T20:00:00+08:00",
                "--json",
            )
            self.assertEqual(locked.returncode, 0, locked.stderr)
            locked_decision = json.loads(locked.stdout)
            self.assertEqual(locked_decision["daily_mastery_delta"], 9.0)
            self.assertEqual(locked_decision["total_mastery_score"], 29.0)
            self.assertEqual(locked_decision["day_start_mastery_score"], 20.0)
            self.assertEqual(locked_decision["remaining_points"], 1.0)
            self.assertEqual(locked_decision["desired_state"], "locked")
            self.assertEqual(
                {service["scope"] for service in locked_decision["services"]},
                {"whole_lan"},
            )
            self.assertTrue(
                all(
                    service["desired_access"] == "blocked"
                    for service in locked_decision["services"]
                )
            )

            self.write_mastery_score(data_dir, 30)
            unlocked = self.run_cli(
                "evaluate",
                "--config",
                str(config_path),
                "--at",
                "2026-07-24T20:02:00+08:00",
                "--json",
            )

            self.assertEqual(unlocked.returncode, 0, unlocked.stderr)
            unlocked_decision = json.loads(unlocked.stdout)
            self.assertEqual(unlocked_decision["daily_mastery_delta"], 10.0)
            self.assertEqual(unlocked_decision["remaining_points"], 0.0)
            self.assertEqual(unlocked_decision["desired_state"], "unlocked")
            state = json.loads(
                (data_dir / "home-control" / "learning-access-state.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(state["local_date"], "2026-07-24")
            self.assertEqual(state["day_start_mastery_score"], 20.0)
            self.assertEqual(state["last_total_mastery_score"], 30.0)
            self.assertTrue(
                all(
                    service["desired_access"] == "allowed"
                    for service in unlocked_decision["services"]
                )
            )

    def test_fake_reconcile_is_idempotent_and_rejects_rules_outside_config_allowlist(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            config_path = self.write_config(root, data_dir)
            self.write_mastery_score(data_dir, 0)
            baseline = self.run_cli(
                "evaluate",
                "--config",
                str(config_path),
                "--at",
                "2026-07-24T09:00:00+08:00",
                "--json",
            )
            self.assertEqual(baseline.returncode, 0, baseline.stderr)
            self.write_mastery_score(data_dir, 10)
            evaluated = self.run_cli(
                "evaluate",
                "--config",
                str(config_path),
                "--at",
                "2026-07-24T20:00:00+08:00",
                "--json",
            )
            self.assertEqual(evaluated.returncode, 0, evaluated.stderr)
            decision_path = root / "decision.json"
            decision_path.write_text(evaluated.stdout, encoding="utf-8")
            state_path = root / "fake-ikuai-state.json"
            state_path.write_text(
                json.dumps(
                    {
                        "schema_version": "home_control_fake_state.v1",
                        "rules": {
                            "PZ_BLOCK_BILIBILI": True,
                            "PZ_BLOCK_DELTA_FORCE": True,
                        },
                    }
                ),
                encoding="utf-8",
            )

            applied = self.run_cli(
                "reconcile",
                "--config",
                str(config_path),
                "--decision",
                str(decision_path),
                "--adapter",
                "fake",
                "--state-file",
                str(state_path),
                "--json",
            )

            self.assertEqual(applied.returncode, 0, applied.stderr)
            result = json.loads(applied.stdout)
            self.assertEqual(result["status"], "verified")
            self.assertEqual(
                result["changed_rule_ids"],
                ["PZ_BLOCK_BILIBILI", "PZ_BLOCK_DELTA_FORCE"],
            )
            self.assertEqual(
                json.loads(state_path.read_text(encoding="utf-8"))["rules"],
                {
                    "PZ_BLOCK_BILIBILI": False,
                    "PZ_BLOCK_DELTA_FORCE": False,
                },
            )

            replayed = self.run_cli(
                "reconcile",
                "--config",
                str(config_path),
                "--decision",
                str(decision_path),
                "--adapter",
                "fake",
                "--state-file",
                str(state_path),
                "--json",
            )
            self.assertEqual(replayed.returncode, 0, replayed.stderr)
            self.assertEqual(json.loads(replayed.stdout)["changed_rule_ids"], [])

            unsafe = json.loads(decision_path.read_text(encoding="utf-8"))
            unsafe["services"].append(
                {
                    "service_key": "unknown",
                    "scope": "whole_lan",
                    "ikuai_rule_id": "PZ_BLOCK_EVERYTHING",
                    "desired_access": "blocked",
                }
            )
            unsafe_path = root / "unsafe-decision.json"
            unsafe_path.write_text(json.dumps(unsafe), encoding="utf-8")
            before = state_path.read_text(encoding="utf-8")

            rejected = self.run_cli(
                "reconcile",
                "--config",
                str(config_path),
                "--decision",
                str(unsafe_path),
                "--adapter",
                "fake",
                "--state-file",
                str(state_path),
                "--json",
            )

            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("outside configured allowlist", rejected.stderr)
            self.assertEqual(state_path.read_text(encoding="utf-8"), before)

    def test_fake_reconcile_supports_services_sharing_one_physical_rule(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            config_path = self.write_config(root, data_dir)
            config = json.loads(config_path.read_text(encoding="utf-8"))
            for service in config["home_control"]["services"]:
                service["ikuai_rule_id"] = "PZ_BLOCK_ENTERTAINMENT"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            decision_result = self.run_cli(
                "evaluate",
                "--config",
                str(config_path),
                "--at",
                "2026-08-25T08:00:00+08:00",
                "--json",
            )
            self.assertEqual(decision_result.returncode, 0, decision_result.stderr)
            decision_path = root / "decision.json"
            decision_path.write_text(decision_result.stdout, encoding="utf-8")
            state_path = root / "fake-state.json"
            state_path.write_text(
                json.dumps(
                    {
                        "schema_version": "home_control_fake_state.v1",
                        "rules": {"PZ_BLOCK_ENTERTAINMENT": True},
                    }
                ),
                encoding="utf-8",
            )

            result = self.run_cli(
                "reconcile",
                "--config",
                str(config_path),
                "--decision",
                str(decision_path),
                "--adapter",
                "fake",
                "--state-file",
                str(state_path),
                "--json",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(
                payload["verified_rules"], {"PZ_BLOCK_ENTERTAINMENT": True}
            )

    def test_grading_refresh_never_relocks_but_keyword_refresh_applies_full_policy(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            config_path = self.write_config(root, data_dir)
            self.write_mastery_score(data_dir, 20)
            initialized = self.run_cli(
                "evaluate",
                "--config", str(config_path),
                "--at", "2026-07-24T20:00:00+08:00",
                "--json",
            )
            self.assertEqual(initialized.returncode, 0, initialized.stderr)
            state_path = root / "fake-ikuai-state.json"
            state_path.write_text(
                json.dumps(
                    {
                        "schema_version": "home_control_fake_state.v1",
                        "rules": {
                            "PZ_BLOCK_BILIBILI": False,
                            "PZ_BLOCK_DELTA_FORCE": False,
                        },
                    }
                ),
                encoding="utf-8",
            )

            grading_result = internal_refresh(
                config_path,
                "2026-07-25T08:00:00+08:00",
                "grading",
                "fake",
                state_path,
            )

            self.assertEqual(grading_result["decision"]["desired_state"], "locked")
            self.assertEqual(grading_result["control"]["status"], "skipped")
            self.assertEqual(
                json.loads(state_path.read_text(encoding="utf-8"))["rules"],
                {
                    "PZ_BLOCK_BILIBILI": False,
                    "PZ_BLOCK_DELTA_FORCE": False,
                },
            )

            keyword = self.run_cli(
                "refresh",
                "--config", str(config_path),
                "--trigger", "keyword",
                "--adapter", "fake",
                "--state-file", str(state_path),
                "--at", "2026-07-25T08:01:00+08:00",
                "--json",
            )

            self.assertEqual(keyword.returncode, 0, keyword.stderr)
            keyword_result = json.loads(keyword.stdout)
            self.assertEqual(
                keyword_result["control"]["changed_rule_ids"],
                ["PZ_BLOCK_BILIBILI", "PZ_BLOCK_DELTA_FORCE"],
            )
            self.assertEqual(
                json.loads(state_path.read_text(encoding="utf-8"))["rules"],
                {
                    "PZ_BLOCK_BILIBILI": True,
                    "PZ_BLOCK_DELTA_FORCE": True,
                },
            )

    def test_grading_refresh_unlocks_the_bound_real_ikuai_rule(self):
        FakeIKuaiHandler.errors = []
        FakeIKuaiHandler.rule_present = True
        FakeIKuaiHandler.rule_enabled = True
        FakeIKuaiHandler.write_actions = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeIKuaiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                data_dir = root / "data"
                config_path = self.write_config(root, data_dir)
                config = json.loads(config_path.read_text(encoding="utf-8"))
                for service in config["home_control"]["services"]:
                    service["ikuai_rule_id"] = "PZ_BLOCK_GAME"
                config["home_control"]["router"] = {
                    "type": "ikuai_local_api",
                    "base_url": f"http://127.0.0.1:{server.server_port}",
                    "username": "admin",
                    "credential": {
                        "type": "environment",
                        "name": "TEST_IKUAI_PASSWORD",
                    },
                    "rule_bindings": [
                        {
                            "rule_id": "PZ_BLOCK_GAME",
                            "func_name": "acl_l7",
                            "tag_name": "game",
                        }
                    ],
                }
                config_path.write_text(json.dumps(config), encoding="utf-8")
                self.write_mastery_score(data_dir, 10)

                with patch.dict(
                    os.environ, {"TEST_IKUAI_PASSWORD": "test-secret"}
                ):
                    payload = internal_refresh(
                        config_path,
                        "2026-07-24T20:00:00+08:00",
                        "grading",
                        "ikuai",
                        None,
                        10.0,
                    )

            self.assertEqual(payload["decision"]["daily_mastery_delta"], 10.0)
            self.assertEqual(payload["control"]["changed_rule_ids"], ["PZ_BLOCK_GAME"])
            self.assertEqual(payload["control"]["verified_rules"], {"PZ_BLOCK_GAME": False})
            self.assertEqual(FakeIKuaiHandler.write_actions, ["down"])
            self.assertEqual(FakeIKuaiHandler.errors, [])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_refresh_notifies_dlna_only_when_access_rules_change(self):
        FakeRendererHandler.actions = []
        FakeRendererHandler.notice_bytes = b""
        FakeRendererHandler.current_uri = ""
        FakeRendererHandler.transport_state = "STOPPED"
        renderer = ThreadingHTTPServer(("127.0.0.1", 0), FakeRendererHandler)
        renderer_thread = threading.Thread(target=renderer.serve_forever, daemon=True)
        renderer_thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                data_dir = root / "data"
                config_path = self.write_config(root, data_dir)
                config = json.loads(config_path.read_text(encoding="utf-8"))
                config["home_control"]["notifier"] = {
                    "type": "dlna",
                    "host": "127.0.0.1",
                    "display_seconds": 1,
                }
                config_path.write_text(json.dumps(config), encoding="utf-8")
                self.write_mastery_score(data_dir, 10)
                state_path = root / "fake-ikuai-state.json"
                state_path.write_text(
                    json.dumps(
                        {
                            "schema_version": "home_control_fake_state.v1",
                            "rules": {
                                "PZ_BLOCK_BILIBILI": True,
                                "PZ_BLOCK_DELTA_FORCE": True,
                            },
                        }
                    ),
                    encoding="utf-8",
                )
                env = {
                    **os.environ,
                    "PETER_ZHOU_DLNA_DESCRIPTION_URL": (
                        f"http://127.0.0.1:{renderer.server_port}/device.xml"
                    ),
                }

                with patch.dict(os.environ, env, clear=False):
                    first_payload = internal_refresh(
                        config_path,
                        "2026-07-24T20:00:00+08:00",
                        "grading",
                        "fake",
                        state_path,
                        10.0,
                    )
                    replay_payload = internal_refresh(
                        config_path,
                        "2026-07-24T20:01:00+08:00",
                        "grading",
                        "fake",
                        state_path,
                    )

            self.assertEqual(first_payload["control"]["notification"]["status"], "verified")
            self.assertTrue(FakeRendererHandler.notice_bytes.startswith(b"\x89PNG"))
            action_count = len(FakeRendererHandler.actions)
            self.assertEqual(replay_payload["control"]["notification"]["status"], "skipped")
            self.assertEqual(
                replay_payload["control"]["notification"]["reason_code"],
                "no_access_transition",
            )
            self.assertEqual(len(FakeRendererHandler.actions), action_count)
        finally:
            renderer.shutdown()
            renderer.server_close()
            renderer_thread.join(timeout=2)

    def test_dlna_failure_does_not_roll_back_a_verified_access_transition(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            config_path = self.write_config(root, data_dir)
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["home_control"]["notifier"] = {
                "type": "dlna",
                "host": "127.0.0.1",
                "display_seconds": 1,
            }
            config_path.write_text(json.dumps(config), encoding="utf-8")
            self.write_mastery_score(data_dir, 10)
            state_path = root / "fake-ikuai-state.json"
            state_path.write_text(
                json.dumps(
                    {
                        "schema_version": "home_control_fake_state.v1",
                        "rules": {
                            "PZ_BLOCK_BILIBILI": True,
                            "PZ_BLOCK_DELTA_FORCE": True,
                        },
                    }
                ),
                encoding="utf-8",
            )

            with patch.dict(
                os.environ,
                {
                    "PETER_ZHOU_DLNA_DESCRIPTION_URL": "http://127.0.0.1:1/device.xml"
                },
            ):
                payload = internal_refresh(
                    config_path,
                    "2026-07-24T20:00:00+08:00",
                    "grading",
                    "fake",
                    state_path,
                    10.0,
                )

            self.assertEqual(payload["control"]["status"], "verified")
            self.assertEqual(payload["control"]["notification"]["status"], "failed")
            self.assertEqual(
                json.loads(state_path.read_text(encoding="utf-8"))["rules"],
                {
                    "PZ_BLOCK_BILIBILI": False,
                    "PZ_BLOCK_DELTA_FORCE": False,
                },
            )

    def test_evaluate_rejects_runtime_config_with_non_allowlisted_rule_name(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            config_path = self.write_config(root, data_dir)
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["home_control"]["services"][0]["ikuai_rule_id"] = "BLOCK_ANYTHING"
            config_path.write_text(json.dumps(config), encoding="utf-8")

            result = self.run_cli(
                "evaluate",
                "--config",
                str(config_path),
                "--at",
                "2026-07-24T20:00:00+08:00",
                "--json",
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("PZ_ allowlist", result.stderr)


if __name__ == "__main__":
    unittest.main()
