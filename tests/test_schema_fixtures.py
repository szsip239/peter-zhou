from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "skills" / "peter-zhou" / "scripts" / "validate_record.py"
FIXTURES = ROOT / "skills" / "peter-zhou" / "references" / "fixtures"


class SchemaFixtureTests(unittest.TestCase):
    def run_validator(self, kind: str, path: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(VALIDATOR), "--kind", kind, str(path)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_valid_and_invalid_fixture_records_are_executable_specs(self):
        fixture_cases = {
            "source-document": "source_document",
            "recognition-result": "recognition_result",
            "raw-mistake": "raw_mistake",
            "practice-question": "practice_question",
        }

        for kind, name in fixture_cases.items():
            with self.subTest(kind=kind, validity="valid"):
                accepted = self.run_validator(kind, FIXTURES / "valid" / f"{name}.json")
                self.assertEqual(accepted.returncode, 0, accepted.stderr)

            with self.subTest(kind=kind, validity="invalid"):
                rejected = self.run_validator(kind, FIXTURES / "invalid" / f"{name}.json")
                self.assertNotEqual(rejected.returncode, 0)


if __name__ == "__main__":
    unittest.main()
