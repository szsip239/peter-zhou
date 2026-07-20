from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "skills" / "peter-zhou" / "scripts" / "learning_profile.py"


class LearningProfileWorkflowTests(unittest.TestCase):
    def run_profile(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(PROFILE), *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def write_candidate(self, root: Path, payload: dict) -> Path:
        path = root / "profile-candidate.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return path

    def valid_candidate(self) -> dict:
        return {
            "learner_alias": "Peter",
            "grade_level": "八年级",
            "current_term": "下学期",
            "exam_region": "苏州",
            "subjects": ["math", "english"],
            "learning_preferences": {
                "explanation_style": "先讲本质，再做题",
                "difficulty_preference": "balanced",
                "video_recommendations": False,
            },
            "goals": ["期末复习", "减少选择题失误"],
            "weak_subjects": ["math"],
        }

    def test_upsert_creates_local_learning_profile_from_interview_candidate(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            candidate_path = self.write_candidate(root, self.valid_candidate())

            result = self.run_profile(
                [
                    "upsert",
                    "--data-dir",
                    str(data_dir),
                    "--candidate",
                    str(candidate_path),
                    "--now",
                    "2026-06-30T23:00:00+08:00",
                    "--json",
                ]
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["profile_ref"], "learning-profile.json")
            self.assertEqual(summary["profile_id"], "local-learning-profile")
            profile_path = data_dir / "learning-profile.json"
            self.assertTrue(profile_path.exists())
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
            self.assertEqual(profile["profile_id"], "local-learning-profile")
            self.assertEqual(profile["learner_alias"], "Peter")
            self.assertEqual(profile["grade_level"], "八年级")
            self.assertEqual(profile["current_term"], "下学期")
            self.assertEqual(profile["subjects"], ["math", "english"])
            self.assertEqual(profile["learning_preferences"]["difficulty_preference"], "balanced")
            self.assertEqual(profile["goals"], ["期末复习", "减少选择题失误"])
            self.assertNotIn("student_id", profile)

    def test_upsert_updates_existing_profile_without_requiring_multi_user_ids(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            first_path = self.write_candidate(root, self.valid_candidate())
            created = self.run_profile(
                [
                    "upsert",
                    "--data-dir",
                    str(data_dir),
                    "--candidate",
                    str(first_path),
                    "--now",
                    "2026-06-30T23:00:00+08:00",
                    "--json",
                ]
            )
            self.assertEqual(created.returncode, 0, created.stderr)
            update_path = self.write_candidate(
                root,
                {
                    "grade_level": "九年级",
                    "subjects": ["math", "physics"],
                    "learning_preferences": {
                        "explanation_style": "更精简",
                        "difficulty_preference": "harder",
                        "video_recommendations": False,
                    },
                },
            )

            updated = self.run_profile(
                [
                    "upsert",
                    "--data-dir",
                    str(data_dir),
                    "--candidate",
                    str(update_path),
                    "--now",
                    "2026-07-01T08:00:00+08:00",
                    "--json",
                ]
            )

            self.assertEqual(updated.returncode, 0, updated.stderr)
            profile = json.loads((data_dir / "learning-profile.json").read_text(encoding="utf-8"))
            self.assertEqual(profile["profile_id"], "local-learning-profile")
            self.assertEqual(profile["learner_alias"], "Peter")
            self.assertEqual(profile["grade_level"], "九年级")
            self.assertEqual(profile["subjects"], ["math", "physics"])
            self.assertEqual(profile["learning_preferences"]["difficulty_preference"], "harder")
            self.assertEqual(profile["updated_at"], "2026-07-01T08:00:00+08:00")
            self.assertNotIn("student_id", profile)

    def test_upsert_rejects_student_id_and_does_not_write_profile(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            candidate = self.valid_candidate()
            candidate["student_id"] = "student-001"
            candidate_path = self.write_candidate(root, candidate)

            result = self.run_profile(
                [
                    "upsert",
                    "--data-dir",
                    str(data_dir),
                    "--candidate",
                    str(candidate_path),
                    "--now",
                    "2026-06-30T23:00:00+08:00",
                    "--json",
                ]
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("student_id", result.stderr)
            self.assertFalse((data_dir / "learning-profile.json").exists())

    def test_interview_prompt_documents_short_first_use_questions(self):
        result = self.run_profile(["interview-prompt", "--json"])

        self.assertEqual(result.returncode, 0, result.stderr)
        prompt = json.loads(result.stdout)
        self.assertEqual(prompt["profile_id"], "local-learning-profile")
        question_text = "\n".join(question["question"] for question in prompt["questions"])
        self.assertIn("怎么称呼", question_text)
        self.assertIn("年级", question_text)
        self.assertIn("学期", question_text)
        self.assertIn("讲解", question_text)
        self.assertIn("难度", question_text)
        self.assertIn("薄弱", question_text)


if __name__ == "__main__":
    unittest.main()
