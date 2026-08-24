from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "peter-zhou" / "scripts" / "tv_display.py"


class HomeHubTvAdapterTests(unittest.TestCase):
    def prepare_runtime(self, root: Path) -> tuple[Path, Path]:
        source_dir = root / "source"
        data_dir = root / "data"
        source_dir.mkdir()
        data_dir.mkdir()
        config = root / "config.json"
        config.write_text(
            json.dumps(
                {
                    "schema_version": "peter_zhou_runtime_config.v1",
                    "data_dir": str(data_dir),
                    "source": {"type": "local", "directory": str(source_dir)},
                }
            ),
            encoding="utf-8",
        )
        return config, data_dir

    def run_cli(self, config: Path, *arguments: str, env: dict[str, str] | None = None):
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                *arguments,
                "--config",
                str(config),
                "--json",
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_portable_page_uses_relative_assets_without_server_runtime(self):
        with tempfile.TemporaryDirectory() as temporary:
            config, data_dir = self.prepare_runtime(Path(temporary))
            diagram = data_dir / "explanation-assets" / "math-0001" / "diagram.svg"
            diagram.parent.mkdir(parents=True)
            diagram.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0 L10 10"/></svg>',
                encoding="utf-8",
            )
            page = (
                data_dir
                / "explanation-pages"
                / "math"
                / "explanation-math-0001"
                / "index.html"
            )
            page.parent.mkdir(parents=True)
            page.write_text(
                """<!doctype html><html><head>
                <script src="https://cdn.invalid/mathjax.js"></script>
                </head><body><img src="../../../explanation-assets/math-0001/diagram.svg">
                </body></html>""",
                encoding="utf-8",
            )

            result = self.run_cli(
                config,
                "build-home-hub-page",
                "--asset-kind",
                "explanation",
                "--asset-ref",
                "explanation-pages/math/explanation-math-0001/index.html",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            portable = Path(payload["page_dir"])
            markup = (portable / "index.html").read_text(encoding="utf-8")
            self.assertIn('src="assets/', markup)
            self.assertNotIn("/content/", markup)
            self.assertNotIn("/runtime/", markup)
            self.assertNotIn("http://", markup)
            self.assertNotIn("https://", markup)
            self.assertFalse((portable / "manifest.json").exists())

    def test_show_status_and_stop_use_the_generic_home_hub_cli(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config, data_dir = self.prepare_runtime(root)
            page = data_dir / "dashboard" / "minecraft" / "index.html"
            page.parent.mkdir(parents=True)
            page.write_text(
                "<!doctype html><html><head></head><body>知识世界</body></html>",
                encoding="utf-8",
            )
            hub_log = root / "hub.log"
            hub_state = root / "hub.state"
            home_hub = root / "home-hub"
            home_hub.write_text(
                """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
with Path(os.environ['FAKE_HOME_HUB_LOG']).open('a', encoding='utf-8') as log:
    log.write(json.dumps(sys.argv[1:]) + '\\n')
state = Path(os.environ['FAKE_HOME_HUB_STATE'])
if sys.argv[1] == 'devices':
    print(json.dumps({'schema_version':'home_display_devices.v1','devices':[{'identity':'living-room','generation':'g1'}]}))
elif sys.argv[1] == 'inspect':
    print(json.dumps({'schema_version':'home_display_inspection.v1','session':{'identity':'session-test','foreground':state.read_text() != 'stopped'}}))
elif sys.argv[1] == 'session':
    state.write_text('stopped')
    print(json.dumps({'schema_version':'home_hub_publisher_result.v1','status':'stopped'}))
else:
    state.write_text('active')
    print(json.dumps({'schema_version':'home_hub_publisher_result.v1','bundle':{'digest':'sha256:test'},'session':{'identity':'session-test','mode':'replace','foreground':True},'receipt':{'identity':'receipt-test','state':'rendered'}}))
""",
                encoding="utf-8",
            )
            home_hub.chmod(0o755)
            environment = os.environ.copy()
            environment.update(
                {
                    "PETER_ZHOU_HOME_HUB": str(home_hub),
                    "FAKE_HOME_HUB_LOG": str(hub_log),
                    "FAKE_HOME_HUB_STATE": str(hub_state),
                }
            )

            shown = self.run_cli(
                config,
                "show-home-hub",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "dashboard/minecraft/index.html",
                "--home-hub-bin",
                str(home_hub),
                "--hub-url",
                "http://192.168.1.10:8765",
                env=environment,
            )
            active = self.run_cli(config, "status", env=environment)
            stopped = self.run_cli(config, "stop", env=environment)

            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertEqual(json.loads(shown.stdout)["status"], "display_verified")
            self.assertNotIn("living-room", shown.stdout)
            self.assertNotIn("session-test", shown.stdout)
            self.assertEqual(json.loads(active.stdout)["status"], "active")
            self.assertEqual(json.loads(stopped.stdout)["status"], "stopped")
            self.assertEqual(
                json.loads(hub_log.read_text(encoding="utf-8").splitlines()[-1])[:2],
                ["session", "stop"],
            )


if __name__ == "__main__":
    unittest.main()
