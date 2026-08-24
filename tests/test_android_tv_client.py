from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "clients" / "android-tv"


def android_sdk_root() -> Path:
    configured = os.environ.get("ANDROID_SDK_ROOT")
    if configured:
        return Path(configured).expanduser()
    return Path("/opt/homebrew/share/android-commandlinetools")


class AndroidTvClientTests(unittest.TestCase):
    def test_debug_build_produces_a_tv_only_offline_content_runtime(self):
        sdk_root = android_sdk_root()
        required = [
            sdk_root / "build-tools" / "35.0.0" / "aapt2",
            sdk_root / "build-tools" / "35.0.0" / "d8",
            sdk_root / "platforms" / "android-35" / "android.jar",
        ]
        if not all(path.exists() for path in required):
            self.skipTest("Android SDK build tools 35.0.0 are unavailable")

        result = subprocess.run(
            [str(CLIENT / "build.sh"), "--json"],
            cwd=ROOT,
            env={**os.environ, "ANDROID_SDK_ROOT": str(sdk_root)},
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["schema_version"], "peter_zhou_tv_build.v1")
        self.assertEqual(payload["status"], "built")
        self.assertEqual(payload["package"], "com.peterzhou.tv")
        apk_path = Path(payload["apk"])
        self.assertTrue(apk_path.is_file())
        badging = (CLIENT / "build" / "badging.txt").read_text(encoding="utf-8")
        permissions = (CLIENT / "build" / "permissions.txt").read_text(encoding="utf-8")
        contents = (CLIENT / "build" / "contents.txt").read_text(encoding="utf-8")
        manifest = subprocess.run(
            [
                str(sdk_root / "build-tools" / "35.0.0" / "aapt2"),
                "dump",
                "xmltree",
                "--file",
                "AndroidManifest.xml",
                str(apk_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertIn("package: name='com.peterzhou.tv'", badging)
        self.assertIn("com.peterzhou.tv.MainActivity", badging)
        self.assertIn("android.software.leanback", badging)
        self.assertNotIn("android.permission.INTERNET", permissions)
        self.assertIn("android.permission.SYSTEM_ALERT_WINDOW", permissions)
        self.assertIn('=".DisplayOverlayService"', manifest)
        self.assertIn("android:launchMode", manifest)
        self.assertRegex(manifest, r"android:launchMode\([^\n]+\)=1")
        self.assertIn("assets/runtime/mathjax/tex-svg.js", contents)
        self.assertNotIn("mistake-bank", contents)
        self.assertNotIn("knowledge-modules", contents)
        self.assertNotIn("explanation-pages", contents)


if __name__ == "__main__":
    unittest.main()
