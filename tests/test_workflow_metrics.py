from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "peter-zhou" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from workflow_metrics import empty_workflow_metrics, record_boundary_issued


class WorkflowMetricsTests(unittest.TestCase):
    def test_image_generation_boundary_is_recorded_as_an_agent_task(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            prompt = Path(temp_dir) / "xiaohei-prompt.md"
            prompt.write_text("generate image", encoding="utf-8")
            run = {
                "current_step": "generate_xiaohei",
                "next_action": {
                    "kind": "agent_image_task",
                    "instructions_ref": str(prompt),
                    "input_refs": [],
                },
                "performance_metrics": empty_workflow_metrics(),
            }

            record_boundary_issued(run, "2026-07-30T12:00:00+08:00")

            tasks = run["performance_metrics"]["agent_tasks"]
            self.assertEqual(len(tasks), 1)
            self.assertEqual(tasks[0]["task_type"], "image_generation")
            self.assertEqual(tasks[0]["prompt_bytes"], prompt.stat().st_size)


if __name__ == "__main__":
    unittest.main()
