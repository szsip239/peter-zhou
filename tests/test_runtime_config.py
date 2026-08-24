from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "peter-zhou" / "scripts" / "runtime_config.py"


class RuntimeConfigTests(unittest.TestCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_init_persists_portable_local_runtime_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "papers"
            data_dir = root / "student-data"
            config_path = root / "private" / "config.json"
            source_dir.mkdir()

            result = self.run_cli(
                "init",
                "--config",
                str(config_path),
                "--source-dir",
                str(source_dir),
                "--data-dir",
                str(data_dir),
                "--json",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["schema_version"], "peter_zhou_runtime_config.v1")
            self.assertEqual(payload["source"]["type"], "local")
            self.assertEqual(payload["source"]["directory"], str(source_dir.resolve()))
            self.assertEqual(payload["data_dir"], str(data_dir.resolve()))
            self.assertTrue(data_dir.is_dir())
            self.assertEqual(config_path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("password", json.dumps(payload).lower())
            self.assertNotIn("api_key", json.dumps(payload).lower())

    def test_refresh_uses_configured_source_without_repeating_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "papers"
            data_dir = root / "student-data"
            config_path = root / "config.json"
            source_dir.mkdir()
            (source_dir / "paper-20260719.jpg").write_bytes(b"image bytes")

            initialized = self.run_cli(
                "init",
                "--config",
                str(config_path),
                "--source-dir",
                str(source_dir),
                "--data-dir",
                str(data_dir),
                "--json",
            )
            self.assertEqual(initialized.returncode, 0, initialized.stderr)

            refreshed = self.run_cli(
                "refresh",
                "--config",
                str(config_path),
                "--json",
            )

            self.assertEqual(refreshed.returncode, 0, refreshed.stderr)
            summary = json.loads(refreshed.stdout)
            self.assertEqual(summary["schema_version"], "peter_zhou_source_refresh.v1")
            self.assertEqual(summary["queue"]["discovered"], 1)
            self.assertEqual(summary["queue"]["pending"], 1)
            self.assertEqual(summary["manifest_count"], 1)
            self.assertEqual(summary["pending_intake_count"], 1)

    def test_refresh_empty_source_completes_without_pending_agent_work(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "papers"
            data_dir = root / "student-data"
            config_path = root / "config.json"
            source_dir.mkdir()
            initialized = self.run_cli(
                "init",
                "--config",
                str(config_path),
                "--source-dir",
                str(source_dir),
                "--data-dir",
                str(data_dir),
                "--json",
            )
            self.assertEqual(initialized.returncode, 0, initialized.stderr)

            refreshed = self.run_cli(
                "refresh",
                "--config",
                str(config_path),
                "--json",
            )

            self.assertEqual(refreshed.returncode, 0, refreshed.stderr)
            summary = json.loads(refreshed.stdout)
            self.assertEqual(summary["manifest_count"], 0)
            self.assertEqual(summary["pending_intake_count"], 0)
            self.assertEqual(summary["manifest_paths"], [])

    def test_init_ssh_persists_adapter_settings_without_credentials(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "student-data"
            cache_dir = root / "source-cache"
            config_path = root / "config.json"
            identity_file = root / "k9_ed25519"
            identity_file.write_text("test-only-key", encoding="utf-8")

            result = self.run_cli(
                "init-ssh",
                "--config",
                str(config_path),
                "--ssh-target",
                "student@paper-host",
                "--remote-dir",
                "C:\\StudentPapers",
                "--cache-dir",
                str(cache_dir),
                "--identity-file",
                str(identity_file),
                "--data-dir",
                str(data_dir),
                "--json",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["source"]["type"], "windows_ssh")
            self.assertEqual(payload["source"]["ssh_target"], "student@paper-host")
            self.assertEqual(payload["source"]["remote_directory"], "C:\\StudentPapers")
            self.assertEqual(payload["source"]["cache_directory"], str(cache_dir.resolve()))
            self.assertEqual(
                payload["source"]["identity_file"],
                str(identity_file.resolve()),
            )
            serialized = json.dumps(payload).lower()
            self.assertNotIn("password", serialized)
            self.assertNotIn("api_key", serialized)

    def test_init_rejects_source_directory_that_contains_runtime_data(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "papers"
            source_dir.mkdir()

            result = self.run_cli(
                "init",
                "--config",
                str(root / "config.json"),
                "--source-dir",
                str(source_dir),
                "--data-dir",
                str(source_dir / "data"),
                "--json",
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("data directory must be outside", result.stderr)

    def test_show_preserves_valid_optional_home_control_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "papers"
            data_dir = root / "student-data"
            config_path = root / "config.json"
            source_dir.mkdir()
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

            result = self.run_cli(
                "show",
                "--config",
                str(config_path),
                "--json",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(
                payload["home_control"]["schema_version"],
                "peter_zhou_home_control_config.v1",
            )
            self.assertEqual(payload["home_control"]["daily_mastery_threshold"], 10.0)
            self.assertEqual(
                [item["scope"] for item in payload["home_control"]["services"]],
                ["whole_lan", "whole_lan"],
            )

    def test_configure_home_control_persists_threshold_rules_and_dlna_target(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "papers"
            data_dir = root / "student-data"
            config_path = root / "config.json"
            source_dir.mkdir()
            initialized = self.run_cli(
                "init",
                "--config",
                str(config_path),
                "--source-dir",
                str(source_dir),
                "--data-dir",
                str(data_dir),
                "--json",
            )
            self.assertEqual(initialized.returncode, 0, initialized.stderr)

            configured = self.run_cli(
                "configure-home-control",
                "--config",
                str(config_path),
                "--timezone",
                "Asia/Shanghai",
                "--daily-mastery-threshold",
                "10",
                "--service",
                "bilibili=PZ_BLOCK_BILIBILI",
                "--service",
                "delta_force=PZ_BLOCK_DELTA_FORCE",
                "--dlna-host",
                "192.168.50.15",
                "--display-seconds",
                "10",
                "--json",
            )

            self.assertEqual(configured.returncode, 0, configured.stderr)
            payload = json.loads(configured.stdout)
            self.assertEqual(payload["home_control"]["daily_mastery_threshold"], 10.0)
            self.assertEqual(
                payload["home_control"]["notifier"],
                {
                    "type": "dlna",
                    "host": "192.168.50.15",
                    "display_seconds": 10,
                },
            )
            self.assertEqual(config_path.stat().st_mode & 0o777, 0o600)

    def test_configure_home_control_persists_ikuai_endpoint_without_credentials(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "papers"
            data_dir = root / "student-data"
            config_path = root / "config.json"
            source_dir.mkdir()
            initialized = self.run_cli(
                "init",
                "--config",
                str(config_path),
                "--source-dir",
                str(source_dir),
                "--data-dir",
                str(data_dir),
                "--json",
            )
            self.assertEqual(initialized.returncode, 0, initialized.stderr)

            configured = self.run_cli(
                "configure-home-control",
                "--config",
                str(config_path),
                "--timezone",
                "Asia/Shanghai",
                "--daily-mastery-threshold",
                "10",
                "--service",
                "bilibili=PZ_BLOCK_BILIBILI",
                "--service",
                "delta_force=PZ_BLOCK_DELTA_FORCE",
                "--dlna-host",
                "192.168.50.15",
                "--ikuai-url",
                "http://router.test:81",
                "--ikuai-username",
                "admin",
                "--ikuai-password-env",
                "PETER_ZHOU_IKUAI_PASSWORD",
                "--json",
            )

            self.assertEqual(configured.returncode, 0, configured.stderr)
            payload = json.loads(configured.stdout)
            self.assertEqual(
                payload["home_control"]["router"],
                {
                    "type": "ikuai_local_api",
                    "base_url": "http://router.test:81",
                    "username": "admin",
                    "credential": {
                        "type": "environment",
                        "name": "PETER_ZHOU_IKUAI_PASSWORD",
                    },
                },
            )
            serialized = json.dumps(payload).lower()
            self.assertNotIn('"password":', serialized)
            self.assertNotIn("api_token", serialized)

    def test_configure_home_control_binds_multiple_services_to_one_named_ikuai_rule(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "papers"
            data_dir = root / "student-data"
            config_path = root / "config.json"
            source_dir.mkdir()
            initialized = self.run_cli(
                "init",
                "--config", str(config_path),
                "--source-dir", str(source_dir),
                "--data-dir", str(data_dir),
                "--json",
            )
            self.assertEqual(initialized.returncode, 0, initialized.stderr)

            configured = self.run_cli(
                "configure-home-control",
                "--config", str(config_path),
                "--timezone", "Asia/Shanghai",
                "--daily-mastery-threshold", "10",
                "--service", "bilibili=PZ_BLOCK_GAME",
                "--service", "delta_force=PZ_BLOCK_GAME",
                "--dlna-host", "192.168.50.15",
                "--ikuai-url", "http://router.test:81",
                "--ikuai-username", "admin",
                "--ikuai-password-env", "PETER_ZHOU_IKUAI_PASSWORD",
                "--ikuai-rule-binding", "PZ_BLOCK_GAME=acl_l7:game",
                "--json",
            )

            self.assertEqual(configured.returncode, 0, configured.stderr)
            payload = json.loads(configured.stdout)
            self.assertEqual(
                payload["home_control"]["router"]["rule_bindings"],
                [
                    {
                        "rule_id": "PZ_BLOCK_GAME",
                        "func_name": "acl_l7",
                        "tag_name": "game",
                    }
                ],
            )
            self.assertEqual(
                [
                    service["ikuai_rule_id"]
                    for service in payload["home_control"]["services"]
                ],
                ["PZ_BLOCK_GAME", "PZ_BLOCK_GAME"],
            )

    def test_configure_tv_display_persists_only_a_private_android_browser_target(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "papers"
            data_dir = root / "student-data"
            config_path = root / "config.json"
            source_dir.mkdir()
            initialized = self.run_cli(
                "init",
                "--config",
                str(config_path),
                "--source-dir",
                str(source_dir),
                "--data-dir",
                str(data_dir),
                "--json",
            )
            self.assertEqual(initialized.returncode, 0, initialized.stderr)

            configured = self.run_cli(
                "configure-tv-display",
                "--config",
                str(config_path),
                "--host",
                "192.168.50.15",
                "--adb-port",
                "5555",
                "--session-seconds",
                "1800",
                "--json",
            )

            self.assertEqual(configured.returncode, 0, configured.stderr)
            payload = json.loads(configured.stdout)
            self.assertEqual(
                payload["tv_display"],
                {
                    "schema_version": "peter_zhou_tv_display_config.v1",
                    "enabled": True,
                    "adapter": {
                        "type": "android_tv_browser",
                        "host": "192.168.50.15",
                        "adb_port": 5555,
                    },
                    "session_seconds": 1800,
                },
            )
            serialized = json.dumps(payload).lower()
            self.assertNotIn("adb_command", serialized)
            self.assertNotIn("adb_key", serialized)
            self.assertNotIn("browser_package", serialized)
            self.assertEqual(config_path.stat().st_mode & 0o777, 0o600)

    def test_configure_tv_display_can_select_the_fixed_native_tv_client(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "papers"
            data_dir = root / "student-data"
            config_path = root / "config.json"
            source_dir.mkdir()
            initialized = self.run_cli(
                "init",
                "--config",
                str(config_path),
                "--source-dir",
                str(source_dir),
                "--data-dir",
                str(data_dir),
                "--json",
            )
            self.assertEqual(initialized.returncode, 0, initialized.stderr)

            configured = self.run_cli(
                "configure-tv-display",
                "--config",
                str(config_path),
                "--host",
                "192.168.50.15",
                "--adb-port",
                "5555",
                "--adapter",
                "native",
                "--json",
            )

            self.assertEqual(configured.returncode, 0, configured.stderr)
            payload = json.loads(configured.stdout)
            self.assertEqual(
                payload["tv_display"]["adapter"],
                {
                    "type": "android_tv_native",
                    "host": "192.168.50.15",
                    "adb_port": 5555,
                },
            )
            serialized = json.dumps(payload).lower()
            self.assertNotIn("package", serialized)
            self.assertNotIn("activity", serialized)
            self.assertNotIn("installer", serialized)


if __name__ == "__main__":
    unittest.main()
