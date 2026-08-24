from __future__ import annotations

from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
RECOGNIZER = ROOT / "skills" / "peter-zhou" / "scripts" / "recognize_manifest.py"
FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "recognition_result.json"
)


class RecognizeManifestTests(unittest.TestCase):
    def write_manifest(self, root: Path) -> Path:
        manifest = {
            "paper_id": "2026620-152551",
            "source_file_name": "IMG_2026620_152551.pdf",
            "source_path": str(root / "IMG_2026620_152551.pdf"),
            "source_type": "pdf",
            "paper_name": "",
            "paper_date": "2026-06-20",
            "subject": "unknown",
            "status": "pending",
            "document_image_path": str(root / "document.png"),
            "document_image_ref": "rendered-pages/2026620-152551/document.png",
            "pages": [
                {
                    "page_number": 2,
                    "image_path": str(root / "page-002.png"),
                    "image_ref": "rendered-pages/2026620-152551/page-002.png",
                },
                {
                    "page_number": 1,
                    "image_path": str(root / "page-001.png"),
                    "image_ref": "rendered-pages/2026620-152551/page-001.png",
                },
            ],
            "manifest_path": str(root / "source-manifest.json"),
        }
        manifest_path = root / "source-manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        return manifest_path

    def run_build_prompt(self, manifest_path: Path, output_path: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(RECOGNIZER),
                "build-prompt",
                "--source-manifest",
                str(manifest_path),
                "--output",
                str(output_path),
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_select_result(
        self,
        data_dir: Path,
        manifest_path: Path,
        native_result: Path,
        fallback_result: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        command = [
            sys.executable,
            str(RECOGNIZER),
            "select-result",
            "--data-dir",
            str(data_dir),
            "--source-manifest",
            str(manifest_path),
            "--native-result",
            str(native_result),
            "--json",
        ]
        if fallback_result:
            command.extend(["--fallback-result", str(fallback_result)])
        return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)

    def run_doubao_fallback(self, manifest_path: Path, output_path: Path) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.pop("ARK_API_KEY", None)
        env["PETER_ZHOU_ENV"] = str(Path("/tmp/peter-zhou-missing-test-env"))
        return subprocess.run(
            [
                sys.executable,
                str(RECOGNIZER),
                "doubao-fallback",
                "--source-manifest",
                str(manifest_path),
                "--output",
                str(output_path),
                "--json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

    def test_build_prompt_preserves_manifest_relationship_and_recognition_rules(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            manifest_path = self.write_manifest(root)
            prompt_path = root / "recognition-prompt.md"

            result = self.run_build_prompt(manifest_path, prompt_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            prompt = prompt_path.read_text(encoding="utf-8")
            self.assertIn("IMG_2026620_152551.pdf", prompt)
            self.assertIn("Whole-paper image", prompt)
            self.assertIn("document.png", prompt)
            self.assertIn("Use the whole-paper image first", prompt)
            self.assertIn("page_number: 2", prompt)
            self.assertIn("page_number: 1", prompt)
            self.assertIn("teacher-marked", prompt)
            self.assertIn("unmarked", prompt)
            self.assertIn("non-contiguous page order", prompt)
            self.assertIn("RecognitionResult", prompt)
            self.assertIn("STRICT JSON OUTPUT CONTRACT", prompt)
            self.assertIn("Return valid JSON only", prompt)
            self.assertIn("math, physics, chemistry, english, chinese, history, politics, biology, geography, unknown", prompt)
            self.assertIn('Copy source_file_name exactly as "IMG_2026620_152551.pdf"', prompt)
            self.assertIn('Copy paper_id exactly as "2026620-152551"', prompt)
            self.assertIn('Do not use Chinese subject names such as "初中英语"', prompt)
            self.assertIn("crop_regions", prompt)
            self.assertIn('"image_ref": "page"', prompt)
            self.assertIn('"bbox": {"x": 80, "y": 120, "width": 420, "height": 180}', prompt)
            self.assertIn("bbox uses normalized 0-1000 integer coordinates", prompt)
            self.assertIn('Prefer image_ref "page" for crop_regions', prompt)
            self.assertIn("Do not include another question number", prompt)
            self.assertIn("options above the target question stem usually belong to the previous question", prompt)
            self.assertIn("Stop the bbox before the next visible question number", prompt)
            self.assertIn("diagram, geometry figure, physics setup, chemistry graph, table, chart", prompt)
            self.assertIn("Do not omit a referenced figure", prompt)
            self.assertIn("Use at most a 1-2 percent margin", prompt)
            self.assertIn("knowledge_tags must be a non-empty array of objects", prompt)
            self.assertIn("Do not return knowledge_tags as an array of strings", prompt)
            self.assertIn("confidence values must be numbers between 0 and 1, not strings", prompt)
            self.assertIn("Keep original_question in the paper's original language", prompt)
            self.assertIn("original_question must be a clean student-facing reconstruction", prompt)
            self.assertIn("must not include the source paper's visible question number", prompt)
            self.assertIn("Do not append explanatory helper text", prompt)
            self.assertIn("context_text must contain the full passage", prompt)
            self.assertIn("For any reading-comprehension question", prompt)
            self.assertIn("including Chinese and English", prompt)
            self.assertIn("a one-sentence summary is not enough", prompt)
            self.assertIn("The correction paper will not print crop screenshots", prompt)
            self.assertIn("question_kind must be", prompt)
            self.assertIn("formula_latex must be an array", prompt)
            self.assertIn("text_marks must be an array", prompt)
            self.assertIn("加点、着重号、下划线、横线或波浪线", prompt)
            self.assertIn("student_facing_assets[].asset_regions", prompt)
            self.assertIn("prefer safe true-image crops", prompt)
            self.assertIn("controlled diagram_spec/SVG redraw", prompt)
            self.assertIn("do not invent or image-generate a replacement", prompt)
            self.assertIn("Never use crop_regions as printable student assets", prompt)
            self.assertIn("Use Chinese for simple_mistake_analysis", prompt)
            self.assertIn("正确答案来源", prompt)
            self.assertIn("批改字迹需复核", prompt)
            self.assertIn("For English questions, explain the grammar/vocabulary/reading issue in Chinese", prompt)

    def test_response_format_uses_strict_recognition_json_schema(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("recognize_manifest", RECOGNIZER)
        self.assertIsNotNone(spec)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        sys.path.insert(0, str(RECOGNIZER.parent))
        spec.loader.exec_module(module)

        response_format = module.build_response_format()
        schema = response_format["json_schema"]["schema"]
        wrong_schema = schema["properties"]["wrong_questions"]["items"]
        tags_schema = wrong_schema["properties"]["knowledge_tags"]["items"]
        crops_schema = wrong_schema["properties"]["crop_regions"]["items"]
        assets_schema = wrong_schema["properties"]["student_facing_assets"]["items"]

        self.assertEqual(response_format["type"], "json_schema")
        self.assertTrue(response_format["json_schema"]["strict"])
        self.assertFalse(schema["additionalProperties"])
        self.assertIn("wrong_questions", schema["required"])
        self.assertEqual(schema["properties"]["subject"]["enum"], module.ALLOWED_SUBJECTS)
        self.assertFalse(wrong_schema["additionalProperties"])
        self.assertIn("knowledge_tags", wrong_schema["required"])
        self.assertIn("question_kind", wrong_schema["required"])
        self.assertIn("context_text", wrong_schema["required"])
        self.assertIn("text_marks", wrong_schema["required"])
        self.assertIn("formula_latex", wrong_schema["required"])
        self.assertIn("student_facing_assets", wrong_schema["required"])
        self.assertEqual(
            assets_schema["properties"]["asset_type"]["enum"],
            ["diagram", "table", "chart", "graph", "geometry", "map", "circuit", "figure", "other"],
        )
        self.assertEqual(tags_schema["properties"]["subject"]["enum"], module.ALLOWED_SUBJECTS)
        self.assertEqual(crops_schema["required"], ["page_number", "image_ref", "bbox", "description"])
        self.assertEqual(crops_schema["properties"]["image_ref"]["enum"], ["document", "page"])
        self.assertEqual(wrong_schema["properties"]["question_kind"]["enum"], ["text", "visual"])
        self.assertIn("asset_regions", assets_schema["properties"])
        self.assertIn("latex", assets_schema["properties"])
        marks_schema = wrong_schema["properties"]["text_marks"]["items"]
        self.assertEqual(
            marks_schema["properties"]["field"]["enum"],
            ["context_text", "original_question"],
        )
        self.assertEqual(
            marks_schema["properties"]["style"]["enum"],
            ["dot", "underline", "wavy_underline"],
        )

    def test_fallback_sends_whole_paper_then_page_images_for_crop_accuracy(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("recognize_manifest", RECOGNIZER)
        self.assertIsNotNone(spec)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        sys.path.insert(0, str(RECOGNIZER.parent))
        spec.loader.exec_module(module)

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            manifest_path = self.write_manifest(root)
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            paths = module.fallback_image_paths(manifest)
            self.assertEqual(
                paths,
                [
                    (root / "document.png").resolve(),
                    (root / "page-002.png").resolve(),
                    (root / "page-001.png").resolve(),
                ],
            )
            entries = module.fallback_image_entries(manifest)
            self.assertIn("image_ref=document", entries[0][0])
            self.assertIn("image_ref=page", entries[1][0])
            self.assertIn("page_number=2", entries[1][0])

    def test_select_result_prefers_valid_native_result(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            manifest_path = self.write_manifest(root)

            result = self.run_select_result(data_dir, manifest_path, FIXTURE)
            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["selected"], "native")
            self.assertFalse(summary["fallback_used"])
            canonical_path = Path(summary["canonical_result_path"])
            self.assertTrue(canonical_path.exists())
            canonical = json.loads(canonical_path.read_text(encoding="utf-8"))
            self.assertEqual(canonical["paper_id"], "2026620-152551")

    def test_select_result_uses_fallback_only_when_native_is_invalid(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            manifest_path = self.write_manifest(root)
            invalid_native = json.loads(FIXTURE.read_text(encoding="utf-8"))
            invalid_native.pop("model")
            invalid_native_path = root / "invalid-native.json"
            invalid_native_path.write_text(json.dumps(invalid_native), encoding="utf-8")
            fallback = json.loads(FIXTURE.read_text(encoding="utf-8"))
            fallback["model"] = {
                "provider": "volcengine-ark",
                "model": "doubao-seed-2.0-pro",
                "fallback_used": False,
            }
            fallback_path = root / "fallback.json"
            fallback_path.write_text(json.dumps(fallback), encoding="utf-8")

            result = self.run_select_result(data_dir, manifest_path, invalid_native_path, fallback_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["selected"], "fallback")
            self.assertTrue(summary["fallback_used"])
            self.assertIn("model", summary["native_error"])

            canonical_path = Path(summary["canonical_result_path"])
            canonical = json.loads(canonical_path.read_text(encoding="utf-8"))
            self.assertEqual(canonical["model"]["provider"], "volcengine-ark")
            self.assertTrue(canonical["model"]["fallback_used"])
            self.assertEqual(len(list((data_dir / "recognition-runs" / "2026620-152551").glob("*.json"))), 1)

    def test_select_result_accepts_normalized_chinese_subject_from_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            manifest_path = self.write_manifest(root)
            invalid_native = json.loads(FIXTURE.read_text(encoding="utf-8"))
            invalid_native.pop("model")
            invalid_native_path = root / "invalid-native.json"
            invalid_native_path.write_text(json.dumps(invalid_native), encoding="utf-8")
            fallback = json.loads(FIXTURE.read_text(encoding="utf-8"))
            fallback["subject"] = "初中英语"
            fallback["wrong_questions"][0].pop("correct_answer")
            fallback["wrong_questions"][0].pop("simple_mistake_analysis")
            fallback["wrong_questions"][0]["confidence"] = "0.91"
            fallback["wrong_questions"][0]["knowledge_tags"] = ["reading title"]
            fallback["wrong_questions"][0]["crop_regions"] = []
            fallback_path = root / "fallback.json"
            fallback_path.write_text(json.dumps(fallback, ensure_ascii=False), encoding="utf-8")

            result = self.run_select_result(data_dir, manifest_path, invalid_native_path, fallback_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            canonical = json.loads(Path(json.loads(result.stdout)["canonical_result_path"]).read_text(encoding="utf-8"))
            self.assertEqual(canonical["subject"], "english")
            self.assertEqual(canonical["wrong_questions"][0]["knowledge_tags"][0]["subject"], "english")
            self.assertEqual(canonical["wrong_questions"][0]["knowledge_tags"][0]["tag"], "reading title")
            self.assertEqual(canonical["wrong_questions"][0]["crop_regions"][0]["page_number"], 1)
            self.assertEqual(canonical["wrong_questions"][0]["crop_regions"][0]["image_ref"], "page")
            self.assertEqual(
                canonical["wrong_questions"][0]["crop_regions"][0]["bbox"],
                {"x": 0, "y": 0, "width": 1000, "height": 1000},
            )
            self.assertEqual(canonical["wrong_questions"][0]["crop_regions"][0]["description"], "wrong-question region")
            self.assertEqual(canonical["wrong_questions"][0]["correct_answer"], "")
            self.assertEqual(canonical["wrong_questions"][0]["confidence"], 0.91)

    def test_doubao_fallback_requires_runtime_credentials(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            manifest_path = self.write_manifest(root)
            output_path = root / "fallback-result.json"

            result = self.run_doubao_fallback(manifest_path, output_path)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("ARK_API_KEY", result.stderr)
            self.assertFalse(output_path.exists())


if __name__ == "__main__":
    unittest.main()
