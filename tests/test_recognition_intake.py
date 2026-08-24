from __future__ import annotations

from pathlib import Path
import base64
import json
import subprocess
import sys
import tempfile
import unittest

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
INTAKE = ROOT / "skills" / "peter-zhou" / "scripts" / "intake_recognition.py"
FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "recognition_result.json"
)


PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII="
)


class RecognitionIntakeTests(unittest.TestCase):
    def run_ingest(
        self,
        data_dir: Path,
        recognition_result: Path,
        source_manifest: Path,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(INTAKE),
                "ingest",
                "--data-dir",
                str(data_dir),
                "--recognition-result",
                str(recognition_result),
                "--source-manifest",
                str(source_manifest),
                "--now",
                "2026-06-21T12:00:00+08:00",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_review_report(self, data_dir: Path, paper_id: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(INTAKE),
                "review-report",
                "--data-dir",
                str(data_dir),
                "--paper-id",
                paper_id,
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_apply_review(
        self,
        data_dir: Path,
        paper_id: str,
        updates_path: Path,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(INTAKE),
                "apply-review",
                "--data-dir",
                str(data_dir),
                "--paper-id",
                paper_id,
                "--updates",
                str(updates_path),
                "--confirm",
                "--now",
                "2026-06-21T12:30:00+08:00",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_repair_crops(
        self,
        data_dir: Path,
        paper_id: str,
        updates_path: Path,
        source_manifest: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        command = [
            sys.executable,
            str(INTAKE),
            "repair-crops",
            "--data-dir",
            str(data_dir),
            "--paper-id",
            paper_id,
            "--updates",
            str(updates_path),
            "--json",
        ]
        if source_manifest:
            command.extend(["--source-manifest", str(source_manifest)])
        return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)

    def prepare_valid_ingested_data(self, root: Path) -> Path:
        data_dir = root / "data"
        page_path = root / "page-001.png"
        page_path.write_bytes(PNG_1X1)
        manifest = {
            "paper_id": "2026620-152551",
            "source_file_name": "IMG_2026620_152551.pdf",
            "source_path": str(root / "IMG_2026620_152551.pdf"),
            "source_type": "pdf",
            "paper_name": "",
            "paper_date": "2026-06-20",
            "subject": "unknown",
            "status": "pending",
            "pages": [{"page_number": 1, "image_path": str(page_path), "image_ref": "page-001.png"}],
            "manifest_path": str(root / "source-manifest.json"),
        }
        manifest_path = root / "source-manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        source_docs = [
            {
                "file_name": "IMG_2026620_152551.pdf",
                "paper_id": "2026620-152551",
                "status": "new",
                "paper_name": "",
                "paper_date": "2026-06-20",
                "subject": "unknown",
                "processed_at": None,
                "confirmed_at": None,
                "retry_count": 0,
            }
        ]
        data_dir.mkdir()
        (data_dir / "source-documents.json").write_text(json.dumps(source_docs), encoding="utf-8")
        result = self.run_ingest(data_dir, FIXTURE, manifest_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        return data_dir

    def test_ingest_recognition_result_persists_raw_mistakes_and_processed_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            page_path = root / "page-001.png"
            page_path.write_bytes(PNG_1X1)
            manifest = {
                "paper_id": "2026620-152551",
                "source_file_name": "IMG_2026620_152551.pdf",
                "source_path": str(root / "IMG_2026620_152551.pdf"),
                "source_type": "pdf",
                "paper_name": "",
                "paper_date": "2026-06-20",
                "subject": "unknown",
                "status": "pending",
                "pages": [
                    {
                        "page_number": 1,
                        "image_path": str(page_path),
                        "image_ref": "rendered-pages/2026620-152551/page-001.png",
                    }
                ],
                "manifest_path": str(root / "source-manifest.json"),
            }
            manifest_path = root / "source-manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            source_docs = [
                {
                    "file_name": "IMG_2026620_152551.pdf",
                    "paper_id": "2026620-152551",
                    "status": "new",
                    "paper_name": "",
                    "paper_date": "2026-06-20",
                    "subject": "unknown",
                    "processed_at": None,
                    "confirmed_at": None,
                    "retry_count": 0,
                }
            ]
            data_dir.mkdir()
            (data_dir / "source-documents.json").write_text(json.dumps(source_docs), encoding="utf-8")

            result = self.run_ingest(data_dir, FIXTURE, manifest_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["persisted"], 1)
            self.assertEqual(summary["review_report"]["wrong_question_count"], 1)

            mistakes = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(len(mistakes), 1)
            self.assertEqual(mistakes[0]["wrong_question_id"], "math-0001")
            self.assertEqual(mistakes[0]["paper_name"], "June math practice")
            self.assertEqual(mistakes[0]["crop_image_ref"], "mistake-crops/2026620-152551__math-0001.png")
            self.assertTrue((data_dir / mistakes[0]["crop_image_ref"]).exists())

            updated_sources = json.loads((data_dir / "source-documents.json").read_text(encoding="utf-8"))
            self.assertEqual(updated_sources[0]["status"], "processed")
            self.assertEqual(updated_sources[0]["processed_at"], "2026-06-21T12:00:00+08:00")
            self.assertEqual(updated_sources[0]["paper_name"], "June math practice")
            self.assertEqual(updated_sources[0]["subject"], "math")

    def test_ingest_crops_question_region_from_normalized_bbox(self):
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            data_dir.mkdir()
            page_path = root / "page-001.png"
            image = Image.new("RGB", (100, 100), "white")
            draw = ImageDraw.Draw(image)
            draw.rectangle((10, 20, 39, 59), fill="red")
            image.save(page_path)

            recognition = json.loads(FIXTURE.read_text(encoding="utf-8"))
            recognition["wrong_questions"][0]["crop_regions"] = [
                {
                    "page_number": 1,
                    "image_ref": "page",
                    "description": "red question area",
                    "bbox": {"x": 100, "y": 200, "width": 300, "height": 400},
                }
            ]
            recognition_path = root / "recognition-result.json"
            recognition_path.write_text(json.dumps(recognition), encoding="utf-8")
            manifest = {
                "paper_id": "2026620-152551",
                "source_file_name": "IMG_2026620_152551.pdf",
                "source_path": str(root / "IMG_2026620_152551.pdf"),
                "source_type": "pdf",
                "paper_name": "",
                "paper_date": "2026-06-20",
                "subject": "unknown",
                "status": "pending",
                "pages": [{"page_number": 1, "image_path": str(page_path), "image_ref": "page-001.png"}],
                "manifest_path": str(root / "source-manifest.json"),
            }
            manifest_path = root / "source-manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            source_docs = [
                {
                    "file_name": "IMG_2026620_152551.pdf",
                    "paper_id": "2026620-152551",
                    "status": "new",
                    "paper_name": "",
                    "paper_date": "2026-06-20",
                    "subject": "unknown",
                    "processed_at": None,
                    "confirmed_at": None,
                    "retry_count": 0,
                }
            ]
            (data_dir / "source-documents.json").write_text(json.dumps(source_docs), encoding="utf-8")

            result = self.run_ingest(data_dir, recognition_path, manifest_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            mistakes = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            crop_path = data_dir / mistakes[0]["crop_image_ref"]
            with Image.open(crop_path) as crop:
                self.assertEqual(crop.size, (30, 40))
                self.assertEqual(crop.getpixel((0, 0)), (255, 0, 0))

    def test_ingest_can_auto_expand_rough_crop_to_nearby_question_content(self):
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            data_dir.mkdir()
            page_path = root / "page-001.png"
            image = Image.new("RGB", (200, 160), "white")
            draw = ImageDraw.Draw(image)
            draw.rectangle((20, 30, 80, 48), fill="black")
            draw.rectangle((95, 86, 135, 105), fill="red")
            image.save(page_path)

            recognition = json.loads(FIXTURE.read_text(encoding="utf-8"))
            recognition["wrong_questions"][0]["crop_regions"] = [
                {
                    "page_number": 1,
                    "image_ref": "page",
                    "description": "rough teacher mark area",
                    "bbox": {"x": 450, "y": 500, "width": 300, "height": 220},
                    "crop_policy": "auto_expand",
                }
            ]
            recognition_path = root / "recognition-result.json"
            recognition_path.write_text(json.dumps(recognition), encoding="utf-8")
            manifest = {
                "paper_id": "2026620-152551",
                "source_file_name": "IMG_2026620_152551.pdf",
                "source_path": str(root / "IMG_2026620_152551.pdf"),
                "source_type": "pdf",
                "paper_name": "",
                "paper_date": "2026-06-20",
                "subject": "unknown",
                "status": "pending",
                "pages": [{"page_number": 1, "image_path": str(page_path), "image_ref": "page-001.png"}],
                "manifest_path": str(root / "source-manifest.json"),
            }
            manifest_path = root / "source-manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            source_docs = [
                {
                    "file_name": "IMG_2026620_152551.pdf",
                    "paper_id": "2026620-152551",
                    "status": "new",
                    "paper_name": "",
                    "paper_date": "2026-06-20",
                    "subject": "unknown",
                    "processed_at": None,
                    "confirmed_at": None,
                    "retry_count": 0,
                }
            ]
            (data_dir / "source-documents.json").write_text(json.dumps(source_docs), encoding="utf-8")

            result = self.run_ingest(data_dir, recognition_path, manifest_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            mistakes = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            crop_path = data_dir / mistakes[0]["crop_image_ref"]
            with Image.open(crop_path) as crop:
                self.assertGreater(crop.height, 70)
                colors = crop.getcolors(maxcolors=100000)
                self.assertIn((255, 0, 0), [color for _count, color in colors])
                self.assertIn((0, 0, 0), [color for _count, color in colors])

    def test_auto_expand_does_not_follow_teacher_slash_to_full_page(self):
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            data_dir.mkdir()
            page_path = root / "page-001.png"
            image = Image.new("RGB", (400, 600), "white")
            draw = ImageDraw.Draw(image)
            draw.rectangle((135, 170, 260, 210), fill="black")
            draw.line((10, 10, 390, 590), fill="red", width=5)
            image.save(page_path)

            recognition = json.loads(FIXTURE.read_text(encoding="utf-8"))
            recognition["wrong_questions"][0]["crop_regions"] = [
                {
                    "page_number": 1,
                    "image_ref": "page",
                    "description": "rough area with a long teacher slash nearby",
                    "bbox": {"x": 300, "y": 280, "width": 300, "height": 120},
                    "crop_policy": "auto_expand",
                }
            ]
            recognition_path = root / "recognition-result.json"
            recognition_path.write_text(json.dumps(recognition), encoding="utf-8")
            manifest = {
                "paper_id": "2026620-152551",
                "source_file_name": "IMG_2026620_152551.pdf",
                "source_path": str(root / "IMG_2026620_152551.pdf"),
                "source_type": "pdf",
                "paper_name": "",
                "paper_date": "2026-06-20",
                "subject": "unknown",
                "status": "pending",
                "pages": [{"page_number": 1, "image_path": str(page_path), "image_ref": "page-001.png"}],
                "manifest_path": str(root / "source-manifest.json"),
            }
            manifest_path = root / "source-manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            source_docs = [
                {
                    "file_name": "IMG_2026620_152551.pdf",
                    "paper_id": "2026620-152551",
                    "status": "new",
                    "paper_name": "",
                    "paper_date": "2026-06-20",
                    "subject": "unknown",
                    "processed_at": None,
                    "confirmed_at": None,
                    "retry_count": 0,
                }
            ]
            (data_dir / "source-documents.json").write_text(json.dumps(source_docs), encoding="utf-8")

            result = self.run_ingest(data_dir, recognition_path, manifest_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            mistakes = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            crop_path = data_dir / mistakes[0]["crop_image_ref"]
            with Image.open(crop_path) as crop:
                self.assertLess(crop.height, 260)
                self.assertLess(crop.width, 380)
                colors = crop.getcolors(maxcolors=100000)
                self.assertIn((0, 0, 0), [color for _count, color in colors])

    def test_ingest_persists_student_facing_assets_for_visual_questions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            data_dir.mkdir()
            page_path = root / "page-001.png"
            image = Image.new("RGB", (100, 100), "white")
            for x in range(10, 40):
                for y in range(20, 50):
                    image.putpixel((x, y), (0, 0, 255))
            image.save(page_path)

            recognition = json.loads(FIXTURE.read_text(encoding="utf-8"))
            recognition["wrong_questions"][0]["question_kind"] = "visual"
            recognition["wrong_questions"][0]["context_text"] = "Tree Mansion is 2.0 m long and 1.5 m wide."
            recognition["wrong_questions"][0]["original_question"] = (
                "1. 根据 Tree Mansion 尺寸表计算面积。"
                "参考信息：Length: 2.0 m; Width: 1.5 m."
            )
            recognition["wrong_questions"][0]["student_facing_assets"] = [
                {
                    "asset_type": "table",
                    "title": "Tree Mansion dimensions",
                    "content": "Length: 2.0 m; Width: 1.5 m.",
                    "asset_regions": [
                        {
                            "page_number": 1,
                            "image_ref": "page",
                            "bbox": {"x": 100, "y": 200, "width": 300, "height": 300},
                            "description": "干净尺寸表区域",
                        }
                    ],
                }
            ]
            recognition_path = root / "recognition-result.json"
            recognition_path.write_text(json.dumps(recognition), encoding="utf-8")
            manifest = {
                "paper_id": "2026620-152551",
                "source_file_name": "IMG_2026620_152551.pdf",
                "source_path": str(root / "IMG_2026620_152551.pdf"),
                "source_type": "pdf",
                "paper_name": "",
                "paper_date": "2026-06-20",
                "subject": "unknown",
                "status": "pending",
                "pages": [{"page_number": 1, "image_path": str(page_path), "image_ref": "page-001.png"}],
                "manifest_path": str(root / "source-manifest.json"),
            }
            manifest_path = root / "source-manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            source_docs = [
                {
                    "file_name": "IMG_2026620_152551.pdf",
                    "paper_id": "2026620-152551",
                    "status": "new",
                    "paper_name": "",
                    "paper_date": "2026-06-20",
                    "subject": "unknown",
                    "processed_at": None,
                    "confirmed_at": None,
                    "retry_count": 0,
                }
            ]
            (data_dir / "source-documents.json").write_text(json.dumps(source_docs), encoding="utf-8")

            result = self.run_ingest(data_dir, recognition_path, manifest_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            mistakes = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            self.assertEqual(mistakes[0]["question_kind"], "visual")
            self.assertEqual(mistakes[0]["context_text"], "Tree Mansion is 2.0 m long and 1.5 m wide.")
            self.assertEqual(mistakes[0]["original_question"], "根据 Tree Mansion 尺寸表计算面积。")
            self.assertEqual(mistakes[0]["student_facing_assets"][0]["asset_type"], "table")
            self.assertEqual(mistakes[0]["student_facing_assets"][0]["title"], "Tree Mansion dimensions")
            self.assertEqual(mistakes[0]["student_facing_assets"][0]["content"], "Length: 2.0 m; Width: 1.5 m.")
            self.assertNotIn("asset_regions", mistakes[0]["student_facing_assets"][0])
            self.assertEqual(
                mistakes[0]["student_facing_assets"][0]["asset_ref"],
                "student-assets/2026620-152551__math-0001__asset-001.png",
            )
            asset_path = data_dir / mistakes[0]["student_facing_assets"][0]["asset_ref"]
            self.assertTrue(asset_path.exists())
            with Image.open(asset_path) as asset:
                self.assertEqual(asset.size, (30, 30))
                self.assertEqual(asset.getpixel((0, 0)), (0, 0, 255))

    def test_ingest_writes_sidecar_for_cross_page_crop_stub(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            data_dir.mkdir()
            page_one = root / "page-001.png"
            page_two = root / "page-002.png"
            page_one.write_bytes(PNG_1X1)
            page_two.write_bytes(PNG_1X1)

            recognition = json.loads(FIXTURE.read_text(encoding="utf-8"))
            recognition["wrong_questions"][0]["crop_regions"] = [
                {
                    "page_number": 1,
                    "image_ref": "page",
                    "bbox": {"x": 0, "y": 0, "width": 1000, "height": 1000},
                    "description": "question starts on page 1",
                },
                {
                    "page_number": 2,
                    "image_ref": "page",
                    "bbox": {"x": 0, "y": 0, "width": 1000, "height": 1000},
                    "description": "question continues on page 2",
                },
            ]
            recognition_path = root / "recognition-result.json"
            recognition_path.write_text(json.dumps(recognition), encoding="utf-8")
            manifest = {
                "paper_id": "2026620-152551",
                "source_file_name": "IMG_2026620_152551.pdf",
                "source_path": str(root / "IMG_2026620_152551.pdf"),
                "source_type": "pdf",
                "paper_name": "",
                "paper_date": "2026-06-20",
                "subject": "unknown",
                "status": "pending",
                "pages": [
                    {"page_number": 1, "image_path": str(page_one), "image_ref": "page-001.png"},
                    {"page_number": 2, "image_path": str(page_two), "image_ref": "page-002.png"},
                ],
                "manifest_path": str(root / "source-manifest.json"),
            }
            manifest_path = root / "source-manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            source_docs = [
                {
                    "file_name": "IMG_2026620_152551.pdf",
                    "paper_id": "2026620-152551",
                    "status": "new",
                    "paper_name": "",
                    "paper_date": "2026-06-20",
                    "subject": "unknown",
                    "processed_at": None,
                    "confirmed_at": None,
                    "retry_count": 0,
                }
            ]
            (data_dir / "source-documents.json").write_text(json.dumps(source_docs), encoding="utf-8")

            result = self.run_ingest(data_dir, recognition_path, manifest_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            mistakes = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            crop_path = data_dir / mistakes[0]["crop_image_ref"]
            sidecar = crop_path.with_suffix(".crop.json")
            self.assertTrue(crop_path.exists())
            self.assertTrue(sidecar.exists())
            sidecar_data = json.loads(sidecar.read_text(encoding="utf-8"))
            self.assertEqual(sidecar_data["contract"], "stitched-normalized-bbox-crop")
            self.assertEqual(len(sidecar_data["crop_regions"]), 2)

    def test_ingest_marks_source_failed_when_recognition_result_is_invalid(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            data_dir.mkdir()
            page_path = root / "page-001.png"
            page_path.write_bytes(PNG_1X1)

            invalid = json.loads(FIXTURE.read_text(encoding="utf-8"))
            invalid.pop("model")
            invalid_path = root / "invalid-recognition-result.json"
            invalid_path.write_text(json.dumps(invalid), encoding="utf-8")
            manifest = {
                "paper_id": "2026620-152551",
                "source_file_name": "IMG_2026620_152551.pdf",
                "source_path": str(root / "IMG_2026620_152551.pdf"),
                "source_type": "pdf",
                "paper_name": "",
                "paper_date": "2026-06-20",
                "subject": "unknown",
                "status": "pending",
                "pages": [{"page_number": 1, "image_path": str(page_path), "image_ref": "page-001.png"}],
                "manifest_path": str(root / "source-manifest.json"),
            }
            manifest_path = root / "source-manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            source_docs = [
                {
                    "file_name": "IMG_2026620_152551.pdf",
                    "paper_id": "2026620-152551",
                    "status": "new",
                    "paper_name": "",
                    "paper_date": "2026-06-20",
                    "subject": "unknown",
                    "processed_at": None,
                    "confirmed_at": None,
                    "retry_count": 0,
                }
            ]
            (data_dir / "source-documents.json").write_text(json.dumps(source_docs), encoding="utf-8")

            result = self.run_ingest(data_dir, invalid_path, manifest_path)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("model", result.stderr)
            updated_sources = json.loads((data_dir / "source-documents.json").read_text(encoding="utf-8"))
            self.assertEqual(updated_sources[0]["status"], "failed")
            self.assertIn("model", updated_sources[0]["error_message"])
            self.assertEqual(updated_sources[0]["failed_at"], "2026-06-21T12:00:00+08:00")

    def test_review_report_is_derived_and_review_updates_can_confirm_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_valid_ingested_data(root)

            report_result = self.run_review_report(data_dir, "2026620-152551")
            self.assertEqual(report_result.returncode, 0, report_result.stderr)
            report = json.loads(report_result.stdout)
            self.assertEqual(report["wrong_question_count"], 1)
            self.assertEqual(report["items"][0]["wrong_question_id"], "math-0001")
            self.assertFalse((data_dir / "review-reports").exists())

            updates_path = root / "review-updates.json"
            updates_path.write_text(
                json.dumps(
                    {
                        "updates": [
                            {
                                "wrong_question_id": "math-0001",
                                "is_wrong": False,
                                "student_answer": "review corrected answer",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            apply_result = self.run_apply_review(data_dir, "2026620-152551", updates_path)
            self.assertEqual(apply_result.returncode, 0, apply_result.stderr)
            updated_report = json.loads(apply_result.stdout)["review_report"]
            self.assertEqual(updated_report["wrong_question_count"], 0)

            mistakes = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            self.assertFalse(mistakes[0]["is_wrong"])
            self.assertEqual(mistakes[0]["student_answer"], "review corrected answer")
            updated_sources = json.loads((data_dir / "source-documents.json").read_text(encoding="utf-8"))
            self.assertEqual(updated_sources[0]["status"], "confirmed")
            self.assertEqual(updated_sources[0]["confirmed_at"], "2026-06-21T12:30:00+08:00")

    def test_review_report_sorts_questions_naturally_and_flags_review_items(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_valid_ingested_data(root)
            store_path = data_dir / "mistake-bank" / "math.json"
            template = json.loads(store_path.read_text(encoding="utf-8"))[0]
            question_three = dict(template)
            question_three["wrong_question_id"] = "math-0003"
            question_three["question_number"] = "3"
            question_three["confidence"] = 0.92
            question_three["simple_mistake_analysis"] = "计算顺序错误。"
            question_three["correct_answer"] = "9"

            question_ten = dict(template)
            question_ten["wrong_question_id"] = "math-0010"
            question_ten["question_number"] = "10"
            question_ten["confidence"] = 0.72
            question_ten["simple_mistake_analysis"] = "正确答案来源：题面推导；批改字迹需复核。"
            question_ten["correct_answer"] = "-3"
            store_path.write_text(json.dumps([question_ten, question_three]), encoding="utf-8")

            report_result = self.run_review_report(data_dir, "2026620-152551")
            self.assertEqual(report_result.returncode, 0, report_result.stderr)
            report = json.loads(report_result.stdout)
            self.assertEqual([item["question_number"] for item in report["items"]], ["3", "10"])
            self.assertEqual(report["needs_review_count"], 1)
            self.assertEqual(report["next_step"]["action"], "user_review")
            self.assertIn("审核", report["next_step"]["instruction"])
            self.assertFalse(report["items"][0]["needs_review"])
            self.assertTrue(report["items"][1]["needs_review"])
            self.assertIn("low_confidence", report["items"][1]["review_reasons"])
            self.assertIn("ambiguous_recognition", report["items"][1]["review_reasons"])
            self.assertEqual(report["items"][1]["confidence"], 0.72)

    def test_review_report_flags_reading_questions_without_full_context(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = self.prepare_valid_ingested_data(root)
            store_path = data_dir / "mistake-bank" / "math.json"
            template = json.loads(store_path.read_text(encoding="utf-8"))[0]
            template["wrong_question_id"] = "chinese-0001"
            template["subject"] = "chinese"
            template["question_number"] = "13"
            template["original_question"] = "文中多处出现关于炊烟的描写，请结合文章内容，分析其作用。"
            template["context_text"] = "《外婆的早饭》中多处关于炊烟的描写，需结合全文分析意象作用。"
            template["knowledge_tags"] = [
                {"tag": "现代文阅读-意象作用分析", "subject": "chinese", "confidence": 0.9}
            ]
            short_summary = dict(template)
            short_summary["wrong_question_id"] = "chinese-0002"
            short_summary["question_number"] = "14"
            short_summary["original_question"] = "刘独眼的“痴”与名著人物有何相似？请结合本文和名著内容谈谈你的理解。"
            short_summary["context_text"] = "现代文《色痴》中刘独眼一生痴迷染布技艺，心怀家国大义。"
            (data_dir / "mistake-bank" / "chinese.json").write_text(
                json.dumps([template, short_summary]), encoding="utf-8"
            )
            store_path.unlink()

            report_result = self.run_review_report(data_dir, "2026620-152551")
            self.assertEqual(report_result.returncode, 0, report_result.stderr)
            report = json.loads(report_result.stdout)
            self.assertEqual(report["needs_review_count"], 2)
            items = {item["wrong_question_id"]: item for item in report["items"]}
            self.assertEqual(items["chinese-0001"]["context_text"], template["context_text"])
            self.assertTrue(items["chinese-0001"]["needs_review"])
            self.assertIn("placeholder_reading_context", items["chinese-0001"]["review_reasons"])
            self.assertTrue(items["chinese-0002"]["needs_review"])
            self.assertIn("insufficient_reading_context", items["chinese-0002"]["review_reasons"])

    def test_repair_crops_recrops_existing_wrong_question_with_script_owned_update(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            data_dir.mkdir()
            page_path = root / "page-001.png"
            image = Image.new("RGB", (100, 100), "white")
            for x in range(0, 40):
                for y in range(0, 40):
                    image.putpixel((x, y), (255, 0, 0))
            for x in range(50, 80):
                for y in range(50, 80):
                    image.putpixel((x, y), (0, 255, 0))
            image.save(page_path)

            recognition = json.loads(FIXTURE.read_text(encoding="utf-8"))
            recognition["wrong_questions"][0]["crop_regions"] = [
                {
                    "page_number": 1,
                    "image_ref": "page",
                    "bbox": {"x": 0, "y": 0, "width": 400, "height": 400},
                    "description": "old red crop",
                }
            ]
            recognition_path = root / "recognition-result.json"
            recognition_path.write_text(json.dumps(recognition), encoding="utf-8")
            manifest = {
                "paper_id": "2026620-152551",
                "source_file_name": "IMG_2026620_152551.pdf",
                "source_path": str(root / "IMG_2026620_152551.pdf"),
                "source_type": "pdf",
                "paper_name": "",
                "paper_date": "2026-06-20",
                "subject": "unknown",
                "status": "pending",
                "pages": [{"page_number": 1, "image_path": str(page_path), "image_ref": "page-001.png"}],
                "manifest_path": str(root / "source-manifest.json"),
            }
            manifest_path = root / "source-manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            source_docs = [
                {
                    "file_name": "IMG_2026620_152551.pdf",
                    "paper_id": "2026620-152551",
                    "status": "new",
                    "paper_name": "",
                    "paper_date": "2026-06-20",
                    "subject": "unknown",
                    "processed_at": None,
                    "confirmed_at": None,
                    "retry_count": 0,
                }
            ]
            (data_dir / "source-documents.json").write_text(json.dumps(source_docs), encoding="utf-8")

            ingest_result = self.run_ingest(data_dir, recognition_path, manifest_path)
            self.assertEqual(ingest_result.returncode, 0, ingest_result.stderr)
            mistakes = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            crop_path = data_dir / mistakes[0]["crop_image_ref"]
            with Image.open(crop_path) as crop:
                self.assertEqual(crop.size, (40, 40))
                self.assertEqual(crop.getpixel((0, 0)), (255, 0, 0))

            updates_path = root / "crop-updates.json"
            updates_path.write_text(
                json.dumps(
                    {
                        "updates": [
                            {
                                "wrong_question_id": "math-0001",
                                "crop_regions": [
                                    {
                                        "page_number": 1,
                                        "image_ref": "page",
                                        "bbox": {"x": 500, "y": 500, "width": 300, "height": 300},
                                        "description": "new green crop",
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            repair_result = self.run_repair_crops(
                data_dir,
                "2026620-152551",
                updates_path,
                manifest_path,
            )
            self.assertEqual(repair_result.returncode, 0, repair_result.stderr)
            summary = json.loads(repair_result.stdout)
            self.assertEqual(summary["updated"], 1)
            self.assertEqual(summary["updated_wrong_question_ids"], ["math-0001"])
            with Image.open(crop_path) as crop:
                self.assertEqual(crop.size, (30, 30))
                self.assertEqual(crop.getpixel((0, 0)), (0, 255, 0))


if __name__ == "__main__":
    unittest.main()
