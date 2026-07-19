from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "skills" / "peter-zhou" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from asset_publisher import publish_directory


class AssetPublisherTests(unittest.TestCase):
    def test_failed_validation_preserves_previous_asset(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            destination = Path(temp_dir) / "page"
            destination.mkdir()
            (destination / "index.html").write_text("old", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "invalid staged page"):
                publish_directory(
                    destination,
                    {"index.html": "new", "asset.bin": b"asset"},
                    lambda _stage: (_ for _ in ()).throw(ValueError("invalid staged page")),
                )

            self.assertEqual(
                (destination / "index.html").read_text(encoding="utf-8"),
                "old",
            )
            self.assertFalse((destination / "asset.bin").exists())

    def test_valid_stage_replaces_directory_together(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            destination = Path(temp_dir) / "page"
            destination.mkdir()
            (destination / "stale.txt").write_text("stale", encoding="utf-8")

            publish_directory(
                destination,
                {"index.html": "new", "asset.bin": b"asset"},
                lambda stage: self.assertTrue((stage / "asset.bin").is_file()),
            )

            self.assertEqual(
                (destination / "index.html").read_text(encoding="utf-8"),
                "new",
            )
            self.assertEqual((destination / "asset.bin").read_bytes(), b"asset")
            self.assertFalse((destination / "stale.txt").exists())


if __name__ == "__main__":
    unittest.main()
