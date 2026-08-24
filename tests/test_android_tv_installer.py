from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "clients" / "android-tv"

FAKE_ADB = r'''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
log = Path(os.environ["FAKE_ADB_LOG"])
with log.open("a", encoding="utf-8") as output:
    output.write(json.dumps(args) + "\n")
installed = Path(os.environ["FAKE_ADB_INSTALLED"])
uninstalled = installed.with_name("uninstalled")

if args[:1] == ["connect"]:
    print(f"connected to {args[1]}")
    raise SystemExit(0)
if len(args) >= 3 and args[2] == "get-state":
    print("device")
    raise SystemExit(0)
if len(args) >= 3 and args[2] == "install":
    print("Failure [INSTALL_FAILED: disabled from pm by system default]")
    raise SystemExit(1)
if len(args) >= 3 and args[2] == "push":
    print("1 file pushed")
    raise SystemExit(0)
if "startservice" in args:
    if "com.tcl.packageinstaller.service.renew.PackageInstallerService" in args:
        version = (
            "2"
            if os.environ.get("FAKE_ADB_STALE_VERSION") == "1" and not uninstalled.exists()
            else "5"
        )
        installed.write_text(version, encoding="utf-8")
    print("Starting service")
    raise SystemExit(0)
if "appops" in args and "set" in args:
    raise SystemExit(0)
if args[-4:] == ["shell", "pm", "path", "com.peterzhou.tv"]:
    if installed.is_file():
        print("package:/data/app/com.peterzhou.tv/base.apk")
        raise SystemExit(0)
    raise SystemExit(1)
if args[-4:] == ["shell", "dumpsys", "package", "com.peterzhou.tv"]:
    if installed.is_file():
        print(f"versionCode={installed.read_text(encoding='utf-8')} minSdk=23 targetSdk=28")
        raise SystemExit(0)
    raise SystemExit(1)
if len(args) >= 3 and args[2] == "uninstall":
    installed.unlink(missing_ok=True)
    uninstalled.write_text("yes", encoding="utf-8")
    print("Success")
    raise SystemExit(0)
if args[-3:-1] == ["shell", "rm"]:
    raise SystemExit(0)
if args[-3:] == ["am", "force-stop", "com.peterzhou.tv"]:
    raise SystemExit(0)
if "am" in args and "start" in args:
    print("Status: ok")
    print("Activity: com.peterzhou.tv/.MainActivity")
    raise SystemExit(0)
print("unsupported", args, file=sys.stderr)
raise SystemExit(2)
'''


class AndroidTvInstallerTests(unittest.TestCase):
    def test_tcl_install_fallback_is_explicit_and_uses_only_the_fixed_client(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            adb = root / "adb"
            adb.write_text(FAKE_ADB, encoding="utf-8")
            adb.chmod(0o755)
            env = {
                **os.environ,
                "PETER_ZHOU_ADB": str(adb),
                "FAKE_ADB_LOG": str(root / "adb.log"),
                "FAKE_ADB_INSTALLED": str(root / "installed"),
            }

            result = subprocess.run(
                [
                    str(CLIENT / "install.sh"),
                    "--serial",
                    "192.168.50.15:5555",
                    "--tcl-vendor",
                    "--json",
                ],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "installed")
            self.assertEqual(payload["package"], "com.peterzhou.tv")
            self.assertEqual(payload["installer"], "tcl_package_installer_renew")
            calls = [
                json.loads(line)
                for line in (root / "adb.log").read_text(encoding="utf-8").splitlines()
            ]
            service_call = next(call for call in calls if "startservice" in call)
            self.assertIn(
                "com.tcl.packageinstaller.service.renew.PackageInstallerService",
                service_call,
            )
            self.assertIn("com.peterzhou.tv", service_call)
            version_index = service_call.index("version_code")
            self.assertEqual(service_call[version_index + 1], "5")
            self.assertIn(
                [
                    "-s",
                    "192.168.50.15:5555",
                    "shell",
                    "appops",
                    "set",
                    "com.peterzhou.tv",
                    "SYSTEM_ALERT_WINDOW",
                    "allow",
                ],
                calls,
            )
            self.assertIn(
                [
                    "-s",
                    "192.168.50.15:5555",
                    "shell",
                    "dumpsys",
                    "package",
                    "com.peterzhou.tv",
                ],
                calls,
            )
            serialized = json.dumps(calls)
            self.assertNotIn("com.peterzhou.tvpoc", serialized)
            self.assertNotIn("android.intent.action.VIEW", serialized)

    def test_tcl_update_reinstalls_only_the_fixed_package_when_vendor_keeps_the_old_version(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            adb = root / "adb"
            adb.write_text(FAKE_ADB, encoding="utf-8")
            adb.chmod(0o755)
            env = {
                **os.environ,
                "PETER_ZHOU_ADB": str(adb),
                "FAKE_ADB_LOG": str(root / "adb.log"),
                "FAKE_ADB_INSTALLED": str(root / "installed"),
                "FAKE_ADB_STALE_VERSION": "1",
            }
            (root / "installed").write_text("4", encoding="utf-8")

            result = subprocess.run(
                [
                    str(CLIENT / "install.sh"),
                    "--serial",
                    "192.168.50.15:5555",
                    "--tcl-vendor",
                    "--json",
                ],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            calls = [
                json.loads(line)
                for line in (root / "adb.log").read_text(encoding="utf-8").splitlines()
            ]
            self.assertIn(
                ["-s", "192.168.50.15:5555", "uninstall", "com.peterzhou.tv"],
                calls,
            )
            vendor_installs = [
                call
                for call in calls
                if "com.tcl.packageinstaller.service.renew.PackageInstallerService" in call
            ]
            self.assertEqual(len(vendor_installs), 1)


if __name__ == "__main__":
    unittest.main()
