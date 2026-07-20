from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "peter-zhou" / "scripts"))

from math_rendering import render_html_math


class MathRenderingTests(unittest.TestCase):
    def test_renders_common_symbols_fraction_and_scripts(self):
        rendered = render_html_math(r"x^{2} + \frac{1}{3} <= y_1")
        self.assertIn("x<sup>2</sup>", rendered)
        self.assertIn("(1)/(3)", rendered)
        self.assertIn("≤", rendered)
        self.assertIn("y<sub>1</sub>", rendered)


if __name__ == "__main__":
    unittest.main()
