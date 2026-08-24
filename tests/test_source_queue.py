from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE_QUEUE = ROOT / "skills" / "peter-zhou" / "scripts" / "source_queue.py"


def write_minimal_pdf(path: Path) -> None:
    path.write_bytes(
        b"""%PDF-1.4
1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj
2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj
3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj
4 0 obj << /Length 44 >> stream
BT /F1 18 Tf 50 100 Td (Test PDF) Tj ET
endstream endobj
5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj
xref
0 6
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
0000000232 00000 n 
0000000326 00000 n 
trailer << /Root 1 0 R /Size 6 >>
startxref
396
%%EOF
"""
    )


class SourceQueueTests(unittest.TestCase):
    def run_prepare(
        self,
        source_dir: Path,
        data_dir: Path,
        *extra_args: str,
        env=None,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SOURCE_QUEUE),
                "prepare",
                "--source-dir",
                str(source_dir),
                "--data-dir",
                str(data_dir),
                "--json",
                *extra_args,
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

    def test_prepare_scans_only_top_level_supported_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "source"
            data_dir = root / "data"
            source_dir.mkdir()
            (source_dir / "IMG_2026620_152551.jpg").write_bytes(b"not decoded during scan")
            (source_dir / "notes.txt").write_text("ignore", encoding="utf-8")
            nested = source_dir / "nested"
            nested.mkdir()
            (nested / "IMG_20260101_000000.png").write_bytes(b"ignored nested image")

            result = self.run_prepare(source_dir, data_dir)
            self.assertEqual(result.returncode, 0, result.stderr)

            summary = json.loads(result.stdout)
            self.assertEqual(summary["discovered"], 1)
            self.assertEqual(summary["pending"], 1)

            source_docs = json.loads((data_dir / "source-documents.json").read_text(encoding="utf-8"))
            self.assertEqual(len(source_docs), 1)
            self.assertEqual(source_docs[0]["file_name"], "IMG_2026620_152551.jpg")
            self.assertEqual(source_docs[0]["paper_id"], "2026620-152551")
            self.assertEqual(source_docs[0]["paper_date"], "2026-06-20")
            self.assertEqual(source_docs[0]["status"], "new")
            self.assertEqual(source_docs[0]["subject"], "unknown")

    def test_prepare_skips_completed_sources_and_requires_explicit_failed_retry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "source"
            data_dir = root / "data"
            source_dir.mkdir()
            data_dir.mkdir()
            (source_dir / "IMG_20260620_done.jpg").write_bytes(b"done")
            (source_dir / "IMG_20260621_retry.jpg").write_bytes(b"retry")
            existing = [
                {
                    "file_name": "IMG_20260620_done.jpg",
                    "paper_id": "20260620-done",
                    "status": "processed",
                    "paper_name": "done paper",
                    "paper_date": "2026-06-20",
                    "subject": "math",
                    "processed_at": "2026-06-21T10:00:00+08:00",
                    "confirmed_at": None,
                    "retry_count": 0,
                },
                {
                    "file_name": "IMG_20260621_retry.jpg",
                    "paper_id": "20260621-retry",
                    "status": "failed",
                    "paper_name": "",
                    "paper_date": "2026-06-21",
                    "subject": "unknown",
                    "processed_at": None,
                    "confirmed_at": None,
                    "retry_count": 1,
                },
            ]
            (data_dir / "source-documents.json").write_text(json.dumps(existing), encoding="utf-8")

            no_retry = self.run_prepare(source_dir, data_dir)
            self.assertEqual(no_retry.returncode, 0, no_retry.stderr)
            self.assertEqual(json.loads(no_retry.stdout)["pending"], 0)
            self.assertEqual(json.loads(no_retry.stdout)["skipped"], 2)

            retry = self.run_prepare(
                source_dir,
                data_dir,
                "--retry-failed",
                "--now",
                "2026-06-21T10:45:00+08:00",
            )
            self.assertEqual(retry.returncode, 0, retry.stderr)
            retry_summary = json.loads(retry.stdout)
            self.assertEqual(retry_summary["pending"], 1)
            self.assertEqual(retry_summary["skipped"], 1)
            source_docs = json.loads((data_dir / "source-documents.json").read_text(encoding="utf-8"))
            retried = next(doc for doc in source_docs if doc["file_name"] == "IMG_20260621_retry.jpg")
            self.assertEqual(retried["retry_count"], 2)
            self.assertEqual(retried["retry_requested_at"], "2026-06-21T10:45:00+08:00")

    def test_prepare_emits_pdf_and_image_source_manifests(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "source"
            data_dir = root / "data"
            source_dir.mkdir()
            write_minimal_pdf(source_dir / "IMG_20260620_101010.pdf")
            (source_dir / "IMG_20260621_111111.png").write_bytes(b"standalone image")

            result = self.run_prepare(source_dir, data_dir)
            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["manifest_count"], 2)

            manifests = {manifest["source_file_name"]: manifest for manifest in summary["manifests"]}
            pdf_manifest = manifests["IMG_20260620_101010.pdf"]
            self.assertEqual(pdf_manifest["source_type"], "pdf")
            self.assertTrue(Path(pdf_manifest["document_image_path"]).exists())
            self.assertTrue(pdf_manifest["document_image_ref"].endswith("document.png"))
            self.assertEqual([page["page_number"] for page in pdf_manifest["pages"]], [1])
            self.assertTrue(Path(pdf_manifest["pages"][0]["image_path"]).exists())
            self.assertTrue(pdf_manifest["pages"][0]["image_ref"].endswith("page-001.png"))

            image_manifest = manifests["IMG_20260621_111111.png"]
            self.assertEqual(image_manifest["source_type"], "image")
            self.assertEqual(image_manifest["document_image_path"], str(source_dir / "IMG_20260621_111111.png"))
            self.assertEqual(len(image_manifest["pages"]), 1)
            self.assertEqual(image_manifest["pages"][0]["image_path"], str(source_dir / "IMG_20260621_111111.png"))

            for manifest in summary["manifests"]:
                self.assertTrue(Path(manifest["manifest_path"]).exists())

    def test_prepare_uses_explicit_pdf_renderer_when_homebrew_is_not_on_path(self):
        renderer = shutil.which("pdftoppm")
        if not renderer:
            self.skipTest("pdftoppm is required for the source queue integration test")

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "source"
            data_dir = root / "data"
            source_dir.mkdir()
            write_minimal_pdf(source_dir / "paper.pdf")
            env = dict(os.environ)
            env["PATH"] = "/usr/bin:/bin"
            env["PETER_ZHOU_PDFTOPPM"] = renderer

            result = self.run_prepare(source_dir, data_dir, env=env)

            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = json.loads(result.stdout)["manifests"][0]
            self.assertTrue(Path(manifest["pages"][0]["image_path"]).is_file())

    def test_pdf_manifest_reports_render_duration_and_cache_reuse(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "source"
            data_dir = root / "data"
            source_dir.mkdir()
            write_minimal_pdf(source_dir / "IMG_20260620_101010.pdf")

            first = self.run_prepare(source_dir, data_dir)
            self.assertEqual(first.returncode, 0, first.stderr)
            first_manifest = json.loads(first.stdout)["manifests"][0]
            first_metrics = first_manifest["preparation_metrics"]
            self.assertFalse(first_metrics["rendered_pages_cache_hit"])
            self.assertGreaterEqual(first_metrics["pdf_render_ms"], 0)

            second = self.run_prepare(source_dir, data_dir)
            self.assertEqual(second.returncode, 0, second.stderr)
            second_manifest = json.loads(second.stdout)["manifests"][0]
            second_metrics = second_manifest["preparation_metrics"]
            self.assertTrue(second_metrics["rendered_pages_cache_hit"])
            self.assertEqual(second_metrics["pdf_render_ms"], 0)

    def test_prepare_continues_after_per_file_failure(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_dir = root / "source"
            data_dir = root / "data"
            source_dir.mkdir()
            (source_dir / "IMG_20260620_bad.pdf").write_bytes(b"not a valid pdf")
            (source_dir / "IMG_20260621_ok.jpg").write_bytes(b"standalone image")

            result = self.run_prepare(
                source_dir,
                data_dir,
                "--now",
                "2026-06-21T11:00:00+08:00",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["discovered"], 2)
            self.assertEqual(summary["failed"], 1)
            self.assertEqual(summary["pending"], 1)
            self.assertEqual(summary["manifest_count"], 1)
            self.assertEqual(summary["manifests"][0]["source_file_name"], "IMG_20260621_ok.jpg")

            source_docs = json.loads((data_dir / "source-documents.json").read_text(encoding="utf-8"))
            failed = next(doc for doc in source_docs if doc["file_name"] == "IMG_20260620_bad.pdf")
            self.assertEqual(failed["status"], "failed")
            self.assertIn("failed to render PDF", failed["error_message"])
            self.assertEqual(failed["failed_at"], "2026-06-21T11:00:00+08:00")


if __name__ == "__main__":
    unittest.main()
