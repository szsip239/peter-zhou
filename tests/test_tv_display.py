from __future__ import annotations

from pathlib import Path
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from urllib.parse import urljoin


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "peter-zhou" / "scripts" / "tv_display.py"


FAKE_ADB = r'''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys
import urllib.request

args = sys.argv[1:]
log_path = os.environ.get("FAKE_ADB_LOG")
scenario = os.environ.get("FAKE_ADB_SCENARIO", "")
scenario_state = Path(os.environ.get("FAKE_ADB_STATE", "fake-adb-state"))
remote_root = Path(os.environ.get("FAKE_ADB_REMOTE_ROOT", "fake-adb-remote"))

def remote_path(value):
    prefix = "/sdcard/Android/data/com.peterzhou.tv/files/"
    if not value.startswith(prefix):
        return None
    return remote_root / value[len(prefix):]
if log_path:
    with Path(log_path).open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(args) + "\n")

if args[:1] == ["connect"]:
    if scenario == "stale_route_then_unauthorized":
        attempts = int(scenario_state.read_text() if scenario_state.exists() else "0")
        scenario_state.write_text(str(attempts + 1))
        if attempts == 0:
            print(f"failed to connect to {args[1]}: No route to host")
        else:
            print(f"failed to authenticate to {args[1]}")
        raise SystemExit(0)
    print(f"connected to {args[1]}")
    raise SystemExit(0)
if args == ["kill-server"] or args == ["start-server"]:
    raise SystemExit(0)
if len(args) >= 3 and args[0] == "-s" and args[2] == "get-state":
    if scenario == "stale_route_then_unauthorized":
        attempts = int(scenario_state.read_text() if scenario_state.exists() else "0")
        if attempts < 2:
            print("error: device not found", file=sys.stderr)
        else:
            print("error: device unauthorized", file=sys.stderr)
        raise SystemExit(1)
    print("device")
    raise SystemExit(0)
if len(args) >= 5 and args[0] == "-s" and args[2] == "push":
    import shutil
    source = Path(args[3])
    destination = remote_path(args[4])
    if destination is None:
        raise SystemExit(2)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    print(f"{source}: 1 file pushed")
    raise SystemExit(0)
if len(args) >= 6 and args[0] == "-s" and args[2:5] == ["shell", "mkdir", "-p"]:
    destination = remote_path(args[5] + "/placeholder")
    if destination is None:
        raise SystemExit(2)
    destination.parent.mkdir(parents=True, exist_ok=True)
    raise SystemExit(0)
if len(args) >= 5 and args[0] == "-s" and args[2:4] == ["shell", "cat"]:
    source = remote_path(args[4])
    if source is None or not source.is_file():
        raise SystemExit(1)
    print(source.read_text(encoding="utf-8"))
    raise SystemExit(0)
if len(args) >= 6 and args[0] == "-s" and args[2:5] == ["shell", "rm", "-f"]:
    target = remote_path(args[5])
    if target is not None and target.is_file():
        target.unlink()
    raise SystemExit(0)
if "resolve-activity" in args:
    print("com.tcl.browser/.SiteMapActivity")
    raise SystemExit(0)
if args[-4:] == ["shell", "pm", "path", "com.peterzhou.tv"]:
    if scenario == "native_missing":
        raise SystemExit(1)
    print("package:/data/app/com.peterzhou.tv/base.apk")
    raise SystemExit(0)
if args[-4:] == ["shell", "dumpsys", "package", "com.peterzhou.tv"]:
    if scenario == "native_outdated":
        print("versionCode=1 minSdk=23 targetSdk=28")
    else:
        print("com.peterzhou.tv.DisplayOverlayService")
        print("versionCode=5 minSdk=23 targetSdk=28")
    raise SystemExit(0)
if args[-5:] == [
    "shell",
    "appops",
    "get",
    "com.peterzhou.tv",
    "SYSTEM_ALERT_WINDOW",
]:
    print("SYSTEM_ALERT_WINDOW: deny" if scenario == "native_overlay_missing" else "SYSTEM_ALERT_WINDOW: allow")
    raise SystemExit(0)
if args[-3:] == ["shell", "dumpsys", "webviewupdate"]:
    print("Current WebView package (name, version): (com.google.android.webview, 74.0.3729.186)")
    raise SystemExit(0)
if args[-3:] == ["shell", "dumpsys", "window"]:
    launches = int(scenario_state.read_text() if scenario_state.exists() else "0")
    package = (
        "com.tcl.launcher/.MainActivity"
        if scenario == "native_focus_stolen_once" and launches < 2
        else "com.peterzhou.tv/com.peterzhou.tv.MainActivity"
    )
    print(f"mCurrentFocus=Window{{123 u0 {package}}}")
    raise SystemExit(0)
if args[-4:] == ["shell", "am", "force-stop", "com.peterzhou.tv"]:
    status_path = remote_root / "current-status.json"
    if status_path.is_file():
        payload = json.loads(status_path.read_text(encoding="utf-8"))
        payload["state"] = "stopped"
        status_path.write_text(json.dumps(payload), encoding="utf-8")
    raise SystemExit(0)
if args[-2:] == ["wm", "size"]:
    print("Physical size: 1920x1080")
    raise SystemExit(0)
if args[-2:] == ["getprop", "ro.build.version.release"]:
    print("9")
    raise SystemExit(0)
if "am" in args and "start" in args:
    if "com.peterzhou.tv/.MainActivity" in args:
        import zipfile
        if scenario == "native_focus_stolen_once":
            launches = int(scenario_state.read_text() if scenario_state.exists() else "0")
            scenario_state.write_text(str(launches + 1))
        bundle_id = args[args.index("bundle_id") + 1]
        archive = remote_root / "incoming" / f"{bundle_id}.zip"
        if not archive.is_file():
            raise SystemExit(3)
        with zipfile.ZipFile(archive) as package:
            manifest = json.loads(package.read("manifest.json"))
        if manifest.get("bundle_id") != bundle_id:
            raise SystemExit(4)
        status_path = remote_root / "current-status.json"
        status_path.parent.mkdir(parents=True, exist_ok=True)
        status_path.write_text(json.dumps({
            "schema_version": "peter_zhou_tv_client_status.v1",
            "state": "display_ready",
            "bundle_id": bundle_id,
        }), encoding="utf-8")
        print("Status: ok")
        print("Activity: com.peterzhou.tv/.MainActivity")
        raise SystemExit(0)
    url = args[args.index("-d") + 1]
    with urllib.request.urlopen(url, timeout=3) as response:
        response.read()
    print("Status: ok")
    print("Activity: com.tcl.browser/.SiteMapActivity")
    raise SystemExit(0)
print("unsupported fake adb command", file=sys.stderr)
raise SystemExit(2)
'''


class TvDisplayTests(unittest.TestCase):
    def prepare_runtime(self, root: Path) -> tuple[Path, Path, Path]:
        source_dir = root / "papers"
        data_dir = root / "data"
        config_path = root / "config.json"
        source_dir.mkdir()
        data_dir.mkdir()
        config_path.write_text(
            json.dumps(
                {
                    "schema_version": "peter_zhou_runtime_config.v1",
                    "data_dir": str(data_dir),
                    "source": {
                        "type": "local",
                        "directory": str(source_dir),
                    },
                    "tv_display": {
                        "schema_version": "peter_zhou_tv_display_config.v1",
                        "enabled": True,
                        "adapter": {
                            "type": "android_tv_browser",
                            "host": "127.0.0.1",
                            "adb_port": 5555,
                        },
                        "session_seconds": 1800,
                    },
                }
            ),
            encoding="utf-8",
        )
        adb_path = root / "adb"
        adb_path.write_text(FAKE_ADB, encoding="utf-8")
        adb_path.chmod(0o755)
        return config_path, data_dir, adb_path

    def configure_native_adapter(self, config_path: Path) -> None:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
        payload["tv_display"]["adapter"]["type"] = "android_tv_native"
        config_path.write_text(json.dumps(payload), encoding="utf-8")

    def run_cli(
        self,
        config_path: Path,
        adb_path: Path,
        *args: str,
        scenario: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["PETER_ZHOU_ADB"] = str(adb_path)
        env["FAKE_ADB_LOG"] = str(config_path.parent / "adb.log")
        env["FAKE_ADB_REMOTE_ROOT"] = str(config_path.parent / "fake-adb-remote")
        if scenario:
            env["FAKE_ADB_SCENARIO"] = scenario
            env["FAKE_ADB_STATE"] = str(config_path.parent / "fake-adb-state")
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                *args,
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

    def test_probe_reports_an_authorized_browser_ready_for_tv_display(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, _data_dir, adb_path = self.prepare_runtime(Path(temp_dir))

            result = self.run_cli(config_path, adb_path, "probe")

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["schema_version"], "tv_display_probe.v1")
            self.assertEqual(payload["status"], "ready")
            self.assertEqual(payload["adapter"], "android_tv_browser")
            self.assertEqual(payload["resolved_activity"], "com.tcl.browser/.SiteMapActivity")
            self.assertEqual(payload["screen"], {"width": 1920, "height": 1080})
            self.assertEqual(payload["android_version"], "9")
            self.assertNotIn("command", payload)
            self.assertNotIn("key", json.dumps(payload).lower())

    def test_probe_reports_the_fixed_native_client_and_webview_runtime(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, _data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            self.configure_native_adapter(config_path)

            result = self.run_cli(config_path, adb_path, "probe")

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "ready")
            self.assertEqual(payload["adapter"], "android_tv_native")
            self.assertEqual(payload["client_package"], "com.peterzhou.tv")
            self.assertEqual(
                payload["webview"],
                {
                    "package": "com.google.android.webview",
                    "version": "74.0.3729.186",
                },
            )
            self.assertEqual(payload["screen"], {"width": 1920, "height": 1080})
            self.assertNotIn("activity", json.dumps(payload).lower())

    def test_probe_reports_native_client_installation_as_an_admin_setup_action(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, _data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            self.configure_native_adapter(config_path)

            result = self.run_cli(
                config_path,
                adb_path,
                "probe",
                scenario="native_missing",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "native_client_missing")
            self.assertEqual(payload["next_step"], "install_native_client")

    def test_probe_reports_an_outdated_native_client_before_display(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, _data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            self.configure_native_adapter(config_path)

            result = self.run_cli(
                config_path,
                adb_path,
                "probe",
                scenario="native_outdated",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "native_client_outdated")
            self.assertEqual(payload["next_step"], "update_native_client")

    def test_probe_reports_missing_native_display_permission(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, _data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            self.configure_native_adapter(config_path)

            result = self.run_cli(
                config_path,
                adb_path,
                "probe",
                scenario="native_overlay_missing",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "native_display_permission_missing")
            self.assertEqual(payload["next_step"], "update_native_client")

    def test_probe_reports_the_missing_adb_prerequisite_as_a_setup_action(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, _data_dir, _adb_path = self.prepare_runtime(Path(temp_dir))
            missing_adb = config_path.parent / "missing-adb"

            result = self.run_cli(config_path, missing_adb, "probe")

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "missing_adb")
            self.assertEqual(payload["next_step"], "install_android_platform_tools")
            self.assertNotIn("command", payload)

    def test_probe_restarts_a_stale_adb_server_once_before_reporting_authorization(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, _data_dir, adb_path = self.prepare_runtime(Path(temp_dir))

            result = self.run_cli(
                config_path,
                adb_path,
                "probe",
                scenario="stale_route_then_unauthorized",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "authorization_required")
            adb_calls = [
                json.loads(line)
                for line in (config_path.parent / "adb.log")
                .read_text(encoding="utf-8")
                .splitlines()
            ]
            self.assertEqual(
                [call for call in adb_calls if call[:1] == ["connect"]],
                [["connect", "127.0.0.1:5555"], ["connect", "127.0.0.1:5555"]],
            )
            self.assertIn(["kill-server"], adb_calls)
            self.assertIn(["start-server"], adb_calls)

    def test_probe_discovers_adb_from_the_user_local_bin_without_path_configuration(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path, _data_dir, _unused_adb = self.prepare_runtime(root)
            home = root / "home"
            adb_path = home / ".local" / "bin" / "adb"
            adb_path.parent.mkdir(parents=True)
            adb_path.write_text(FAKE_ADB, encoding="utf-8")
            adb_path.chmod(0o755)
            env = {
                **os.environ,
                "HOME": str(home),
                "PATH": "/usr/bin:/bin",
                "FAKE_ADB_LOG": str(root / "adb.log"),
            }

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
            self.assertEqual(json.loads(result.stdout)["status"], "ready")

    def test_show_projects_a_validated_dashboard_and_verifies_the_tv_fetch(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            dashboard_path = data_dir / "dashboard" / "minecraft" / "index.html"
            dashboard_path.parent.mkdir(parents=True)
            dashboard_path.write_text(
                """<!doctype html><html><head><style>
                .world-zone { background: color-mix(in srgb, #fff 50%, #000); }
                .world-block { aspect-ratio: 1; }
                .legacy-color { color: oklch(0.560 0.150 145); }
                </style></head><body><h1>Peter Zhou 知识世界</h1>
                <div class=\"world-zone\"><i class=\"world-block\"></i></div>
                </body></html>""",
                encoding="utf-8",
            )

            result = self.run_cli(
                config_path,
                adb_path,
                "show",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "dashboard/minecraft/index.html",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["schema_version"], "tv_display_result.v1")
            self.assertEqual(payload["status"], "display_verified")
            self.assertEqual(payload["mode"], "browser_html")
            self.assertEqual(payload["asset_kind"], "dashboard")
            self.assertTrue(payload["tv_fetch_verified"])
            try:
                with urllib.request.urlopen(payload["display_url"], timeout=3) as response:
                    markup = response.read().decode("utf-8")
                self.assertIn('data-tv-display="true"', markup)
                self.assertNotIn("color-mix(", markup)
                self.assertNotIn("oklch(", markup)
                self.assertIn("#2b8a36", markup)
                self.assertIn("height: 22px", markup)
                adb_calls = [
                    json.loads(line)
                    for line in (config_path.parent / "adb.log")
                    .read_text(encoding="utf-8")
                    .splitlines()
                ]
                launch = next(call for call in adb_calls if "am" in call and "start" in call)
                self.assertEqual(
                    launch[2:8],
                    ["shell", "am", "start", "-W", "-a", "android.intent.action.VIEW"],
                )
                self.assertEqual(launch[-2], "-d")
                self.assertEqual(launch[-1], payload["display_url"])
            finally:
                self.run_cli(config_path, adb_path, "stop")

    def test_show_bundles_explanation_images_and_removes_submission_controls(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            crop_path = data_dir / "mistake-crops" / "paper__chinese-0001.png"
            comic_path = (
                data_dir
                / "explanation-assets"
                / "chinese-0001"
                / "xiaohei-root-cause.png"
            )
            crop_path.parent.mkdir(parents=True)
            comic_path.parent.mkdir(parents=True)
            crop_path.write_bytes(b"crop-image")
            comic_path.write_bytes(b"comic-image")
            page_path = (
                data_dir
                / "explanation-pages"
                / "chinese"
                / "explanation-chinese-0001"
                / "index.html"
            )
            page_path.parent.mkdir(parents=True)
            page_path.write_text(
                """<!doctype html><html><head>
                <script async src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml.js"></script>
                </head><body><h1>错题拆解</h1>
                <img class="crop-image" src="../../../mistake-crops/paper__chinese-0001.png">
                <img class="teaching-illustration-image" src="../../../explanation-assets/chinese-0001/xiaohei-root-cause.png">
                <label class="practice-answer-label">答：</label>
                <textarea class="practice-answer"></textarea>
                <button data-practice-download>下载提交 JSON</button>
                <script type="application/json" data-practice-config>{"schema_version":"answer_submission_bundle.v1"}</script>
                <script>document.querySelector('[data-practice-download]').onclick = function () {};</script>
                </body></html>""",
                encoding="utf-8",
            )

            result = self.run_cli(
                config_path,
                adb_path,
                "show",
                "--asset-kind",
                "explanation",
                "--asset-ref",
                "explanation-pages/chinese/explanation-chinese-0001/index.html",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            try:
                with urllib.request.urlopen(payload["display_url"], timeout=3) as response:
                    markup = response.read().decode("utf-8")
                self.assertNotIn("cdn.jsdelivr.net", markup)
                self.assertNotIn("data-practice-download", markup)
                self.assertNotIn("data-practice-config", markup)
                self.assertNotIn("<textarea", markup)
                image_refs = re.findall(r'<img[^>]+src="([^"]+)"', markup)
                self.assertEqual(len(image_refs), 2)
                fetched = []
                for image_ref in image_refs:
                    with urllib.request.urlopen(
                        urljoin(payload["display_url"], image_ref),
                        timeout=3,
                    ) as response:
                        fetched.append(response.read())
                self.assertEqual(fetched, [b"crop-image", b"comic-image"])
                with self.assertRaises(urllib.error.HTTPError) as denied:
                    urllib.request.urlopen(
                        payload["display_url"].rsplit("/", 1)[0] + "/../config.json",
                        timeout=3,
                    )
                self.assertEqual(denied.exception.code, 404)
                denied.exception.close()
            finally:
                self.run_cli(config_path, adb_path, "stop")

    def test_dashboard_archive_links_keep_linked_html_assets_inside_the_session(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            course_dir = data_dir / "knowledge-modules" / "math" / "topic-test"
            course_dir.mkdir(parents=True)
            course_path = course_dir / "courseware.html"
            (course_dir / "screen.css").write_text("body { color: #123456; }", encoding="utf-8")
            (course_dir / "diagram.png").write_bytes(b"diagram")
            course_path.write_text(
                """<!doctype html><html><head><link rel="stylesheet" href="screen.css"></head>
                <body><h1>幂等于 1</h1><img src="diagram.png"></body></html>""",
                encoding="utf-8",
            )
            dashboard_path = data_dir / "dashboard" / "minecraft" / "index.html"
            dashboard_path.parent.mkdir(parents=True)
            dashboard_path.write_text(
                f"""<!doctype html><html><head></head><body>
                <a class="archive-link" href="{course_path.resolve().as_uri()}">进入课程</a>
                </body></html>""",
                encoding="utf-8",
            )

            result = self.run_cli(
                config_path,
                adb_path,
                "show",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "dashboard/minecraft/index.html",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            try:
                with urllib.request.urlopen(payload["display_url"], timeout=3) as response:
                    dashboard_markup = response.read().decode("utf-8")
                self.assertNotIn("file://", dashboard_markup)
                course_ref = re.search(
                    r'<a class="archive-link" href="([^"]+)"', dashboard_markup
                ).group(1)
                course_url = urljoin(payload["display_url"], course_ref)
                with urllib.request.urlopen(course_url, timeout=3) as response:
                    course_markup = response.read().decode("utf-8")
                self.assertIn("幂等于 1", course_markup)
                css_ref = re.search(r'<link[^>]+href="([^"]+)"', course_markup).group(1)
                image_ref = re.search(r'<img[^>]+src="([^"]+)"', course_markup).group(1)
                with urllib.request.urlopen(urljoin(course_url, css_ref), timeout=3) as response:
                    self.assertIn("#123456", response.read().decode("utf-8"))
                with urllib.request.urlopen(urljoin(course_url, image_ref), timeout=3) as response:
                    self.assertEqual(response.read(), b"diagram")
            finally:
                self.run_cli(config_path, adb_path, "stop")

    def test_status_and_stop_close_the_active_tv_session(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            dashboard_path = data_dir / "dashboard" / "minecraft" / "index.html"
            dashboard_path.parent.mkdir(parents=True)
            dashboard_path.write_text(
                "<!doctype html><html><head></head><body>知识世界</body></html>",
                encoding="utf-8",
            )
            shown = self.run_cli(
                config_path,
                adb_path,
                "show",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "dashboard/minecraft/index.html",
            )
            self.assertEqual(shown.returncode, 0, shown.stderr)
            display = json.loads(shown.stdout)
            try:
                active = self.run_cli(config_path, adb_path, "status")

                self.assertEqual(active.returncode, 0, active.stderr)
                active_payload = json.loads(active.stdout)
                self.assertEqual(active_payload["status"], "active")
                self.assertEqual(active_payload["session_id"], display["session_id"])
                self.assertEqual(active_payload["asset_kind"], "dashboard")

                stopped = self.run_cli(config_path, adb_path, "stop")

                self.assertEqual(stopped.returncode, 0, stopped.stderr)
                self.assertEqual(json.loads(stopped.stdout)["status"], "stopped")
                with self.assertRaises((urllib.error.HTTPError, urllib.error.URLError)):
                    urllib.request.urlopen(display["display_url"], timeout=1)
                inactive = self.run_cli(config_path, adb_path, "status")
                self.assertEqual(inactive.returncode, 0, inactive.stderr)
                self.assertEqual(json.loads(inactive.stdout)["status"], "inactive")
            finally:
                self.run_cli(config_path, adb_path, "stop")

    def test_show_rejects_an_unvalidated_path_before_calling_the_tv_adapter(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            result = self.run_cli(
                config_path,
                adb_path,
                "show",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "../../config.json",
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("stay inside the data directory", result.stderr)
            self.assertFalse((config_path.parent / "adb.log").exists())
            self.assertFalse((data_dir / "tv-display" / "current-session.json").exists())

    def test_build_bundle_archives_an_offline_hashed_dashboard_with_linked_courseware(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            course_dir = data_dir / "knowledge-modules" / "math" / "topic-test"
            course_dir.mkdir(parents=True)
            (course_dir / "diagram.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg"><text>结构图</text></svg>',
                encoding="utf-8",
            )
            (course_dir / "texture.png").write_bytes(b"texture-image")
            (course_dir / "screen.css").write_text(
                ".concept { background-image: url('texture.png'); }",
                encoding="utf-8",
            )
            (course_dir / "animation.html").write_text(
                "<!doctype html><html><head></head><body>逐步动画</body></html>",
                encoding="utf-8",
            )
            course_path = course_dir / "courseware.html"
            course_path.write_text(
                """<!doctype html><html><head>
                <script src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml.js"></script>
                <link rel="stylesheet" href="screen.css">
                </head><body><h1 class="concept">完全平方公式</h1>
                <img src="diagram.svg"><iframe src="animation.html"></iframe>
                </body></html>""",
                encoding="utf-8",
            )
            dashboard_path = data_dir / "dashboard" / "minecraft" / "index.html"
            dashboard_path.parent.mkdir(parents=True)
            dashboard_path.write_text(
                f"""<!doctype html><html><head></head><body>
                <a href="{course_path.resolve().as_uri()}">进入课程</a>
                </body></html>""",
                encoding="utf-8",
            )

            first = self.run_cli(
                config_path,
                adb_path,
                "build-bundle",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "dashboard/minecraft/index.html",
            )

            self.assertEqual(first.returncode, 0, first.stderr)
            payload = json.loads(first.stdout)
            self.assertEqual(payload["schema_version"], "tv_content_bundle_result.v1")
            self.assertEqual(payload["status"], "bundle_ready")
            self.assertFalse(payload["reused"])
            bundle_dir = Path(payload["bundle_dir"])
            self.assertTrue(
                bundle_dir.is_relative_to((data_dir / "tv-display" / "bundles").resolve())
            )
            manifest_path = bundle_dir / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["schema_version"], "tv_content_bundle.v1")
            self.assertEqual(manifest["bundle_id"], payload["bundle_id"])
            self.assertEqual(manifest["asset_kind"], "dashboard")
            self.assertEqual(manifest["entrypoint"], "index.html")
            self.assertEqual(
                manifest["capabilities"],
                {
                    "animation": True,
                    "practice_submission": False,
                    "read_only": True,
                },
            )
            self.assertGreaterEqual(len(manifest["files"]), 6)
            for item in manifest["files"]:
                file_path = bundle_dir / item["path"]
                self.assertTrue(file_path.is_file())
                self.assertEqual(len(item["sha256"]), 64)
                self.assertEqual(item["size"], file_path.stat().st_size)
            combined_markup = "\n".join(
                path.read_text(encoding="utf-8")
                for path in bundle_dir.rglob("*.html")
            )
            self.assertNotIn("file://", combined_markup)
            self.assertNotIn("cdn.jsdelivr.net", combined_markup)
            self.assertIn("/content/assets/", combined_markup)
            self.assertIn("/runtime/mathjax/tex-svg.js", combined_markup)
            self.assertIn("完全平方公式", combined_markup)
            self.assertIn("outline: 4px solid #f0bd3f", combined_markup)
            combined_css = "\n".join(
                path.read_text(encoding="utf-8")
                for path in bundle_dir.rglob("*.css")
            )
            self.assertIn("/content/assets/", combined_css)
            self.assertIn(
                b"texture-image",
                [path.read_bytes() for path in bundle_dir.rglob("*.png")],
            )
            manifest_mtime = manifest_path.stat().st_mtime_ns

            second = self.run_cli(
                config_path,
                adb_path,
                "build-bundle",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "dashboard/minecraft/index.html",
            )

            self.assertEqual(second.returncode, 0, second.stderr)
            second_payload = json.loads(second.stdout)
            self.assertTrue(second_payload["reused"])
            self.assertEqual(second_payload["bundle_id"], payload["bundle_id"])
            self.assertEqual(manifest_path.stat().st_mtime_ns, manifest_mtime)
            self.assertFalse((config_path.parent / "adb.log").exists())

    def test_build_home_hub_page_has_relative_assets_and_no_server_runtime(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            image_path = data_dir / "explanation-assets" / "math-0001" / "diagram.svg"
            image_path.parent.mkdir(parents=True)
            image_path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0 L10 10"/></svg>',
                encoding="utf-8",
            )
            pdf_path = (
                data_dir
                / "correction-papers"
                / "files"
                / "correction-paper-0001.pdf"
            )
            pdf_path.parent.mkdir(parents=True)
            pdf_path.write_bytes(b"%PDF-1.4\n")
            page_path = (
                data_dir
                / "explanation-pages"
                / "math"
                / "explanation-math-0001"
                / "index.html"
            )
            page_path.parent.mkdir(parents=True)
            page_path.write_text(
                """<!doctype html><html><head>
                <script src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-svg.js"></script>
                </head><body><h1>幂等于 1</h1>
                <img src="../../../explanation-assets/math-0001/diagram.svg">
                <a href="../../../correction-papers/files/correction-paper-0001.pdf">订正卷 PDF</a>
                </body></html>""",
                encoding="utf-8",
            )

            first = self.run_cli(
                config_path,
                adb_path,
                "build-home-hub-page",
                "--asset-kind",
                "explanation",
                "--asset-ref",
                "explanation-pages/math/explanation-math-0001/index.html",
            )

            self.assertEqual(first.returncode, 0, first.stderr)
            payload = json.loads(first.stdout)
            self.assertEqual(payload["schema_version"], "home_hub_page_result.v1")
            self.assertEqual(payload["status"], "page_ready")
            page_dir = Path(payload["page_dir"])
            markup = (page_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn('src="assets/', markup)
            self.assertNotIn("/content/", markup)
            self.assertNotIn("/runtime/", markup)
            self.assertNotIn("http://", markup)
            self.assertNotIn("https://", markup)
            self.assertNotIn(".pdf", markup)
            self.assertIn(">订正卷 PDF</a>", markup)
            self.assertFalse((page_dir / "manifest.json").exists())
            self.assertEqual(len(list((page_dir / "assets").glob("*.svg"))), 1)
            self.assertEqual(len(list((page_dir / "assets").glob("*.pdf"))), 0)

            second = self.run_cli(
                config_path,
                adb_path,
                "build-home-hub-page",
                "--asset-kind",
                "explanation",
                "--asset-ref",
                "explanation-pages/math/explanation-math-0001/index.html",
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertTrue(json.loads(second.stdout)["reused"])

    def test_show_home_hub_uses_the_single_online_device_and_rendered_receipt(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            dashboard_path = data_dir / "dashboard" / "minecraft" / "index.html"
            dashboard_path.parent.mkdir(parents=True)
            dashboard_path.write_text(
                "<!doctype html><html><head></head><body>知识世界</body></html>",
                encoding="utf-8",
            )
            hub_log = config_path.parent / "home-hub.log"
            hub_state = config_path.parent / "home-hub-state"
            home_hub = config_path.parent / "home-hub"
            home_hub.write_text(
                """#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys
with Path(os.environ["FAKE_HOME_HUB_LOG"]).open("a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
state = Path(os.environ["FAKE_HOME_HUB_STATE"])
if sys.argv[1] == "devices":
    print(json.dumps({"schema_version":"home_display_devices.v1","devices":[{"identity":"living-room","generation":"g1"}]}))
elif sys.argv[1] == "inspect":
    foreground = not state.exists() or state.read_text(encoding="utf-8") != "stopped"
    print(json.dumps({"schema_version":"home_display_inspection.v1","session":{"identity":"session-test","foreground":foreground}}))
elif sys.argv[1] == "session":
    state.write_text("stopped", encoding="utf-8")
    print(json.dumps({"schema_version":"home_hub_publisher_result.v1","status":"stopped","session_identity":"session-test"}))
else:
    state.write_text("active", encoding="utf-8")
    print(json.dumps({"schema_version":"home_hub_publisher_result.v1","bundle":{"digest":"sha256:test"},"session":{"identity":"session-test"},"receipt":{"identity":"receipt-test","state":"rendered"}}))
""",
                encoding="utf-8",
            )
            home_hub.chmod(0o755)
            env = os.environ.copy()
            env["PETER_ZHOU_ADB"] = str(adb_path)
            env["FAKE_HOME_HUB_LOG"] = str(hub_log)
            env["FAKE_HOME_HUB_STATE"] = str(hub_state)
            env["PETER_ZHOU_HOME_HUB"] = str(home_hub)

            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "show-home-hub",
                    "--asset-kind",
                    "dashboard",
                    "--asset-ref",
                    "dashboard/minecraft/index.html",
                    "--home-hub-bin",
                    str(home_hub),
                    "--hub-url",
                    "http://192.168.1.10:8765",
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
            self.assertEqual(payload["status"], "display_verified")
            self.assertEqual(payload["mode"], "home_hub")
            self.assertEqual(payload["receipt"]["state"], "rendered")
            self.assertNotIn("living-room", result.stdout)
            self.assertNotIn("session-test", result.stdout)
            command = json.loads(hub_log.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(command[0], "present")
            self.assertIn("--page", command)
            self.assertIn("living-room", command)
            self.assertFalse((config_path.parent / "adb.log").exists())

            active = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "status",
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
            self.assertEqual(json.loads(active.stdout)["status"], "active")
            stopped = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "stop",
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
            self.assertEqual(json.loads(stopped.stdout)["status"], "stopped")
            self.assertEqual(
                json.loads(hub_log.read_text(encoding="utf-8").splitlines()[-1])[:2],
                ["session", "stop"],
            )

    def test_build_bundle_accepts_only_validated_knowledge_courseware(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            course_dir = data_dir / "knowledge-modules" / "math" / "topic-test"
            course_dir.mkdir(parents=True)
            course_path = course_dir / "courseware.html"
            course_path.write_text(
                "<!doctype html><html><head></head><body>知识课程</body></html>",
                encoding="utf-8",
            )
            metadata_path = course_dir / "courseware-metadata.json"
            metadata_path.write_text(
                json.dumps(
                    {
                        "status": "rendered",
                        "html_ref": "knowledge-modules/math/topic-test/courseware.html",
                    }
                ),
                encoding="utf-8",
            )

            rejected = self.run_cli(
                config_path,
                adb_path,
                "build-bundle",
                "--asset-kind",
                "knowledge_courseware",
                "--asset-ref",
                "knowledge-modules/math/topic-test/courseware.html",
            )

            self.assertEqual(rejected.returncode, 1)
            self.assertIn("rendered_and_validated", rejected.stderr)
            metadata_path.write_text(
                json.dumps(
                    {
                        "status": "rendered_and_validated",
                        "html_ref": "knowledge-modules/math/topic-test/courseware.html",
                    }
                ),
                encoding="utf-8",
            )

            accepted = self.run_cli(
                config_path,
                adb_path,
                "build-bundle",
                "--asset-kind",
                "knowledge_courseware",
                "--asset-ref",
                "knowledge-modules/math/topic-test/courseware.html",
            )

            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            payload = json.loads(accepted.stdout)
            self.assertEqual(payload["status"], "bundle_ready")
            self.assertEqual(payload["asset_kind"], "knowledge_courseware")
            self.assertFalse((config_path.parent / "adb.log").exists())

    def test_knowledge_courseware_bundle_keeps_questions_but_removes_answer_workflow(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            course_dir = data_dir / "knowledge-modules" / "math" / "topic-test"
            course_dir.mkdir(parents=True)
            (course_dir / "courseware.html").write_text(
                """<!doctype html><html><head></head><body>
                <article class="mini-card"><h3>解方程：x²=1。</h3>
                <label class="knowledge-practice-label">答：</label>
                <textarea class="knowledge-practice-answer"></textarea>
                <div class="knowledge-practice-item-actions">
                  <button data-submit-answer="inline-001">提交答案</button>
                  <button data-reveal-answer="inline-001">显示答案</button>
                </div>
                <div class="knowledge-practice-solution" hidden>
                  <strong>正确答案</strong><p>x=±1。</p>
                </div></article>
                <div class="knowledge-practice-submit" data-knowledge-practice-panel>
                  <button data-knowledge-practice-download>下载提交 JSON</button>
                </div>
                <script>function downloadSubmission() { return 'answer_submission_bundle.v1'; }</script>
                </body></html>""",
                encoding="utf-8",
            )
            (course_dir / "courseware-metadata.json").write_text(
                json.dumps(
                    {
                        "status": "rendered_and_validated",
                        "html_ref": "knowledge-modules/math/topic-test/courseware.html",
                    }
                ),
                encoding="utf-8",
            )

            result = self.run_cli(
                config_path,
                adb_path,
                "build-bundle",
                "--asset-kind",
                "knowledge_courseware",
                "--asset-ref",
                "knowledge-modules/math/topic-test/courseware.html",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            bundle_dir = Path(json.loads(result.stdout)["bundle_dir"])
            markup = (bundle_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn("解方程：x²=1。", markup)
            for forbidden in (
                "knowledge-practice-label",
                "knowledge-practice-answer",
                "knowledge-practice-item-actions",
                "knowledge-practice-solution",
                "knowledge-practice-submit",
                "提交答案",
                "显示答案",
                "正确答案",
                "x=±1",
                "downloadSubmission",
                "answer_submission_bundle.v1",
            ):
                self.assertNotIn(forbidden, markup)

    def test_native_show_publishes_one_verified_bundle_and_launches_the_fixed_client(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            self.configure_native_adapter(config_path)
            dashboard_path = data_dir / "dashboard" / "minecraft" / "index.html"
            dashboard_path.parent.mkdir(parents=True)
            dashboard_path.write_text(
                "<!doctype html><html><head></head><body>知识世界</body></html>",
                encoding="utf-8",
            )

            result = self.run_cli(
                config_path,
                adb_path,
                "show",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "dashboard/minecraft/index.html",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "display_verified")
            self.assertEqual(payload["mode"], "native_webview")
            self.assertTrue(payload["bundle_id"].startswith("tv-dashboard-"))
            self.assertTrue(payload["tv_content_verified"])
            self.assertNotIn("display_url", payload)
            self.assertNotIn("token", json.dumps(payload).lower())
            calls = [
                json.loads(line)
                for line in (config_path.parent / "adb.log").read_text(encoding="utf-8").splitlines()
            ]
            pushed = next(call for call in calls if "push" in call)
            self.assertEqual(
                pushed[-1],
                "/sdcard/Android/data/com.peterzhou.tv/files/incoming/"
                + payload["bundle_id"]
                + ".zip",
            )
            self.assertIn(
                [
                    "-s",
                    "127.0.0.1:5555",
                    "shell",
                    "rm",
                    "-f",
                    "/sdcard/Android/data/com.peterzhou.tv/files/current-status.json",
                ],
                calls,
            )
            launched = next(
                call
                for call in calls
                if "am" in call
                and "start" in call
                and "com.peterzhou.tv/.MainActivity" in call
            )
            self.assertIn(
                ["-n", "com.peterzhou.tv/.MainActivity"],
                [launched[i:i + 2] for i in range(len(launched) - 1)],
            )
            self.assertIn(["--es", "bundle_id", payload["bundle_id"]], [launched[i:i + 3] for i in range(len(launched) - 2)])
            self.assertIn(
                ["--ei", "session_seconds", "1800"],
                [launched[i:i + 3] for i in range(len(launched) - 2)],
            )
            self.assertNotIn("-W", launched)
            self.assertNotIn("android.intent.action.VIEW", launched)

    def test_native_show_accepts_validated_knowledge_courseware(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            self.configure_native_adapter(config_path)
            course_dir = data_dir / "knowledge-modules" / "math" / "topic-test"
            course_dir.mkdir(parents=True)
            (course_dir / "courseware.html").write_text(
                "<!doctype html><html><head></head><body>幂等于 1</body></html>",
                encoding="utf-8",
            )
            (course_dir / "courseware-metadata.json").write_text(
                json.dumps(
                    {
                        "status": "rendered_and_validated",
                        "html_ref": "knowledge-modules/math/topic-test/courseware.html",
                    }
                ),
                encoding="utf-8",
            )

            result = self.run_cli(
                config_path,
                adb_path,
                "show",
                "--asset-kind",
                "knowledge_courseware",
                "--asset-ref",
                "knowledge-modules/math/topic-test/courseware.html",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "display_verified")
            self.assertEqual(payload["asset_kind"], "knowledge_courseware")

    def test_native_show_relaunches_when_the_tv_launcher_steals_the_foreground(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            self.configure_native_adapter(config_path)
            dashboard_path = data_dir / "dashboard" / "minecraft" / "index.html"
            dashboard_path.parent.mkdir(parents=True)
            dashboard_path.write_text(
                "<!doctype html><html><head></head><body>知识世界</body></html>",
                encoding="utf-8",
            )

            result = self.run_cli(
                config_path,
                adb_path,
                "show",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "dashboard/minecraft/index.html",
                scenario="native_focus_stolen_once",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], "display_verified")
            calls = [
                json.loads(line)
                for line in (config_path.parent / "adb.log").read_text(encoding="utf-8").splitlines()
            ]
            launches = [
                call
                for call in calls
                if "am" in call
                and "start" in call
                and "com.peterzhou.tv/.MainActivity" in call
            ]
            self.assertEqual(len(launches), 2)
            self.assertTrue(any(call[-3:] == ["shell", "dumpsys", "window"] for call in calls))

    def test_native_status_and_stop_use_the_fixed_client_without_deleting_its_cache(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            self.configure_native_adapter(config_path)
            dashboard_path = data_dir / "dashboard" / "minecraft" / "index.html"
            dashboard_path.parent.mkdir(parents=True)
            dashboard_path.write_text(
                "<!doctype html><html><head></head><body>知识世界</body></html>",
                encoding="utf-8",
            )
            shown = self.run_cli(
                config_path,
                adb_path,
                "show",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "dashboard/minecraft/index.html",
            )
            self.assertEqual(shown.returncode, 0, shown.stderr)
            display = json.loads(shown.stdout)

            active = self.run_cli(config_path, adb_path, "status")

            self.assertEqual(active.returncode, 0, active.stderr)
            active_payload = json.loads(active.stdout)
            self.assertEqual(active_payload["status"], "active")
            self.assertEqual(active_payload["mode"], "native_webview")
            self.assertEqual(active_payload["bundle_id"], display["bundle_id"])

            stopped = self.run_cli(config_path, adb_path, "stop")

            self.assertEqual(stopped.returncode, 0, stopped.stderr)
            self.assertEqual(json.loads(stopped.stdout)["status"], "stopped")
            inactive = self.run_cli(config_path, adb_path, "status")
            self.assertEqual(json.loads(inactive.stdout)["status"], "inactive")
            remote_archive = (
                config_path.parent
                / "fake-adb-remote"
                / "incoming"
                / f'{display["bundle_id"]}.zip'
            )
            self.assertTrue(remote_archive.is_file())
            calls = [
                json.loads(line)
                for line in (config_path.parent / "adb.log").read_text(encoding="utf-8").splitlines()
            ]
            self.assertIn(
                [
                    "-s",
                    "127.0.0.1:5555",
                    "shell",
                    "am",
                    "force-stop",
                    "com.peterzhou.tv",
                ],
                calls,
            )

    def test_native_status_is_stale_when_the_display_window_is_no_longer_visible(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            self.configure_native_adapter(config_path)
            dashboard_path = data_dir / "dashboard" / "minecraft" / "index.html"
            dashboard_path.parent.mkdir(parents=True)
            dashboard_path.write_text(
                "<!doctype html><html><head></head><body>知识世界</body></html>",
                encoding="utf-8",
            )
            shown = self.run_cli(
                config_path,
                adb_path,
                "show",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "dashboard/minecraft/index.html",
            )
            self.assertEqual(shown.returncode, 0, shown.stderr)

            current = self.run_cli(
                config_path,
                adb_path,
                "status",
                scenario="native_focus_stolen_once",
            )

            self.assertEqual(current.returncode, 0, current.stderr)
            self.assertEqual(json.loads(current.stdout)["status"], "stale")

    def test_native_status_reports_a_normal_client_dismissal_as_stopped(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path, data_dir, adb_path = self.prepare_runtime(Path(temp_dir))
            self.configure_native_adapter(config_path)
            dashboard_path = data_dir / "dashboard" / "minecraft" / "index.html"
            dashboard_path.parent.mkdir(parents=True)
            dashboard_path.write_text(
                "<!doctype html><html><head></head><body>知识世界</body></html>",
                encoding="utf-8",
            )
            shown = self.run_cli(
                config_path,
                adb_path,
                "show",
                "--asset-kind",
                "dashboard",
                "--asset-ref",
                "dashboard/minecraft/index.html",
            )
            self.assertEqual(shown.returncode, 0, shown.stderr)
            status_path = config_path.parent / "fake-adb-remote" / "current-status.json"
            client = json.loads(status_path.read_text(encoding="utf-8"))
            client["state"] = "stopped"
            status_path.write_text(json.dumps(client), encoding="utf-8")

            current = self.run_cli(config_path, adb_path, "status")

            self.assertEqual(current.returncode, 0, current.stderr)
            self.assertEqual(json.loads(current.stdout)["status"], "stopped")


if __name__ == "__main__":
    unittest.main()
