from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "install.py"


class InstallerTests(unittest.TestCase):
    def run_installer(self, home: Path, source_dir: Path) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["HOME"] = str(home)
        env.pop("CODEX_HOME", None)
        env.pop("PETER_ZHOU_CONFIG", None)
        return subprocess.run(
            [
                sys.executable,
                str(INSTALLER),
                "--source-dir",
                str(source_dir),
                "--agent",
                "codex",
                "--skip-checks",
                "--json",
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_installer_links_skill_and_initializes_private_runtime(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            home = root / "home"
            source_dir = root / "papers"
            home.mkdir()
            source_dir.mkdir()

            result = self.run_installer(home, source_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["agents"], ["codex"])
            self.assertFalse(payload["dependencies_installed"])
            link = home / ".codex" / "skills" / "peter-zhou"
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.resolve(), (ROOT / "skills" / "peter-zhou").resolve())
            config = json.loads(
                (home / ".peter-zhou" / "config.json").read_text(encoding="utf-8")
            )
            self.assertEqual(config["source"]["directory"], str(source_dir.resolve()))
            self.assertEqual(config["data_dir"], str((home / ".peter-zhou" / "data").resolve()))

    def test_installer_is_idempotent_for_the_same_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            home = root / "home"
            source_dir = root / "papers"
            home.mkdir()
            source_dir.mkdir()

            first = self.run_installer(home, source_dir)
            second = self.run_installer(home, source_dir)

            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(json.loads(second.stdout)["runtime_config"], "reused")
            self.assertEqual(json.loads(second.stdout)["skill_links"][0]["status"], "reused")


if __name__ == "__main__":
    unittest.main()
