from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "peter-zhou" / "scripts" / "ikuai_control.py"
LEARNING_ACCESS = ROOT / "skills" / "peter-zhou" / "scripts" / "learning_access.py"


class FakeIKuaiHandler(BaseHTTPRequestHandler):
    errors: list[str] = []
    rule_present = False
    rule_enabled = True
    write_actions: list[str] = []

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        if self.path == "/Action/login":
            expected = {
                "username": "admin",
                "passwd": "2318ed020bcddb328eab6db7800b2f80",
                "pass": "c2FsdF8xMXRlc3Qtc2VjcmV0",
                "remember_password": "",
            }
            if payload != expected:
                self.errors.append(f"unexpected login payload: {payload}")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", "sess_key=fake-session; Path=/")
            self.end_headers()
            self.wfile.write(b'{"Result":10000,"ErrMsg":"Success"}')
            return
        if self.path == "/Action/call":
            if "sess_key=fake-session" not in self.headers.get("Cookie", ""):
                self.errors.append("missing session cookie")
            func_name = payload.get("func_name")
            action = payload.get("action")
            if func_name == "acl_l7" and self.rule_present:
                if action in {"up", "down"}:
                    if payload.get("param") != {"id": 1}:
                        self.errors.append(f"unexpected rule write payload: {payload}")
                    self.rule_enabled = action == "up"
                    type(self).rule_enabled = self.rule_enabled
                    type(self).write_actions.append(action)
                rows = [
                    {
                        "id": 1,
                        "tagname": "game",
                        "enabled": "yes" if type(self).rule_enabled else "no",
                    }
                ]
                response_data = {"total": 1, "data": rows}
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {
                            "Result": 30000,
                            "ErrMsg": "Success",
                            "Data": response_data,
                        }
                    ).encode()
                )
                return
            responses = {
                "homepage": {
                    "sysstat": {
                        "verinfo": {
                            "verstring": "4.0.303 x32 Build202606251647"
                        }
                    }
                },
                "audit": {
                    "data": [
                        {
                            "open_url_record": 0,
                            "open_appid_record": 0,
                            "open_im_record": 0,
                            "open_terminal_record": 0,
                        }
                    ]
                },
                "acl": {"total": 4, "data": [{"comment": "private"}] * 4},
                "domain_blacklist": {"total": 0, "data": []},
                "acl_l7": {"total": 0, "data": []},
                "mac_app": {"total": 0, "data": []},
            }
            if func_name not in responses:
                self.errors.append(f"unexpected API payload: {payload}")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {
                        "Result": 30000,
                        "ErrMsg": "Success",
                        "Data": responses.get(func_name, {}),
                    }
                ).encode()
            )
            return
        self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:
        return


class MultiRuleIKuaiHandler(BaseHTTPRequestHandler):
    rules: dict[int, dict[str, object]] = {}
    omitted_tag: str | None = None
    fail_up_id: int | None = None
    apply_then_fail_id: int | None = None
    write_actions: list[str] = []

    def respond(self, data: dict[str, object], *, success: bool = True) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        if self.path == "/Action/login":
            self.send_header("Set-Cookie", "sess_key=fake-session; Path=/")
        self.end_headers()
        self.wfile.write(
            json.dumps(
                {
                    "Result": (
                        10000 if self.path == "/Action/login" else 30000
                    ) if success else 0,
                    "ErrMsg": "Success" if success else "Write failed",
                    "Data": data,
                }
            ).encode()
        )

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        if self.path == "/Action/login":
            self.respond({}, success=True)
            return
        if self.path != "/Action/call":
            self.send_error(404)
            return
        action = payload.get("action")
        if payload.get("func_name") != "acl_l7":
            self.respond({}, success=False)
            return
        if action == "show":
            rows = [
                {
                    "id": rule_id,
                    "tagname": rule["tag_name"],
                    "enabled": "yes" if rule["enabled"] else "no",
                }
                for rule_id, rule in sorted(type(self).rules.items())
                if rule["tag_name"] != type(self).omitted_tag
            ]
            self.respond({"total": len(rows), "data": rows})
            return
        row_id = payload.get("param", {}).get("id")
        if action in {"up", "down"} and row_id in type(self).rules:
            type(self).write_actions.append(f"{action}:{row_id}")
            if action == "up" and row_id == type(self).fail_up_id:
                self.respond({}, success=False)
                return
            type(self).rules[row_id]["enabled"] = action == "up"
            if action == "up" and row_id == type(self).apply_then_fail_id:
                self.respond({}, success=False)
                return
            self.respond({})
            return
        self.respond({}, success=False)

    def log_message(self, format: str, *args: object) -> None:
        return


class IKuaiControlTests(unittest.TestCase):
    def run_multi_rule_refresh(
        self,
        server: ThreadingHTTPServer,
        root: Path,
    ) -> subprocess.CompletedProcess[str]:
        source_dir = root / "papers"
        source_dir.mkdir()
        config_path = root / "config.json"
        config_path.write_text(
            json.dumps(
                {
                    "schema_version": "peter_zhou_runtime_config.v1",
                    "data_dir": str(root / "data"),
                    "source": {"type": "local", "directory": str(source_dir)},
                    "home_control": {
                        "schema_version": "peter_zhou_home_control_config.v1",
                        "enabled": True,
                        "timezone": "Asia/Shanghai",
                        "daily_mastery_threshold": 10.0,
                        "services": [
                            {
                                "service_key": "video_service",
                                "scope": "whole_lan",
                                "ikuai_rule_id": "PZ_BLOCK_VIDEO",
                            },
                            {
                                "service_key": "game_service",
                                "scope": "whole_lan",
                                "ikuai_rule_id": "PZ_BLOCK_GAME",
                            },
                        ],
                        "router": {
                            "type": "ikuai_local_api",
                            "base_url": f"http://127.0.0.1:{server.server_port}",
                            "username": "admin",
                            "credential": {
                                "type": "environment",
                                "name": "TEST_IKUAI_PASSWORD",
                            },
                            "rule_bindings": [
                                {
                                    "rule_id": "PZ_BLOCK_VIDEO",
                                    "func_name": "acl_l7",
                                    "tag_name": "video-rule",
                                },
                                {
                                    "rule_id": "PZ_BLOCK_GAME",
                                    "func_name": "acl_l7",
                                    "tag_name": "game-rule",
                                },
                            ],
                        },
                    },
                }
            ),
            encoding="utf-8",
        )
        return subprocess.run(
            [
                sys.executable,
                str(LEARNING_ACCESS),
                "refresh",
                "--config",
                str(config_path),
                "--at",
                "2026-08-25T08:00:00+08:00",
                "--trigger",
                "keyword",
                "--adapter",
                "ikuai",
                "--json",
            ],
            cwd=ROOT,
            env={**os.environ, "TEST_IKUAI_PASSWORD": "test-secret"},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_reconcile_preflights_every_rule_before_writing_any_rule(self):
        MultiRuleIKuaiHandler.rules = {
            1: {"tag_name": "video-rule", "enabled": False},
            2: {"tag_name": "game-rule", "enabled": False},
        }
        MultiRuleIKuaiHandler.omitted_tag = "video-rule"
        MultiRuleIKuaiHandler.fail_up_id = None
        MultiRuleIKuaiHandler.apply_then_fail_id = None
        MultiRuleIKuaiHandler.write_actions = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), MultiRuleIKuaiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                result = self.run_multi_rule_refresh(server, Path(temp_dir))

            self.assertEqual(result.returncode, 0, result.stderr)
            control = json.loads(result.stdout)["control"]
            self.assertEqual(control["status"], "preflight_failed")
            self.assertEqual(control["changed_rule_ids"], [])
            self.assertEqual(MultiRuleIKuaiHandler.write_actions, [])
            self.assertFalse(MultiRuleIKuaiHandler.rules[1]["enabled"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_reconcile_rolls_back_prior_rule_when_later_write_fails(self):
        MultiRuleIKuaiHandler.rules = {
            1: {"tag_name": "video-rule", "enabled": False},
            2: {"tag_name": "game-rule", "enabled": False},
        }
        MultiRuleIKuaiHandler.omitted_tag = None
        MultiRuleIKuaiHandler.fail_up_id = 1
        MultiRuleIKuaiHandler.apply_then_fail_id = None
        MultiRuleIKuaiHandler.write_actions = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), MultiRuleIKuaiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                result = self.run_multi_rule_refresh(server, Path(temp_dir))

            self.assertEqual(result.returncode, 0, result.stderr)
            control = json.loads(result.stdout)["control"]
            self.assertEqual(control["status"], "rolled_back")
            self.assertEqual(control["changed_rule_ids"], [])
            self.assertEqual(
                control["rollback"]["restored_rule_ids"],
                ["PZ_BLOCK_VIDEO", "PZ_BLOCK_GAME"],
            )
            self.assertEqual(
                MultiRuleIKuaiHandler.write_actions,
                ["up:2", "up:1", "down:1", "down:2"],
            )
            self.assertFalse(MultiRuleIKuaiHandler.rules[1]["enabled"])
            self.assertFalse(MultiRuleIKuaiHandler.rules[2]["enabled"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_learning_access_plan_is_read_only_and_uses_canonical_policy(self):
        MultiRuleIKuaiHandler.rules = {
            1: {"tag_name": "video-rule", "enabled": False},
            2: {"tag_name": "game-rule", "enabled": False},
        }
        MultiRuleIKuaiHandler.omitted_tag = None
        MultiRuleIKuaiHandler.fail_up_id = None
        MultiRuleIKuaiHandler.apply_then_fail_id = None
        MultiRuleIKuaiHandler.write_actions = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), MultiRuleIKuaiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                config_path = root / "config.json"
                refresh_probe = self.run_multi_rule_refresh
                # Reuse the same config builder, then reset router state before planning.
                refresh_probe(server, root)
                shutil.rmtree(root / "data" / "home-control")
                MultiRuleIKuaiHandler.rules[1]["enabled"] = False
                MultiRuleIKuaiHandler.rules[2]["enabled"] = False
                MultiRuleIKuaiHandler.write_actions = []
                result = subprocess.run(
                    [
                        sys.executable,
                        str(LEARNING_ACCESS),
                        "plan",
                        "--config",
                        str(config_path),
                        "--at",
                        "2026-08-25T08:01:00+08:00",
                        "--json",
                    ],
                    cwd=ROOT,
                    env={**os.environ, "TEST_IKUAI_PASSWORD": "test-secret"},
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertFalse((root / "data" / "home-control").exists())

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["schema_version"], "learning_access_plan.v1")
            self.assertEqual(payload["decision"]["desired_state"], "locked")
            self.assertEqual(payload["control_plan"]["status"], "ready")
            self.assertTrue(payload["control_plan"]["write_required"])
            self.assertEqual(MultiRuleIKuaiHandler.write_actions, [])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_ikuai_cli_rejects_a_caller_authored_reconcile_decision(self):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "reconcile",
                "--config",
                "private-config.json",
                "--decision",
                "caller-authored.json",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid choice", result.stderr)

    def test_reconcile_rolls_back_rule_when_write_applies_but_response_fails(self):
        MultiRuleIKuaiHandler.rules = {
            1: {"tag_name": "video-rule", "enabled": False},
            2: {"tag_name": "game-rule", "enabled": False},
        }
        MultiRuleIKuaiHandler.omitted_tag = None
        MultiRuleIKuaiHandler.fail_up_id = None
        MultiRuleIKuaiHandler.apply_then_fail_id = 1
        MultiRuleIKuaiHandler.write_actions = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), MultiRuleIKuaiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                result = self.run_multi_rule_refresh(server, Path(temp_dir))

            self.assertEqual(result.returncode, 0, result.stderr)
            control = json.loads(result.stdout)["control"]
            self.assertEqual(control["status"], "rolled_back")
            self.assertEqual(control["changed_rule_ids"], [])
            self.assertEqual(
                control["rollback"]["restored_rule_ids"],
                ["PZ_BLOCK_VIDEO", "PZ_BLOCK_GAME"],
            )
            self.assertEqual(
                MultiRuleIKuaiHandler.write_actions,
                ["up:2", "up:1", "down:1", "down:2"],
            )
            self.assertFalse(MultiRuleIKuaiHandler.rules[1]["enabled"])
            self.assertFalse(MultiRuleIKuaiHandler.rules[2]["enabled"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_probe_authenticates_reads_firmware_and_never_outputs_credentials(self):
        FakeIKuaiHandler.errors = []
        FakeIKuaiHandler.rule_present = False
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeIKuaiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                source_dir = root / "papers"
                data_dir = root / "data"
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
                                    }
                                ],
                                "router": {
                                    "type": "ikuai_local_api",
                                    "base_url": f"http://127.0.0.1:{server.server_port}",
                                    "username": "admin",
                                    "credential": {
                                        "type": "environment",
                                        "name": "TEST_IKUAI_PASSWORD",
                                    },
                                },
                            },
                        }
                    ),
                    encoding="utf-8",
                )
                env = {**os.environ, "TEST_IKUAI_PASSWORD": "test-secret"}

                result = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPT),
                        "probe",
                        "--config",
                        str(config_path),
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
            self.assertEqual(payload["schema_version"], "ikuai_probe.v1")
            self.assertEqual(payload["status"], "ready")
            self.assertEqual(
                payload["firmware_version"],
                "4.0.303 x32 Build202606251647",
            )
            self.assertEqual(payload["authentication"], "session_cookie")
            self.assertFalse(payload["rule_write_allowed"])
            combined_output = result.stdout + result.stderr
            self.assertNotIn("test-secret", combined_output)
            self.assertNotIn("fake-session", combined_output)
            self.assertEqual(FakeIKuaiHandler.errors, [])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_status_reports_audit_flags_and_rule_counts_without_rule_contents(self):
        FakeIKuaiHandler.errors = []
        FakeIKuaiHandler.rule_present = False
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeIKuaiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                source_dir = root / "papers"
                source_dir.mkdir()
                config_path = root / "config.json"
                config_path.write_text(
                    json.dumps(
                        {
                            "schema_version": "peter_zhou_runtime_config.v1",
                            "data_dir": str(root / "data"),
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
                                    }
                                ],
                                "router": {
                                    "type": "ikuai_local_api",
                                    "base_url": f"http://127.0.0.1:{server.server_port}",
                                    "username": "admin",
                                    "credential": {
                                        "type": "environment",
                                        "name": "TEST_IKUAI_PASSWORD",
                                    },
                                },
                            },
                        }
                    ),
                    encoding="utf-8",
                )
                result = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPT),
                        "status",
                        "--config",
                        str(config_path),
                        "--json",
                    ],
                    cwd=ROOT,
                    env={**os.environ, "TEST_IKUAI_PASSWORD": "test-secret"},
                    capture_output=True,
                    text=True,
                    check=False,
                )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["schema_version"], "ikuai_status.v1")
            self.assertEqual(
                payload["audit"],
                {
                    "url_record_enabled": False,
                    "application_record_enabled": False,
                    "im_record_enabled": False,
                    "terminal_record_enabled": False,
                },
            )
            self.assertEqual(
                payload["rule_counts"],
                {
                    "acl": 4,
                    "domain_blacklist": 0,
                    "acl_l7": 0,
                    "mac_app": 0,
                },
            )
            self.assertNotIn("private", result.stdout)
            self.assertNotIn("test-secret", result.stdout + result.stderr)
            self.assertEqual(FakeIKuaiHandler.errors, [])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_reconcile_locates_named_rule_toggles_once_and_verifies_readback(self):
        FakeIKuaiHandler.errors = []
        FakeIKuaiHandler.rule_present = True
        FakeIKuaiHandler.rule_enabled = False
        FakeIKuaiHandler.write_actions = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeIKuaiHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                source_dir = root / "papers"
                source_dir.mkdir()
                config_path = root / "config.json"
                config_path.write_text(
                    json.dumps(
                        {
                            "schema_version": "peter_zhou_runtime_config.v1",
                            "data_dir": str(root / "data"),
                            "source": {"type": "local", "directory": str(source_dir)},
                            "home_control": {
                                "schema_version": "peter_zhou_home_control_config.v1",
                                "enabled": True,
                                "timezone": "Asia/Shanghai",
                                "daily_mastery_threshold": 10.0,
                                "services": [
                                    {
                                        "service_key": "bilibili",
                                        "scope": "whole_lan",
                                        "ikuai_rule_id": "PZ_BLOCK_GAME",
                                    },
                                    {
                                        "service_key": "delta_force",
                                        "scope": "whole_lan",
                                        "ikuai_rule_id": "PZ_BLOCK_GAME",
                                    },
                                ],
                                "router": {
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
                                },
                            },
                        }
                    ),
                    encoding="utf-8",
                )
                env = {**os.environ, "TEST_IKUAI_PASSWORD": "test-secret"}

                first = subprocess.run(
                    [
                        sys.executable, str(LEARNING_ACCESS), "refresh",
                        "--config", str(config_path),
                        "--at", "2026-08-25T08:00:00+08:00",
                        "--trigger", "keyword",
                        "--adapter", "ikuai",
                        "--json",
                    ],
                    cwd=ROOT,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                second = subprocess.run(
                    [
                        sys.executable, str(LEARNING_ACCESS), "refresh",
                        "--config", str(config_path),
                        "--at", "2026-08-25T08:01:00+08:00",
                        "--trigger", "keyword",
                        "--adapter", "ikuai",
                        "--json",
                    ],
                    cwd=ROOT,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )

            self.assertEqual(first.returncode, 0, first.stderr)
            result = json.loads(first.stdout)["control"]
            self.assertEqual(result["changed_rule_ids"], ["PZ_BLOCK_GAME"])
            self.assertEqual(result["verified_rules"], {"PZ_BLOCK_GAME": True})
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(json.loads(second.stdout)["control"]["changed_rule_ids"], [])
            self.assertEqual(FakeIKuaiHandler.write_actions, ["up"])
            self.assertEqual(FakeIKuaiHandler.errors, [])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
