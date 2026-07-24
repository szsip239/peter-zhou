from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
REPAIR = ROOT / "skills" / "peter-zhou" / "scripts" / "visual_asset_repair.py"
RAW_FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "raw_mistake.json"
)


class VisualAssetRepairTests(unittest.TestCase):
    def run_audit(self, data_dir: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(REPAIR),
                "audit",
                "--data-dir",
                str(data_dir),
                "--subject",
                "math",
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_apply(
        self,
        data_dir: Path,
        manifest_path: Path,
        updates_path: Path,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(REPAIR),
                "apply",
                "--data-dir",
                str(data_dir),
                "--source-manifest",
                str(manifest_path),
                "--updates",
                str(updates_path),
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def prepare_data(self, root: Path) -> tuple[Path, Path]:
        data_dir = root / "data"
        bank = data_dir / "mistake-bank"
        bank.mkdir(parents=True)

        page_path = root / "page-001.png"
        image = Image.new("RGB", (100, 100), "white")
        for x in range(20, 60):
            for y in range(30, 70):
                image.putpixel((x, y), (12, 34, 200))
        image.save(page_path)

        record = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))
        record["wrong_question_id"] = "math-0001"
        record["paper_id"] = "2026620-152551"
        record["question_kind"] = "visual"
        record["crop_image_ref"] = "mistake-crops/2026620-152551__math-0001.png"
        record["original_question"] = "如图，在△ABC中，∠A=30°，求∠B。"
        record["student_facing_assets"] = [
            {
                "asset_type": "geometry",
                "title": "第1题图",
                "content": "△ABC，标注∠A=30°。",
            }
        ]
        record["formula_latex"] = []
        (bank / "math.json").write_text(json.dumps([record]), encoding="utf-8")

        manifest = {
            "paper_id": "2026620-152551",
            "source_file_name": "IMG_2026620_152551.pdf",
            "source_path": str(root / "IMG_2026620_152551.pdf"),
            "source_type": "pdf",
            "paper_name": "",
            "paper_date": "2026-06-20",
            "subject": "math",
            "status": "pending",
            "pages": [{"page_number": 1, "image_path": str(page_path), "image_ref": "page-001.png"}],
            "manifest_path": str(root / "source-manifest.json"),
        }
        manifest_path = root / "source-manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        return data_dir, manifest_path

    def test_audit_reports_visual_records_without_safe_asset_refs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir, _ = self.prepare_data(Path(temp_dir))

            result = self.run_audit(data_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["visual_record_count"], 1)
            self.assertEqual(payload["missing_asset_ref_count"], 1)
            self.assertEqual(payload["missing_asset_refs"][0]["wrong_question_id"], "math-0001")
            self.assertEqual(payload["symbolic_formula_latex_missing"], ["math-0001"])

    def test_audit_treats_a_missing_asset_file_as_no_safe_asset(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir, _ = self.prepare_data(Path(temp_dir))
            store_path = data_dir / "mistake-bank" / "math.json"
            records = json.loads(store_path.read_text(encoding="utf-8"))
            records[0]["student_facing_assets"][0]["asset_ref"] = (
                "student-assets/missing-geometry.png"
            )
            store_path.write_text(json.dumps(records), encoding="utf-8")

            result = self.run_audit(data_dir)

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["missing_asset_ref_count"], 1)
            self.assertEqual(
                payload["missing_asset_refs"][0]["wrong_question_id"],
                "math-0001",
            )

    def test_apply_crops_student_asset_and_updates_formula_latex(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_data(root)
            updates = {
                "updates": [
                    {
                        "wrong_question_id": "math-0001",
                        "formula_latex": [
                            {"text": "△ABC", "latex": "\\\\triangle ABC"},
                            {"text": "∠A=30°", "latex": "\\\\angle A=30^\\\\circ"},
                        ],
                        "student_facing_assets": [
                            {
                                "asset_type": "geometry",
                                "title": "第1题图",
                                "content": "△ABC，标注∠A=30°。",
                                "asset_regions": [
                                    {
                                        "page_number": 1,
                                        "image_ref": "page",
                                        "bbox": {"x": 200, "y": 300, "width": 400, "height": 400},
                                        "description": "干净几何图",
                                    }
                                ],
                            }
                        ],
                    }
                ]
            }
            updates_path = root / "updates.json"
            updates_path.write_text(json.dumps(updates), encoding="utf-8")

            result = self.run_apply(data_dir, manifest_path, updates_path)

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["updated_wrong_question_ids"], ["math-0001"])
            records = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            updated = records[0]
            self.assertEqual(updated["formula_latex"][0]["latex"], "\\\\triangle ABC")
            self.assertNotIn("asset_regions", updated["student_facing_assets"][0])
            asset_ref = updated["student_facing_assets"][0]["asset_ref"]
            self.assertEqual(asset_ref, "student-assets/2026620-152551__math-0001__asset-001.png")
            with Image.open(data_dir / asset_ref) as asset:
                self.assertEqual(asset.size, (40, 40))
                self.assertEqual(asset.getpixel((0, 0)), (12, 34, 200))

    def test_apply_can_copy_prepared_clean_asset_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir, manifest_path = self.prepare_data(root)
            clean_asset = root / "clean-geometry.png"
            Image.new("RGB", (50, 30), "green").save(clean_asset)
            updates = {
                "updates": [
                    {
                        "wrong_question_id": "math-0001",
                        "student_facing_assets": [
                            {
                                "asset_type": "geometry",
                                "title": "第1题图",
                                "content": "△ABC，标注∠A=30°。",
                                "asset_source_path": str(clean_asset),
                            }
                        ],
                    }
                ]
            }
            updates_path = root / "updates.json"
            updates_path.write_text(json.dumps(updates), encoding="utf-8")

            result = self.run_apply(data_dir, manifest_path, updates_path)

            self.assertEqual(result.returncode, 0, result.stderr)
            records = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            asset_ref = records[0]["student_facing_assets"][0]["asset_ref"]
            self.assertEqual(asset_ref, "student-assets/2026620-152551__math-0001__asset-001.png")
            with Image.open(data_dir / asset_ref) as asset:
                self.assertEqual(asset.size, (50, 30))


if __name__ == "__main__":
    unittest.main()
