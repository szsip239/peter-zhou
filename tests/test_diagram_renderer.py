import importlib.util
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "skills/peter-zhou/scripts/diagram_renderer.py"
spec = importlib.util.spec_from_file_location("diagram_renderer", SCRIPT_PATH)
diagram_renderer = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(diagram_renderer)


class DiagramRendererTest(unittest.TestCase):
    def test_poc_specs_render_valid_svg(self):
        for diagram_id, diagram_spec in diagram_renderer.POC_SPECS.items():
            with self.subTest(diagram_id=diagram_id):
                svg = diagram_renderer.render_svg(diagram_spec)
                root = ET.fromstring(svg)
                self.assertTrue(root.tag.endswith("svg"))
                self.assertNotIn("data:image", svg)
                self.assertNotIn("<image", svg)

    def test_poc_specs_keep_critical_labels(self):
        expectations = {
            "math-0001": ["A", "B", "C", "D", "E", "F"],
            "math-0003": ["1", "2", "3"],
            "math-0006": ["AD=12 cm", "AB=8 cm", "P: B→C, 2 cm/s", "Q: C→D, v cm/s"],
        }
        for diagram_id, labels in expectations.items():
            with self.subTest(diagram_id=diagram_id):
                svg = diagram_renderer.render_svg(diagram_renderer.POC_SPECS[diagram_id])
                for label in labels:
                    self.assertIn(label, svg)

    def test_render_poc_writes_svg_and_specs(self):
        with TemporaryDirectory() as tmp:
            outputs = diagram_renderer.render_poc(Path(tmp))
            self.assertEqual(set(outputs), {"math-0001", "math-0003", "math-0006"})
            for path in outputs.values():
                self.assertTrue(Path(path).exists())
                ET.fromstring(Path(path).read_text(encoding="utf-8"))
            self.assertTrue((Path(tmp) / "diagram-specs.json").exists())


if __name__ == "__main__":
    unittest.main()
