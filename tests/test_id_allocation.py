from __future__ import annotations

from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
ALLOCATOR = ROOT / "skills" / "peter-zhou" / "scripts" / "allocate_id.py"


class IdAllocationTests(unittest.TestCase):
    def run_allocator(
        self,
        kind: str,
        records: list[dict],
        subject: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as fp:
            json.dump(records, fp)
            path = Path(fp.name)
        try:
            command = [sys.executable, str(ALLOCATOR), "--kind", kind, "--store", str(path)]
            if subject:
                command.extend(["--subject", subject])
            return subprocess.run(
                command,
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
        finally:
            path.unlink(missing_ok=True)

    def test_allocates_next_ids_from_existing_records(self):
        records = [
            {"wrong_question_id": "math-0001"},
            {"wrong_question_id": "math-0002"},
            {"practice_question_id": "practice-math-0003"},
            {"explanation_id": "explanation-math-0004"},
            {"correction_paper_id": "correction-paper-0005"},
            {"attempt_id": "attempt-0006"},
            {"wrong_question_id": "physics-0009"},
        ]

        wrong_question = self.run_allocator("wrong-question", records, "math")
        self.assertEqual(wrong_question.returncode, 0, wrong_question.stderr)
        self.assertEqual(json.loads(wrong_question.stdout)["id"], "math-0003")

        practice_question = self.run_allocator("practice-question", records, "math")
        self.assertEqual(practice_question.returncode, 0, practice_question.stderr)
        self.assertEqual(json.loads(practice_question.stdout)["id"], "practice-math-0004")

        explanation = self.run_allocator("explanation", records, "math")
        self.assertEqual(explanation.returncode, 0, explanation.stderr)
        self.assertEqual(json.loads(explanation.stdout)["id"], "explanation-math-0005")

        correction_paper = self.run_allocator("correction-paper", records)
        self.assertEqual(correction_paper.returncode, 0, correction_paper.stderr)
        self.assertEqual(json.loads(correction_paper.stdout)["id"], "correction-paper-0006")

        attempt = self.run_allocator("attempt", records)
        self.assertEqual(attempt.returncode, 0, attempt.stderr)
        self.assertEqual(json.loads(attempt.stdout)["id"], "attempt-0007")

    def test_allocates_unknown_subject_ids_for_downstream_workflows(self):
        records = [
            {"wrong_question_id": "unknown-0001"},
            {"practice_question_id": "practice-unknown-0002"},
            {"explanation_id": "explanation-unknown-0003"},
        ]

        wrong_question = self.run_allocator("wrong-question", records, "unknown")
        self.assertEqual(wrong_question.returncode, 0, wrong_question.stderr)
        self.assertEqual(json.loads(wrong_question.stdout)["id"], "unknown-0002")

        practice_question = self.run_allocator("practice-question", records, "unknown")
        self.assertEqual(practice_question.returncode, 0, practice_question.stderr)
        self.assertEqual(json.loads(practice_question.stdout)["id"], "practice-unknown-0003")

        explanation = self.run_allocator("explanation", records, "unknown")
        self.assertEqual(explanation.returncode, 0, explanation.stderr)
        self.assertEqual(json.loads(explanation.stdout)["id"], "explanation-unknown-0004")


if __name__ == "__main__":
    unittest.main()
