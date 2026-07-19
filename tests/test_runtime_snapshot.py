import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "peter-zhou" / "scripts" / "runtime_snapshot.py"


class RuntimeSnapshotTests(unittest.TestCase):
    def test_pull_atomically_replaces_development_snapshot(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            snapshot = root / "runtime-data"
            snapshot.mkdir()
            (snapshot / "stale.txt").write_text("stale", encoding="utf-8")
            bin_dir = root / "bin"
            bin_dir.mkdir()
            args_log = root / "rsync-args.json"
            rsync = bin_dir / "rsync"
            rsync.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "from pathlib import Path\n"
                f"Path({str(args_log)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n"
                "dest = Path(sys.argv[-1])\n"
                "dest.mkdir(parents=True, exist_ok=True)\n"
                "(dest / 'mistake-bank').mkdir(exist_ok=True)\n"
                "(dest / 'mistake-bank' / 'math.json').write_text('[]', encoding='utf-8')\n"
                "print('>f+++++++++ mistake-bank/math.json')\n",
                encoding="utf-8",
            )
            rsync.chmod(0o755)
            env = os.environ.copy()
            env.pop("SSHPASS", None)
            env["PATH"] = f"{bin_dir}:{env['PATH']}"

            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "pull",
                    "--ssh-target",
                    "student@runtime-host.local",
                    "--remote-data-dir",
                    "/Users/student/project/data",
                    "--snapshot-dir",
                    str(snapshot),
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
            self.assertEqual(payload["schema_version"], "runtime_data_snapshot.v1")
            self.assertEqual(payload["direction"], "runtime-to-development")
            self.assertEqual(payload["status"], "updated")
            self.assertEqual(payload["changed_item_count"], 1)
            self.assertFalse((snapshot / "stale.txt").exists())
            self.assertTrue((snapshot / "mistake-bank" / "math.json").is_file())
            args = json.loads(args_log.read_text(encoding="utf-8"))
            self.assertIn("--itemize-changes", args)
            self.assertIn("student@runtime-host.local:/Users/student/project/data/", args)

    def test_pull_refuses_to_replace_repository_production_data(self):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "pull",
                "--ssh-target",
                "student@runtime-host.local",
                "--remote-data-dir",
                "/Users/student/project/data",
                "--snapshot-dir",
                str(ROOT / "data" / "snapshot"),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("development snapshot", result.stderr)


if __name__ == "__main__":
    unittest.main()
