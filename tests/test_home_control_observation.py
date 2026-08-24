from __future__ import annotations

from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "scripts"
    / "home_control_observation.py"
)


class HomeControlObservationTests(unittest.TestCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def write_config(self, root: Path) -> Path:
        data_dir = root / "data"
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

    def write_batch(
        self,
        root: Path,
        batch_id: str,
        service_key: str,
        events: list[dict[str, object]],
        *,
        mode: str = "controlled_reproduction",
        comparison_group: str | None = None,
        started_at: str = "2026-07-24T20:00:00+08:00",
        ended_at: str = "2026-07-24T20:10:00+08:00",
    ) -> Path:
        path = root / f"{batch_id}.json"
        if comparison_group is None:
            comparison_group = f"{service_key}-test"
        path.write_text(
            json.dumps(
                {
                    "schema_version": "home_control_observation_batch.v1",
                    "batch_id": batch_id,
                    "service_key": service_key,
                    "window": {
                        "started_at": started_at,
                        "ended_at": ended_at,
                    },
                    "capture_context": {
                        "mode": mode,
                        "comparison_group": comparison_group,
                        "source_label": f"{service_key}-test-device",
                        "action": (
                            f"reproduced {service_key} network activity"
                            if mode == "controlled_reproduction"
                            else f"recorded {service_key} baseline"
                        ),
                    },
                    "events": events,
                }
            ),
            encoding="utf-8",
        )
        return path

    def test_compile_requires_a_matching_baseline_before_human_review(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path = self.write_config(root)
            bilibili = self.write_batch(
                root,
                "bilibili-playback",
                "bilibili",
                [
                    {
                        "event_id": "bili-url-1",
                        "timestamp": "2026-07-24T20:02:00+08:00",
                        "log_kind": "url_log",
                        "domain": "video.example.invalid",
                    },
                    {
                        "event_id": "bili-conn-1",
                        "timestamp": "2026-07-24T20:02:01+08:00",
                        "log_kind": "connection_log",
                        "destination_ip": "203.0.113.20",
                        "destination_port": 443,
                        "protocol": "tcp",
                    },
                ],
            )
            report_path = root / "report.json"

            completed = self.run_cli(
                "compile",
                "--config",
                str(config_path),
                "--input",
                str(bilibili),
                "--at",
                "2026-07-24T20:15:00+08:00",
                "--output",
                str(report_path),
                "--json",
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            report = json.loads(completed.stdout)
            self.assertEqual(report["status"], "needs_more_observation")
            services = {
                service["service_key"]: service for service in report["services"]
            }
            self.assertIn(
                {
                    "classification": "unknown",
                    "target_type": "baseline_window",
                    "reason": "no matching baseline observation window",
                },
                services["bilibili"]["gaps"],
            )

    def test_compile_reports_only_directly_observed_targets_for_human_review(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path = self.write_config(root)
            bilibili_baseline = self.write_batch(
                root,
                "bilibili-baseline",
                "bilibili",
                [
                    {
                        "event_id": "bili-bg-1",
                        "timestamp": "2026-07-24T19:55:00+08:00",
                        "log_kind": "url_log",
                        "domain": "background.example.invalid",
                    }
                ],
                mode="baseline",
                started_at="2026-07-24T19:50:00+08:00",
                ended_at="2026-07-24T20:00:00+08:00",
            )
            bilibili = self.write_batch(
                root,
                "bilibili-playback",
                "bilibili",
                [
                    {
                        "event_id": "bili-url-1",
                        "timestamp": "2026-07-24T20:02:00+08:00",
                        "log_kind": "url_log",
                        "domain": "video.example.invalid",
                    },
                    {
                        "event_id": "bili-conn-1",
                        "timestamp": "2026-07-24T20:02:01+08:00",
                        "log_kind": "connection_log",
                        "destination_ip": "203.0.113.20",
                        "destination_port": 443,
                        "protocol": "tcp",
                    },
                    {
                        "event_id": "bili-bg-2",
                        "timestamp": "2026-07-24T20:03:00+08:00",
                        "log_kind": "url_log",
                        "domain": "background.example.invalid",
                    },
                ],
            )
            delta_baseline = self.write_batch(
                root,
                "delta-baseline",
                "delta_force",
                [
                    {
                        "event_id": "delta-bg-1",
                        "timestamp": "2026-07-24T19:55:00+08:00",
                        "log_kind": "connection_log",
                        "destination_ip": "192.0.2.12",
                        "destination_port": 443,
                        "protocol": "tcp",
                    }
                ],
                mode="baseline",
                started_at="2026-07-24T19:50:00+08:00",
                ended_at="2026-07-24T20:00:00+08:00",
            )
            delta_force = self.write_batch(
                root,
                "delta-online",
                "delta_force",
                [
                    {
                        "event_id": "delta-app-1",
                        "timestamp": "2026-07-24T20:05:00+08:00",
                        "log_kind": "application_log",
                        "application": "verified-game-signature",
                    },
                    {
                        "event_id": "delta-conn-1",
                        "timestamp": "2026-07-24T20:05:01+08:00",
                        "log_kind": "connection_log",
                        "destination_ip": "198.51.100.44",
                        "destination_port": 20001,
                        "protocol": "udp",
                    },
                ],
            )
            report_path = root / "report.json"

            completed = self.run_cli(
                "compile",
                "--config",
                str(config_path),
                "--input",
                str(bilibili_baseline),
                "--input",
                str(bilibili),
                "--input",
                str(delta_baseline),
                "--input",
                str(delta_force),
                "--at",
                "2026-07-24T20:15:00+08:00",
                "--output",
                str(report_path),
                "--json",
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            report = json.loads(completed.stdout)
            self.assertEqual(
                report["schema_version"], "home_control_observation_report.v1"
            )
            self.assertEqual(report["status"], "ready_for_human_review")
            self.assertFalse(report["rule_write_allowed"])
            self.assertEqual(
                report["observation_windows"],
                [
                    {
                        "batch_id": "bilibili-baseline",
                        "service_key": "bilibili",
                        "started_at": "2026-07-24T19:50:00+08:00",
                        "ended_at": "2026-07-24T20:00:00+08:00",
                        "capture_context": {
                            "mode": "baseline",
                            "comparison_group": "bilibili-test",
                            "source_label": "bilibili-test-device",
                            "action": "recorded bilibili baseline",
                        },
                        "event_count": 1,
                    },
                    {
                        "batch_id": "bilibili-playback",
                        "service_key": "bilibili",
                        "started_at": "2026-07-24T20:00:00+08:00",
                        "ended_at": "2026-07-24T20:10:00+08:00",
                        "capture_context": {
                            "mode": "controlled_reproduction",
                            "comparison_group": "bilibili-test",
                            "source_label": "bilibili-test-device",
                            "action": "reproduced bilibili network activity",
                        },
                        "event_count": 3,
                    },
                    {
                        "batch_id": "delta-baseline",
                        "service_key": "delta_force",
                        "started_at": "2026-07-24T19:50:00+08:00",
                        "ended_at": "2026-07-24T20:00:00+08:00",
                        "capture_context": {
                            "mode": "baseline",
                            "comparison_group": "delta_force-test",
                            "source_label": "delta_force-test-device",
                            "action": "recorded delta_force baseline",
                        },
                        "event_count": 1,
                    },
                    {
                        "batch_id": "delta-online",
                        "service_key": "delta_force",
                        "started_at": "2026-07-24T20:00:00+08:00",
                        "ended_at": "2026-07-24T20:10:00+08:00",
                        "capture_context": {
                            "mode": "controlled_reproduction",
                            "comparison_group": "delta_force-test",
                            "source_label": "delta_force-test-device",
                            "action": "reproduced delta_force network activity",
                        },
                        "event_count": 2,
                    },
                ],
            )
            services = {
                service["service_key"]: service for service in report["services"]
            }
            self.assertEqual(
                services["bilibili"]["targets"],
                [
                    {
                        "classification": "observed",
                        "target_type": "domain",
                        "value": "video.example.invalid",
                        "event_refs": ["bilibili-playback:bili-url-1"],
                    },
                    {
                        "classification": "observed",
                        "target_type": "endpoint",
                        "value": "203.0.113.20:443/tcp",
                        "event_refs": ["bilibili-playback:bili-conn-1"],
                    },
                ],
            )
            self.assertEqual(
                services["bilibili"]["also_seen_in_baseline"],
                [
                    {
                        "classification": "observed",
                        "target_type": "domain",
                        "value": "background.example.invalid",
                        "event_refs": ["bilibili-playback:bili-bg-2"],
                        "excluded_reason": "also_seen_in_matching_baseline",
                    }
                ],
            )
            self.assertEqual(
                services["delta_force"]["targets"],
                [
                    {
                        "classification": "observed",
                        "target_type": "application",
                        "value": "verified-game-signature",
                        "event_refs": ["delta-online:delta-app-1"],
                    },
                    {
                        "classification": "observed",
                        "target_type": "endpoint",
                        "value": "198.51.100.44:20001/udp",
                        "event_refs": ["delta-online:delta-conn-1"],
                    },
                ],
            )
            self.assertEqual(report_path.read_text(encoding="utf-8"), completed.stdout)

    def test_compile_marks_missing_identity_and_endpoint_as_unknown(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path = self.write_config(root)
            bilibili_baseline = self.write_batch(
                root,
                "bilibili-baseline",
                "bilibili",
                [
                    {
                        "event_id": "bili-bg-1",
                        "timestamp": "2026-07-24T19:55:00+08:00",
                        "log_kind": "url_log",
                        "domain": "background.example.invalid",
                    }
                ],
                mode="baseline",
                started_at="2026-07-24T19:50:00+08:00",
                ended_at="2026-07-24T20:00:00+08:00",
            )
            bilibili = self.write_batch(
                root,
                "bilibili-domain-only",
                "bilibili",
                [
                    {
                        "event_id": "bili-url-1",
                        "timestamp": "2026-07-24T20:02:00+08:00",
                        "log_kind": "url_log",
                        "domain": "video.example.invalid",
                    }
                ],
            )
            report_path = root / "report.json"

            completed = self.run_cli(
                "compile",
                "--config",
                str(config_path),
                "--input",
                str(bilibili_baseline),
                "--input",
                str(bilibili),
                "--at",
                "2026-07-24T20:15:00+08:00",
                "--output",
                str(report_path),
                "--json",
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            report = json.loads(completed.stdout)
            self.assertEqual(report["status"], "needs_more_observation")
            self.assertFalse(report["rule_write_allowed"])
            services = {
                service["service_key"]: service for service in report["services"]
            }
            self.assertEqual(services["bilibili"]["observed_event_count"], 1)
            self.assertEqual(
                services["bilibili"]["gaps"],
                [
                    {
                        "classification": "unknown",
                        "target_type": "connection_endpoint",
                        "reason": "no observed destination IP, port, and protocol",
                    }
                ],
            )
            self.assertEqual(services["delta_force"]["observed_event_count"], 0)
            self.assertEqual(
                services["delta_force"]["gaps"],
                [
                    {
                        "classification": "unknown",
                        "target_type": "service_identity",
                        "reason": "no observed domain or application signature",
                    },
                    {
                        "classification": "unknown",
                        "target_type": "connection_endpoint",
                        "reason": "no observed destination IP, port, and protocol",
                    },
                ],
            )

    def test_compile_rejects_agent_inference_fields_before_writing_report(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path = self.write_config(root)
            unsafe = self.write_batch(
                root,
                "agent-guessed-domain",
                "bilibili",
                [
                    {
                        "event_id": "guess-1",
                        "timestamp": "2026-07-24T20:02:00+08:00",
                        "log_kind": "url_log",
                        "domain": "guessed.example.invalid",
                        "classification": "inferred",
                    }
                ],
            )
            report_path = root / "report.json"

            completed = self.run_cli(
                "compile",
                "--config",
                str(config_path),
                "--input",
                str(unsafe),
                "--at",
                "2026-07-24T20:15:00+08:00",
                "--output",
                str(report_path),
                "--json",
            )

            self.assertEqual(completed.returncode, 1)
            self.assertIn("unsupported observation event fields", completed.stderr)
            self.assertFalse(report_path.exists())


if __name__ == "__main__":
    unittest.main()
