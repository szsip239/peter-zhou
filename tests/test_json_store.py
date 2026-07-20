from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
STORE_SCRIPT = ROOT / "skills" / "peter-zhou" / "scripts" / "json_store.py"


class JsonStoreTests(unittest.TestCase):
    def test_atomic_text_and_bytes_replace_existing_files(self):
        script_dir = STORE_SCRIPT.parent
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            text_path = root / "page.html"
            bytes_path = root / "figure.png"
            text_path.write_text("old", encoding="utf-8")
            bytes_path.write_bytes(b"old")

            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "import sys; "
                        f"sys.path.insert(0, {str(script_dir)!r}); "
                        "from json_store import atomic_write_bytes, atomic_write_text; "
                        f"atomic_write_text({str(text_path)!r}, 'new'); "
                        f"atomic_write_bytes({str(bytes_path)!r}, b'new')"
                    ),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(text_path.read_text(encoding="utf-8"), "new")
            self.assertEqual(bytes_path.read_bytes(), b"new")
            self.assertEqual(list(root.glob(".*.tmp")), [])

    def run_append(
        self,
        kind: str,
        store_path: Path,
        record: dict,
    ) -> subprocess.CompletedProcess[str]:
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as fp:
            json.dump(record, fp)
            record_path = Path(fp.name)
        try:
            return subprocess.run(
                [
                    sys.executable,
                    str(STORE_SCRIPT),
                    "append",
                    "--kind",
                    kind,
                    "--store",
                    str(store_path),
                    "--record",
                    str(record_path),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
        finally:
            record_path.unlink(missing_ok=True)

    def run_update_source_status(
        self,
        store_path: Path,
        file_name: str,
        status: str,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(STORE_SCRIPT),
                "update-source-status",
                "--store",
                str(store_path),
                "--file-name",
                file_name,
                "--status",
                status,
                "--timestamp",
                "2026-06-21T10:30:00+08:00",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_append_validates_record_and_preserves_store_on_failure(self):
        valid = {
            "file_name": "IMG_2026620_152551.pdf",
            "paper_id": "2026620-152551",
            "status": "new",
            "paper_name": "",
            "paper_date": "2026-06-20",
            "subject": "math",
            "processed_at": None,
            "confirmed_at": None,
            "retry_count": 0,
        }
        invalid = dict(valid)
        invalid.pop("file_name")

        with tempfile.TemporaryDirectory() as temp_dir:
            store_path = Path(temp_dir) / "source-documents.json"
            store_path.write_text("[]", encoding="utf-8")

            accepted = self.run_append("source-document", store_path, valid)
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            self.assertEqual(len(json.loads(store_path.read_text(encoding="utf-8"))), 1)

            rejected = self.run_append("source-document", store_path, invalid)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("file_name", rejected.stderr)
            self.assertEqual(len(json.loads(store_path.read_text(encoding="utf-8"))), 1)

    def test_update_source_status_enforces_transition_and_preserves_store_on_failure(self):
        record = {
            "file_name": "IMG_2026620_152551.pdf",
            "paper_id": "2026620-152551",
            "status": "processed",
            "paper_name": "六月数学练习",
            "paper_date": "2026-06-20",
            "subject": "math",
            "processed_at": "2026-06-21T10:00:00+08:00",
            "confirmed_at": None,
            "retry_count": 0,
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            store_path = Path(temp_dir) / "source-documents.json"
            store_path.write_text(json.dumps([record]), encoding="utf-8")

            accepted = self.run_update_source_status(store_path, record["file_name"], "confirmed")
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            current = json.loads(store_path.read_text(encoding="utf-8"))[0]
            self.assertEqual(current["status"], "confirmed")
            self.assertEqual(current["confirmed_at"], "2026-06-21T10:30:00+08:00")

            rejected = self.run_update_source_status(store_path, record["file_name"], "processed")
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("status transition", rejected.stderr)
            current = json.loads(store_path.read_text(encoding="utf-8"))[0]
            self.assertEqual(current["status"], "confirmed")


if __name__ == "__main__":
    unittest.main()
