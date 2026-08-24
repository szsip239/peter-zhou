from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SYNC = ROOT / "skills" / "peter-zhou" / "scripts" / "ssh_source_sync.py"


class SshSourceSyncTests(unittest.TestCase):
    def prepare_fake_transport(self, root: Path, inventory: list[dict[str, object]]) -> tuple[Path, Path]:
        bin_dir = root / "bin"
        bin_dir.mkdir()
        ssh = bin_dir / "ssh"
        ssh.write_text(
            "#!/bin/sh\nprintf '%s\\n' " + repr(json.dumps(inventory, ensure_ascii=False)) + "\n",
            encoding="utf-8",
        )
        ssh.chmod(0o755)
        marker = root / "scp-called"
        scp = bin_dir / "scp"
        scp.write_text(
            "#!/usr/bin/env python3\n"
            "from pathlib import Path\n"
            "import sys\n"
            f"Path({str(marker)!r}).write_text('called', encoding='utf-8')\n"
            "Path(sys.argv[-1]).write_bytes(b'fake standalone image')\n",
            encoding="utf-8",
        )
        scp.chmod(0o755)
        return bin_dir, marker

    def run_refresh(
        self,
        root: Path,
        bin_dir: Path,
        *extra: str,
        use_password: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        if use_password:
            env["SSHPASS"] = "test-only-password"
        else:
            env.pop("SSHPASS", None)
        env["PATH"] = f"{bin_dir}:{env['PATH']}"
        return subprocess.run(
            [
                sys.executable,
                str(SYNC),
                "refresh",
                "--ssh-target",
                "student@source-host",
                "--remote-dir",
                "C:\\StudentPapers",
                "--cache-dir",
                str(root / "cache"),
                "--data-dir",
                str(root / "data"),
                "--now",
                "2026-07-12T12:00:00+08:00",
                "--json",
                *extra,
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

    def test_password_transport_disables_other_authentication_methods(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            bin_dir, _ = self.prepare_fake_transport(root, [])
            auth_log = root / "sshpass-args.json"
            sshpass = bin_dir / "sshpass"
            sshpass.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, sys\n"
                "from pathlib import Path\n"
                f"Path({str(auth_log)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n"
                "args = sys.argv[1:]\n"
                "if args and args[0] == '-e': args = args[1:]\n"
                "os.execvp(args[0], args)\n",
                encoding="utf-8",
            )
            sshpass.chmod(0o755)

            result = self.run_refresh(root, bin_dir, use_password=True)

            self.assertEqual(result.returncode, 0, result.stderr)
            args = json.loads(auth_log.read_text(encoding="utf-8"))
            joined = " ".join(args)
            self.assertIn("PreferredAuthentications=password", joined)
            self.assertIn("PubkeyAuthentication=no", joined)
            self.assertIn("KbdInteractiveAuthentication=no", joined)

    def test_identity_transport_uses_only_the_configured_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            bin_dir, _ = self.prepare_fake_transport(root, [])
            identity_file = root / "source_ed25519"
            identity_file.write_text("test-only-key", encoding="utf-8")
            auth_log = root / "ssh-args.json"
            ssh = bin_dir / "ssh"
            ssh.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "from pathlib import Path\n"
                f"Path({str(auth_log)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n"
                "print('[]')\n",
                encoding="utf-8",
            )
            ssh.chmod(0o755)

            result = self.run_refresh(
                root,
                bin_dir,
                "--identity-file",
                str(identity_file),
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            args = json.loads(auth_log.read_text(encoding="utf-8"))
            joined = " ".join(args)
            self.assertIn(f"-i {identity_file.resolve()}", joined)
            self.assertIn("BatchMode=yes", joined)
            self.assertIn("PreferredAuthentications=publickey", joined)
            self.assertIn("PasswordAuthentication=no", joined)
            self.assertIn("IdentitiesOnly=yes", joined)

    def test_refresh_downloads_only_new_remote_files_and_prepares_queue(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            bin_dir, marker = self.prepare_fake_transport(
                root,
                [
                    {
                        "name": "IMG_20260712_new.jpg",
                        "size": 1234,
                        "last_write_time": "2026-07-12T11:00:00",
                    },
                    {"name": "notes.txt", "size": 20, "last_write_time": "2026-07-12T11:00:00"},
                ],
            )

            result = self.run_refresh(root, bin_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(
                summary["schema_version"], "peter_zhou_ssh_source_refresh.v1"
            )
            self.assertEqual(summary["remote_discovered"], 1)
            self.assertEqual(summary["downloaded"], 1)
            self.assertEqual(summary["pending_intake_count"], 1)
            self.assertEqual(summary["manifest_count"], 1)
            self.assertTrue(marker.exists())
            source_docs = json.loads(
                (root / "data" / "source-documents.json").read_text(encoding="utf-8")
            )
            self.assertEqual(source_docs[0]["status"], "new")
            self.assertNotIn("ssh_target", summary)

    def test_refresh_skips_registered_completed_file_without_downloading(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            inventory = [
                {
                    "name": "IMG_20260712_done.jpg",
                    "size": 1234,
                    "last_write_time": "2026-07-12T11:00:00",
                }
            ]
            bin_dir, marker = self.prepare_fake_transport(root, inventory)
            data_dir = root / "data"
            data_dir.mkdir()
            (data_dir / "source-documents.json").write_text(
                json.dumps(
                    [
                        {
                            "file_name": "IMG_20260712_done.jpg",
                            "paper_id": "20260712-done",
                            "status": "processed",
                            "paper_name": "done",
                            "paper_date": "2026-07-12",
                            "subject": "math",
                            "processed_at": "2026-07-12T11:30:00+08:00",
                            "confirmed_at": None,
                            "retry_count": 0,
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            result = self.run_refresh(root, bin_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["downloaded"], 0)
            self.assertEqual(summary["already_registered"], 1)
            self.assertEqual(summary["pending_intake_count"], 0)
            self.assertFalse(marker.exists())

    def test_refresh_reports_remote_transport_failure_without_writing_queue(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            ssh = bin_dir / "ssh"
            ssh.write_text(
                "#!/bin/sh\n"
                "echo 'ssh target private-user@internal-source.invalid identity /home/private-user/.ssh/source_key failed' >&2\n"
                "exit 23\n",
                encoding="utf-8",
            )
            ssh.chmod(0o755)

            result = self.run_refresh(root, bin_dir)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("remote_inventory_failed", result.stderr)
            self.assertIn("exit=23", result.stderr)
            self.assertNotIn("internal-source.invalid", result.stderr)
            self.assertNotIn("private-user@", result.stderr)
            self.assertNotIn("/home/private-user", result.stderr)
            self.assertLess(len(result.stderr), 200)
            self.assertFalse((root / "data" / "source-documents.json").exists())

    def test_refresh_redacts_remote_download_transport_details(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            bin_dir, _ = self.prepare_fake_transport(
                root,
                [
                    {
                        "name": "paper.jpg",
                        "size": 1234,
                        "last_write_time": "2026-07-12T11:00:00",
                    }
                ],
            )
            scp = bin_dir / "scp"
            scp.write_text(
                "#!/bin/sh\n"
                "echo 'scp private-user@internal-source.invalid:/secret via /home/private-user/.ssh/source_key failed' >&2\n"
                "exit 17\n",
                encoding="utf-8",
            )
            scp.chmod(0o755)

            result = self.run_refresh(root, bin_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["download_failed"], 1)
            error = summary["download_failures"][0]["error"]
            self.assertIn("remote_download_failed", error)
            self.assertIn("exit=17", error)
            self.assertNotIn("internal-source.invalid", error)
            self.assertNotIn("private-user@", error)
            self.assertNotIn("/home/private-user", error)


if __name__ == "__main__":
    unittest.main()
