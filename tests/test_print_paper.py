import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "peter-zhou" / "scripts" / "print_paper.py"


class PrintPaperTests(unittest.TestCase):
    def test_discover_lists_configured_and_network_printers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            lpstat = bin_dir / "lpstat"
            lpstat.write_text("#!/bin/sh\necho Peter_Zhou_EPSON_L3160\n", encoding="utf-8")
            lpstat.chmod(0o755)
            ippfind = bin_dir / "ippfind"
            ippfind.write_text(
                "#!/bin/sh\n"
                "echo 'EPSON L3160 Series'\n"
                "echo 'ipp://EPSONB31A96.local:631/ipp/print'\n",
                encoding="utf-8",
            )
            ippfind.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}:{env['PATH']}"

            result = subprocess.run(
                [sys.executable, str(SCRIPT), "discover", "--json"],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["schema_version"], "printer_discovery.v1")
            self.assertEqual(payload["configured_printers"], ["Peter_Zhou_EPSON_L3160"])
            self.assertEqual(
                payload["network_printers"],
                [
                    {
                        "name": "EPSON L3160 Series",
                        "uri": "ipp://EPSONB31A96.local:631/ipp/print",
                    }
                ],
            )

    def test_setup_creates_driverless_ipp_queue_without_printing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            args_log = root / "lpadmin-args.json"
            lpadmin = bin_dir / "lpadmin"
            lpadmin.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "from pathlib import Path\n"
                f"Path({str(args_log)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n",
                encoding="utf-8",
            )
            lpadmin.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}:{env['PATH']}"

            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "setup",
                    "--printer",
                    "Peter_Zhou_EPSON_L3160",
                    "--uri",
                    "ipp://EPSONB31A96.local:631/ipp/print",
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
            self.assertEqual(payload["schema_version"], "printer_setup.v1")
            self.assertEqual(payload["status"], "configured")
            self.assertEqual(payload["printer"], "Peter_Zhou_EPSON_L3160")
            self.assertEqual(
                json.loads(args_log.read_text(encoding="utf-8")),
                [
                    "-p",
                    "Peter_Zhou_EPSON_L3160",
                    "-E",
                    "-v",
                    "ipp://EPSONB31A96.local:631/ipp/print",
                    "-m",
                    "everywhere",
                ],
            )

    def test_pdf_dry_run_builds_default_monochrome_a4_plan(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            paper = Path(temp_dir) / "paper.pdf"
            paper.write_bytes(b"%PDF-1.4\n% test paper\n")

            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "print",
                    "--input",
                    str(paper),
                    "--printer",
                    "Peter_Zhou_EPSON_L3160",
                    "--dry-run",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["schema_version"], "print_job.v1")
            self.assertEqual(payload["status"], "planned")
            self.assertEqual(payload["document_format"], "pdf")
            self.assertEqual(payload["printer"], "Peter_Zhou_EPSON_L3160")
            self.assertEqual(payload["copies"], 1)
            self.assertEqual(payload["media"], "iso_a4_210x297mm")
            self.assertEqual(payload["color_mode"], "monochrome")
            self.assertEqual(payload["sides"], "one-sided")
            self.assertNotIn("job_id", payload)

    def test_only_valid_pdf_and_png_assets_are_accepted(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            png = root / "paper.png"
            png.write_bytes(b"\x89PNG\r\n\x1a\nrest")
            valid = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "print",
                    "--input",
                    str(png),
                    "--printer",
                    "test-printer",
                    "--dry-run",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(valid.returncode, 0, valid.stderr)
            self.assertEqual(json.loads(valid.stdout)["document_format"], "png")

            fake_pdf = root / "not-really.pdf"
            fake_pdf.write_text("plain text", encoding="utf-8")
            invalid = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "print",
                    "--input",
                    str(fake_pdf),
                    "--printer",
                    "test-printer",
                    "--dry-run",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(invalid.returncode, 0)
            self.assertIn("valid PDF or PNG", invalid.stderr)

    def test_submit_returns_cups_job_id(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            paper = root / "paper.pdf"
            paper.write_bytes(b"%PDF-1.4\n% test paper\n")
            bin_dir = root / "bin"
            bin_dir.mkdir()
            lp_log = root / "lp-args.json"
            fake_lp = bin_dir / "lp"
            fake_lp.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "from pathlib import Path\n"
                f"Path({str(lp_log)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n"
                "print('请求 id 是 Peter_Zhou_EPSON_L3160-42（1 个文件）')\n",
                encoding="utf-8",
            )
            fake_lp.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}:{env['PATH']}"

            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "print",
                    "--input",
                    str(paper),
                    "--printer",
                    "Peter_Zhou_EPSON_L3160",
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
            self.assertEqual(payload["status"], "submitted")
            self.assertEqual(payload["job_id"], "Peter_Zhou_EPSON_L3160-42")
            args = json.loads(lp_log.read_text(encoding="utf-8"))
            self.assertIn("print-color-mode=monochrome", args)
            self.assertIn("media=iso_a4_210x297mm", args)
            self.assertIn("sides=one-sided", args)


if __name__ == "__main__":
    unittest.main()
