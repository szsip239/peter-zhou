from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "peter-zhou" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from workflow_store import find_by_fingerprint, workflow_path


class WorkflowStoreTests(unittest.TestCase):
    def test_fingerprint_lookup_reads_only_the_deterministic_workflow_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            fingerprint = "a" * 64
            workflow_id = f"workflow-correction-paper-{fingerprint[:12]}"
            run = {
                "schema_version": "workflow_run.v1",
                "workflow_id": workflow_id,
                "workflow_kind": "correction_paper",
                "fingerprint": fingerprint,
                "status": "completed",
                "completed_steps": ["no_op"],
                "current_step": None,
                "next_action": None,
                "artifacts": [],
                "warnings": [],
                "error": None,
                "inputs": {"max_wrong": 10},
                "created_at": "2026-07-23T10:00:00+08:00",
                "updated_at": "2026-07-23T10:00:00+08:00",
            }
            path = workflow_path(data_dir, workflow_id)
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(run), encoding="utf-8")

            with patch.object(
                Path,
                "glob",
                side_effect=AssertionError("fingerprint lookup must not scan workflow files"),
            ):
                found = find_by_fingerprint(
                    data_dir,
                    "correction_paper",
                    fingerprint,
                )

            self.assertEqual(found["workflow_id"], workflow_id)


if __name__ == "__main__":
    unittest.main()
