from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE_GRAPH = ROOT / "skills" / "peter-zhou" / "scripts" / "knowledge_graph.py"
KNOWLEDGE_LEARNING = ROOT / "skills" / "peter-zhou" / "scripts" / "knowledge_learning.py"
VALIDATOR = ROOT / "skills" / "peter-zhou" / "scripts" / "validate_record.py"
RAW_MISTAKE_FIXTURE = (
    ROOT / "skills" / "peter-zhou" / "references" / "fixtures" / "valid" / "raw_mistake.json"
)


class KnowledgeGraphTests(unittest.TestCase):
    def test_audits_packaged_knowledge_graph_source_contracts_through_cli(self):
        result = subprocess.run(
            [sys.executable, str(KNOWLEDGE_GRAPH), "audit-sources", "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        audit = json.loads(result.stdout)
        self.assertTrue(audit["ok"])
        self.assertEqual(audit["schema_version"], "knowledge_graph_source_manifest.v1")
        self.assertEqual(
            {source["source"] for source in audit["sources"]},
            {"withmarbleapp/os-taxonomy", "haolpku/K12-Dataset"},
        )

        assets_by_path = {asset["path"]: asset for asset in audit["assets"]}
        self.assertEqual(
            assets_by_path["os-taxonomy/schema/topics.schema.json"]["role"],
            "micro_topic_schema",
        )
        self.assertEqual(
            assets_by_path["k12-kgraph/data/subject_specific_KG/math.json"]["role"],
            "chinese_math_graph",
        )
        self.assertEqual(
            assets_by_path["k12-kgraph/data/afterclass_exercises/math_8a_rjb.json"]["role"],
            "candidate_exercise_pool",
        )
        self.assertTrue(all(asset["copy_mode"] == "verbatim" for asset in audit["assets"]))
        self.assertTrue(all(len(asset["sha256"]) == 64 for asset in audit["assets"]))
        self.assertIn("ODbL-1.0", audit["licenses"])
        self.assertIn("CC-BY-NC-SA-4.0", audit["licenses"])

    def test_builds_byte_stable_junior_high_math_candidate_assets(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            outputs = []
            for name in ("first", "second"):
                output_dir = root / name
                result = subprocess.run(
                    [
                        sys.executable,
                        str(KNOWLEDGE_GRAPH),
                        "build-seed",
                        "--output-dir",
                        str(output_dir),
                        "--json",
                    ],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                outputs.append((output_dir, json.loads(result.stdout)))

            for file_name in ("graph.json", "exercises.json", "manifest.json"):
                self.assertEqual(
                    (outputs[0][0] / file_name).read_bytes(),
                    (outputs[1][0] / file_name).read_bytes(),
                )

            graph = json.loads((outputs[0][0] / "graph.json").read_text(encoding="utf-8"))
            exercises = json.loads((outputs[0][0] / "exercises.json").read_text(encoding="utf-8"))
            node_names = {node["canonical_name"] for node in graph["nodes"]}
            self.assertIn("完全平方公式", node_names)
            self.assertIn("平方差公式", node_names)
            self.assertGreaterEqual(len(exercises["exercises"]), 151)
            self.assertTrue(all(item["review_status"] == "unverified" for item in exercises["exercises"]))

    def test_rejects_a_seed_with_a_dangling_knowledge_edge(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            seed_dir = Path(temp_dir) / "seed"
            build = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "build-seed",
                    "--output-dir",
                    str(seed_dir),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)

            graph_path = seed_dir / "graph.json"
            graph = json.loads(graph_path.read_text(encoding="utf-8"))
            graph["edges"][0]["target_node_id"] = "missing.node"
            graph_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "validate-seed",
                    "--seed-dir",
                    str(seed_dir),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("dangling", result.stderr.lower())

    def test_rejects_a_hard_prerequisite_cycle(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            seed_dir = Path(temp_dir) / "seed"
            build = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "build-seed",
                    "--output-dir",
                    str(seed_dir),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)

            graph_path = seed_dir / "graph.json"
            graph = json.loads(graph_path.read_text(encoding="utf-8"))
            first, second = graph["nodes"][0]["node_id"], graph["nodes"][1]["node_id"]
            graph["edges"].extend(
                [
                    {
                        "edge_id": "test-cycle-1",
                        "source_node_id": first,
                        "target_node_id": second,
                        "relation": "prerequisite_of",
                        "strength": "hard",
                    },
                    {
                        "edge_id": "test-cycle-2",
                        "source_node_id": second,
                        "target_node_id": first,
                        "relation": "prerequisite_of",
                        "strength": "hard",
                    },
                ]
            )
            graph_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "validate-seed",
                    "--seed-dir",
                    str(seed_dir),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("cycle", result.stderr.lower())

    def test_rejects_a_semantically_valid_seed_when_file_hash_is_tampered(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            seed_dir = Path(temp_dir) / "seed"
            build = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "build-seed",
                    "--output-dir",
                    str(seed_dir),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)

            graph_path = seed_dir / "graph.json"
            graph = json.loads(graph_path.read_text(encoding="utf-8"))
            graph["nodes"][0]["description"] += " tampered"
            graph_path.write_text(
                json.dumps(graph, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "validate-seed",
                    "--seed-dir",
                    str(seed_dir),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("sha256", result.stderr.lower())

    def test_rejects_exercises_linked_to_missing_knowledge_nodes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            seed_dir = Path(temp_dir) / "seed"
            build = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "build-seed",
                    "--output-dir",
                    str(seed_dir),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)

            exercise_path = seed_dir / "exercises.json"
            exercises = json.loads(exercise_path.read_text(encoding="utf-8"))
            exercises["exercises"][0]["linked_node_ids"] = ["missing.node"]
            exercise_path.write_text(
                json.dumps(exercises, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            manifest_path = seed_dir / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            content = exercise_path.read_bytes()
            import hashlib

            manifest["files"]["exercises.json"] = {
                "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "validate-seed",
                    "--seed-dir",
                    str(seed_dir),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("missing knowledge node", result.stderr.lower())

    def test_builds_reviewed_complete_square_slice_grounded_in_eight_mistakes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            mistake_bank = root / "math.json"
            mistake_ids = [
                "math-0013",
                "math-0018",
                "math-0019",
                "math-0020",
                "math-0030",
                "math-0033",
                "math-0034",
                "math-0045",
            ]
            mistake_bank.write_text(
                json.dumps(
                    [
                        {
                            "wrong_question_id": wrong_id,
                            "subject": "math",
                            "is_wrong": True,
                            "original_question": f"fixture for {wrong_id}",
                        }
                        for wrong_id in mistake_ids
                    ]
                ),
                encoding="utf-8",
            )
            output = root / "complete-square.json"
            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "build-topic-slice",
                    "--topic",
                    "complete-square",
                    "--mistake-bank",
                    str(mistake_bank),
                    "--output",
                    str(output),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            topic = json.loads(output.read_text(encoding="utf-8"))
            reviewed_micro_nodes = [
                node
                for node in topic["nodes"]
                if node["node_id"].startswith("pz.math.complete-square.")
            ]
            self.assertEqual(len(reviewed_micro_nodes), 10)
            self.assertTrue(all(node["review_status"] == "reviewed" for node in reviewed_micro_nodes))
            self.assertTrue(all(node["first_principle"] for node in reviewed_micro_nodes))
            self.assertTrue(all(node["mastery_evidence"] for node in reviewed_micro_nodes))
            self.assertEqual(
                {item["wrong_question_id"] for item in topic["wrong_question_mappings"]},
                set(mistake_ids),
            )
            self.assertTrue(
                all(
                    {ref["role"] for ref in item["knowledge_refs"]}.issubset(
                        {"primary", "secondary", "prerequisite"}
                    )
                    for item in topic["wrong_question_mappings"]
                )
            )
            node_ids = {node["node_id"] for node in topic["nodes"]}
            self.assertIn("k12.math_8a_rjb_cpt57", node_ids)
            self.assertIn("k12.math_9a_rjb_cpt7", node_ids)
            self.assertEqual(
                [unit["unit_id"] for unit in topic["learning_units"]],
                [
                    "complete-square-core-structure",
                    "complete-square-formula-strategy",
                    "complete-square-square-properties",
                ],
            )
            self.assertEqual(
                topic["learning_units"][0]["teaching_group_ids"],
                ["formula-origin", "reverse-and-branches"],
            )
            self.assertTrue(
                all(unit["target_node_ids"] for unit in topic["learning_units"])
            )

    def test_archives_agent_topic_separately_and_prefers_packaged_topic(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            mistake_bank = data_dir / "mistake-bank" / "math.json"
            mistake_bank.parent.mkdir(parents=True)
            mistake_ids = [
                "math-0013", "math-0018", "math-0019", "math-0020",
                "math-0030", "math-0033", "math-0034", "math-0045",
            ]
            mistake_bank.write_text(
                json.dumps([
                    {"wrong_question_id": wrong_id, "subject": "math", "is_wrong": True}
                    for wrong_id in mistake_ids
                ]),
                encoding="utf-8",
            )
            candidate = json.loads(
                (ROOT / "skills" / "peter-zhou" / "references" / "knowledge-graph"
                 / "overlays" / "complete-square.json").read_text(encoding="utf-8")
            )
            candidate.update(
                {
                    "topic_key": "runtime-demo",
                    "asset_origin": "agent_generated",
                    "verification_status": "agent_verified",
                    "generated_by": "agent-native-model",
                    "generated_at": "2026-07-13T12:00:00+08:00",
                    "base_graph_version": "k12-6c629a5-pz-normalizer-v1",
                    "source_refs": [
                        "packaged-graph:k12-6c629a5-pz-normalizer-v1",
                        "student-evidence:math-0013",
                    ],
                    "verified_exercises": [
                        {
                            "exercise_id": f"agent.runtime-demo.{role}",
                            "practice_role": role,
                            "stem": f"{role} practice",
                            "answer": f"{role} answer",
                            "analysis": f"{role} analysis",
                            "question_type": "填空题",
                            "difficulty": index,
                            "linked_node_ids": ["pz.math.complete-square.middle-term"],
                            "checks": {
                                "answer_correct": True,
                                "notation_integrity": True,
                                "context_complete": True,
                                "unique_from_source_mistakes": True,
                                "node_alignment": True,
                            },
                            "verification_note": "agent solved and checked the task",
                        }
                        for index, role in enumerate(
                            ["prerequisite", "core", "transfer"], start=1
                        )
                    ],
                }
            )
            candidate_path = root / "candidate.json"
            candidate_path.write_text(json.dumps(candidate, ensure_ascii=False), encoding="utf-8")

            archived = subprocess.run(
                [sys.executable, str(KNOWLEDGE_GRAPH), "archive-agent-topic",
                 "--data-dir", str(data_dir), "--candidate", str(candidate_path),
                 "--mistake-bank", str(mistake_bank), "--json"],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertEqual(archived.returncode, 0, archived.stderr)
            package_path = Path(json.loads(archived.stdout)["package_path"])
            package = json.loads(package_path.read_text(encoding="utf-8"))
            self.assertEqual(package["asset_origin"], "agent_generated")
            self.assertEqual(package["verification_status"], "agent_verified")
            self.assertEqual(len(package["content_hash"]), 64)
            self.assertTrue(package["validation_report"]["ok"])
            self.assertIn("data/knowledge-assets/topics/runtime-demo", str(package_path))

            resolved_agent = subprocess.run(
                [sys.executable, str(KNOWLEDGE_GRAPH), "resolve-topic-package",
                 "--data-dir", str(data_dir), "--topic", "runtime-demo", "--json"],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertEqual(resolved_agent.returncode, 0, resolved_agent.stderr)
            self.assertEqual(json.loads(resolved_agent.stdout)["asset_origin"], "agent_generated")

            runtime_slice_path = root / "runtime-demo-slice.json"
            built_runtime_slice = subprocess.run(
                [sys.executable, str(KNOWLEDGE_GRAPH), "build-topic-slice",
                 "--data-dir", str(data_dir), "--topic", "runtime-demo",
                 "--mistake-bank", str(mistake_bank), "--output", str(runtime_slice_path),
                 "--json"],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertEqual(built_runtime_slice.returncode, 0, built_runtime_slice.stderr)
            runtime_slice = json.loads(runtime_slice_path.read_text(encoding="utf-8"))
            self.assertIn(
                "knowledge-assets/topics/runtime-demo/package.json",
                runtime_slice["source_refs"],
            )
            self.assertNotIn(str(root), "\n".join(runtime_slice["source_refs"]))

            resolved_packaged = subprocess.run(
                [sys.executable, str(KNOWLEDGE_GRAPH), "resolve-topic-package",
                 "--data-dir", str(data_dir), "--topic", "complete-square", "--json"],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertEqual(resolved_packaged.returncode, 0, resolved_packaged.stderr)
            self.assertEqual(
                json.loads(resolved_packaged.stdout)["asset_origin"], "packaged_reviewed"
            )

            exercise_pool = root / "agent-exercises.json"
            built_pool = subprocess.run(
                [sys.executable, str(KNOWLEDGE_GRAPH), "build-topic-exercise-pool",
                 "--topic-package", str(package_path), "--output", str(exercise_pool), "--json"],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertEqual(built_pool.returncode, 0, built_pool.stderr)
            pool = json.loads(exercise_pool.read_text(encoding="utf-8"))
            self.assertEqual(
                {item["practice_role"] for item in pool["exercises"]},
                {"prerequisite", "core", "transfer"},
            )
            self.assertTrue(all(
                item["verification"]["asset_origin"] == "agent_generated"
                for item in pool["exercises"]
            ))

            prepared_runtime = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "prepare-courseware-inputs",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--topic",
                    "runtime-demo",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(prepared_runtime.returncode, 0, prepared_runtime.stderr)
            runtime_payload = json.loads(prepared_runtime.stdout)
            self.assertEqual(runtime_payload["asset_origin"], "agent_generated")
            self.assertEqual(
                runtime_payload["resolution"], "agent_archive_fallback"
            )

            package["title"] = "tampered after archival"
            package_path.write_text(
                json.dumps(package, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            rejected_tamper = subprocess.run(
                [sys.executable, str(KNOWLEDGE_GRAPH), "resolve-topic-package",
                 "--data-dir", str(data_dir), "--topic", "runtime-demo", "--json"],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(rejected_tamper.returncode, 0)
            self.assertIn("content_hash mismatch", rejected_tamper.stderr)

    def test_builds_packaged_power_equals_one_topic_and_verified_practice(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            mistake_bank = root / "math.json"
            mistake_bank.write_text(
                json.dumps([
                    {"wrong_question_id": wrong_id, "subject": "math", "is_wrong": True}
                    for wrong_id in ["math-0011", "math-0025", "math-0038"]
                ]),
                encoding="utf-8",
            )
            topic_slice = root / "power-equals-one.json"
            built = subprocess.run(
                [sys.executable, str(KNOWLEDGE_GRAPH), "build-topic-slice",
                 "--topic", "power-equals-one", "--mistake-bank", str(mistake_bank),
                 "--output", str(topic_slice), "--json"],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertEqual(built.returncode, 0, built.stderr)
            topic = json.loads(topic_slice.read_text(encoding="utf-8"))
            self.assertEqual(topic["asset_origin"], "packaged_reviewed")
            self.assertEqual(topic["verification_status"], "packaged_reviewed")
            self.assertEqual(
                [unit["unit_id"] for unit in topic["learning_units"]],
                ["power-equals-one-classification"],
            )
            self.assertEqual(len(topic["teaching_groups"]), 3)
            self.assertIn(
                "references/knowledge-graph/overlays/power-equals-one.json",
                topic["source_refs"],
            )
            self.assertNotIn(str(ROOT), "\n".join(topic["source_refs"]))

            exercise_pool = root / "power-exercises.json"
            built_pool = subprocess.run(
                [sys.executable, str(KNOWLEDGE_GRAPH), "build-topic-exercise-pool",
                 "--topic-package",
                 str(ROOT / "skills" / "peter-zhou" / "references" / "knowledge-graph"
                     / "overlays" / "power-equals-one.json"),
                 "--output", str(exercise_pool), "--json"],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertEqual(built_pool.returncode, 0, built_pool.stderr)
            pool = json.loads(exercise_pool.read_text(encoding="utf-8"))
            self.assertEqual(len(pool["exercises"]), 3)
            self.assertTrue(all(item["review_status"] == "verified" for item in pool["exercises"]))

    def test_prepares_packaged_courseware_inputs_and_stops_for_learning_unit_choice(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            mistake_dir = data_dir / "mistake-bank"
            mistake_dir.mkdir(parents=True)
            mistake_ids = [
                "math-0013",
                "math-0018",
                "math-0019",
                "math-0020",
                "math-0030",
                "math-0033",
                "math-0034",
                "math-0045",
            ]
            (mistake_dir / "math.json").write_text(
                json.dumps(
                    [
                        {
                            "wrong_question_id": wrong_id,
                            "subject": "math",
                            "is_wrong": True,
                            "confidence": 0.9,
                            "original_question": f"fixture for {wrong_id}",
                            "student_answer": "fixture answer",
                            "simple_mistake_analysis": "fixture analysis",
                        }
                        for wrong_id in mistake_ids
                    ]
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "prepare-courseware-inputs",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--topic",
                    "complete-square",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(
                payload["schema_version"],
                "knowledge_courseware_preparation.v1",
            )
            self.assertEqual(payload["status"], "waiting_for_agent")
            self.assertEqual(payload["asset_origin"], "packaged_reviewed")
            self.assertEqual(
                [
                    unit["unit_id"]
                    for unit in payload["candidate_packet"]["learning_units"]
                ],
                [
                    "complete-square-core-structure",
                    "complete-square-formula-strategy",
                    "complete-square-square-properties",
                ],
            )
            self.assertEqual(
                {
                    item["practice_role"]
                    for item in payload["candidate_packet"]["exercise_roles"]
                },
                {"prerequisite", "core", "transfer"},
            )
            self.assertEqual(
                payload["next_action"]["required_output_schema"],
                "knowledge_courseware_preparation_choice.v1",
            )
            self.assertTrue(Path(payload["topic_slice_ref"]).is_file())
            self.assertTrue(Path(payload["exercise_pool_ref"]).is_file())
            self.assertIn(
                "prepare-courseware-inputs",
                payload["next_action"]["resume_command"],
            )
            artifact_mtimes = {
                key: Path(payload[key]).stat().st_mtime_ns
                for key in ("topic_slice_ref", "exercise_pool_ref", "preparation_ref")
            }

            repeated = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "prepare-courseware-inputs",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--topic",
                    "complete-square",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(repeated.returncode, 0, repeated.stderr)
            repeated_payload = json.loads(repeated.stdout)
            self.assertTrue(repeated_payload["reused"])
            self.assertEqual(
                {
                    key: Path(repeated_payload[key]).stat().st_mtime_ns
                    for key in (
                        "topic_slice_ref",
                        "exercise_pool_ref",
                        "preparation_ref",
                    )
                },
                artifact_mtimes,
            )

    def test_courseware_preparation_returns_bootstrap_action_when_topic_package_is_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            mistake_dir = data_dir / "mistake-bank"
            mistake_dir.mkdir(parents=True)
            (mistake_dir / "math.json").write_text(
                json.dumps(
                    [
                        {
                            "wrong_question_id": "math-0001",
                            "subject": "math",
                            "is_wrong": True,
                            "original_question": "fixture",
                        }
                    ]
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "prepare-courseware-inputs",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--topic",
                    "missing-system-topic",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "bootstrap_required")
            self.assertEqual(payload["asset_origin"], None)
            self.assertEqual(
                payload["next_action"]["required_output_schema"],
                "knowledge_topic_overlay.v1",
            )
            self.assertTrue(
                Path(payload["next_action"]["instructions_ref"]).is_file()
            )
            self.assertIn(
                "--topic-candidate",
                payload["next_action"]["resume_command"],
            )
            self.assertNotIn("knowledge_selection_ref", payload)

    def test_courseware_preparation_invalidates_when_exercise_review_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            copied_skill = root / "skills" / "peter-zhou"
            shutil.copytree(ROOT / "skills" / "peter-zhou", copied_skill)
            copied_script = copied_skill / "scripts" / "knowledge_graph.py"
            data_dir = root / "data"
            mistake_dir = data_dir / "mistake-bank"
            mistake_dir.mkdir(parents=True)
            mistake_ids = [
                "math-0013",
                "math-0018",
                "math-0019",
                "math-0020",
                "math-0030",
                "math-0033",
                "math-0034",
                "math-0045",
            ]
            (mistake_dir / "math.json").write_text(
                json.dumps(
                    [
                        {
                            "wrong_question_id": wrong_id,
                            "subject": "math",
                            "is_wrong": True,
                            "confidence": 0.9,
                            "original_question": f"fixture for {wrong_id}",
                            "student_answer": "fixture answer",
                            "simple_mistake_analysis": "fixture analysis",
                        }
                        for wrong_id in mistake_ids
                    ]
                ),
                encoding="utf-8",
            )

            command = [
                sys.executable,
                str(copied_script),
                "prepare-courseware-inputs",
                "--data-dir",
                str(data_dir),
                "--subject",
                "math",
                "--topic",
                "complete-square",
                "--json",
            ]
            first = subprocess.run(
                command,
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            first_payload = json.loads(first.stdout)

            verification_path = (
                copied_skill
                / "references"
                / "knowledge-graph"
                / "overlays"
                / "complete-square-exercise-verifications.json"
            )
            verification = json.loads(
                verification_path.read_text(encoding="utf-8")
            )
            verification["verifications"][0]["verified_analysis"] += (
                " Updated review."
            )
            verification_path.write_text(
                json.dumps(verification),
                encoding="utf-8",
            )

            repeated = subprocess.run(
                command,
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(repeated.returncode, 0, repeated.stderr)
            repeated_payload = json.loads(repeated.stdout)
            self.assertFalse(repeated_payload["reused"])
            self.assertNotEqual(
                repeated_payload["input_fingerprint"],
                first_payload["input_fingerprint"],
            )
            exercise_pool = json.loads(
                Path(repeated_payload["exercise_pool_ref"]).read_text(
                    encoding="utf-8"
                )
            )
            exercises_by_id = {
                item["exercise_id"]: item for item in exercise_pool["exercises"]
            }
            self.assertTrue(
                exercises_by_id[
                    verification["verifications"][0]["exercise_id"]
                ]["analysis"].endswith("Updated review.")
            )

    def test_courseware_preparation_validates_agent_choice_and_returns_workflow_inputs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            mistake_dir = data_dir / "mistake-bank"
            mistake_dir.mkdir(parents=True)
            mistake_ids = [
                "math-0013",
                "math-0018",
                "math-0019",
                "math-0020",
                "math-0030",
                "math-0033",
                "math-0034",
                "math-0045",
            ]
            (mistake_dir / "math.json").write_text(
                json.dumps(
                    [
                        {
                            "wrong_question_id": wrong_id,
                            "subject": "math",
                            "is_wrong": True,
                            "confidence": 0.9,
                            "original_question": f"fixture for {wrong_id}",
                            "student_answer": "fixture answer",
                            "simple_mistake_analysis": "fixture analysis",
                        }
                        for wrong_id in mistake_ids
                    ]
                ),
                encoding="utf-8",
            )
            prepared = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "prepare-courseware-inputs",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--topic",
                    "complete-square",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            prepared_payload = json.loads(prepared.stdout)
            choice_path = root / "choice.json"
            choice_path.write_text(
                json.dumps(
                    {
                        "schema_version": "knowledge_courseware_preparation_choice.v1",
                        "topic_id": prepared_payload["topic_id"],
                        "learning_unit_id": "complete-square-core-structure",
                        "wrong_question_ids": ["math-0013", "math-0018"],
                    }
                ),
                encoding="utf-8",
            )

            finalized = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "prepare-courseware-inputs",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--topic",
                    "complete-square",
                    "--choice",
                    str(choice_path),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(finalized.returncode, 0, finalized.stderr)
            payload = json.loads(finalized.stdout)
            self.assertEqual(payload["status"], "ready_for_workflow")
            selection = json.loads(
                Path(payload["knowledge_selection_ref"]).read_text(encoding="utf-8")
            )
            self.assertEqual(
                [unit["unit_id"] for unit in selection["learning_units"]],
                ["complete-square-core-structure"],
            )
            self.assertEqual(
                {
                    item["wrong_question_id"]
                    for item in selection["wrong_question_mappings"]
                },
                {"math-0013", "math-0018"},
            )
            self.assertEqual(selection["asset_origin"], "packaged_reviewed")
            self.assertEqual(
                selection["verification_status"], "packaged_reviewed"
            )
            self.assertIn(
                "references/knowledge-graph/overlays/complete-square.json",
                selection["source_refs"],
            )
            practice = json.loads(
                Path(payload["knowledge_practice_ref"]).read_text(encoding="utf-8")
            )
            self.assertEqual(len(practice["student_tasks"]), 3)
            self.assertEqual(
                payload["next_action"]["workflow_kind"],
                "knowledge_courseware",
            )
            argv = payload["next_action"]["argv"]
            self.assertIn("--knowledge-selection", argv)
            self.assertIn("--knowledge-practice", argv)
            self.assertEqual(argv.count("--wrong-question-id"), 2)
            workflow = subprocess.run(
                argv,
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(workflow.returncode, 0, workflow.stderr)
            workflow_payload = json.loads(workflow.stdout)
            self.assertEqual(workflow_payload["status"], "waiting_for_agent")
            self.assertEqual(
                workflow_payload["next_action"]["required_output_schema"],
                "graph_teaching_draft.v1",
            )
            artifact_mtimes = {
                key: Path(payload[key]).stat().st_mtime_ns
                for key in (
                    "knowledge_selection_ref",
                    "knowledge_practice_ref",
                    "preparation_ref",
                )
            }
            repeated = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "prepare-courseware-inputs",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--topic",
                    "complete-square",
                    "--choice",
                    str(choice_path),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(repeated.returncode, 0, repeated.stderr)
            repeated_payload = json.loads(repeated.stdout)
            self.assertTrue(repeated_payload["reused"])
            self.assertEqual(
                {
                    key: Path(repeated_payload[key]).stat().st_mtime_ns
                    for key in (
                        "knowledge_selection_ref",
                        "knowledge_practice_ref",
                        "preparation_ref",
                    )
                },
                artifact_mtimes,
            )

    def test_courseware_preparation_rejects_an_unknown_learning_unit_without_losing_state(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            mistake_dir = data_dir / "mistake-bank"
            mistake_dir.mkdir(parents=True)
            (mistake_dir / "math.json").write_text(
                json.dumps(
                    [
                        {
                            "wrong_question_id": wrong_id,
                            "subject": "math",
                            "is_wrong": True,
                            "original_question": f"fixture for {wrong_id}",
                        }
                        for wrong_id in [
                            "math-0011",
                            "math-0025",
                            "math-0038",
                        ]
                    ]
                ),
                encoding="utf-8",
            )
            prepared = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "prepare-courseware-inputs",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--topic",
                    "power-equals-one",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            prepared_payload = json.loads(prepared.stdout)
            choice = root / "invalid-choice.json"
            choice.write_text(
                json.dumps(
                    {
                        "schema_version": "knowledge_courseware_preparation_choice.v1",
                        "topic_id": prepared_payload["topic_id"],
                        "learning_unit_id": "invented-unit",
                        "wrong_question_ids": ["math-0011"],
                    }
                ),
                encoding="utf-8",
            )

            rejected = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "prepare-courseware-inputs",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--topic",
                    "power-equals-one",
                    "--choice",
                    str(choice),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("unknown learning_unit_id", rejected.stderr)
            durable = json.loads(
                Path(prepared_payload["preparation_ref"]).read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(durable["status"], "waiting_for_agent")
            self.assertNotIn("knowledge_selection_ref", durable)

    def test_applies_topic_knowledge_refs_without_replacing_legacy_tags(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            mistake_ids = [
                "math-0013",
                "math-0018",
                "math-0019",
                "math-0020",
                "math-0030",
                "math-0033",
                "math-0034",
                "math-0045",
            ]
            mistake_bank = root / "math.json"
            records = [
                {
                    "wrong_question_id": wrong_id,
                    "subject": "math",
                    "is_wrong": True,
                    "knowledge_tags": [{"tag": "原有标签", "subject": "math", "confidence": 0.9}],
                }
                for wrong_id in mistake_ids
            ]
            records.append(
                {
                    "wrong_question_id": "math-9999",
                    "subject": "math",
                    "is_wrong": True,
                    "knowledge_tags": [{"tag": "无关知识", "subject": "math", "confidence": 0.8}],
                }
            )
            mistake_bank.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
            topic_slice = root / "complete-square.json"
            build = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "build-topic-slice",
                    "--topic",
                    "complete-square",
                    "--mistake-bank",
                    str(mistake_bank),
                    "--output",
                    str(topic_slice),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "apply-topic-mappings",
                    "--topic-slice",
                    str(topic_slice),
                    "--mistake-bank",
                    str(mistake_bank),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            updated = json.loads(mistake_bank.read_text(encoding="utf-8"))
            by_id = {record["wrong_question_id"]: record for record in updated}
            self.assertTrue(all(by_id[wrong_id]["knowledge_refs"] for wrong_id in mistake_ids))
            self.assertTrue(
                all(by_id[wrong_id]["knowledge_tags"][0]["tag"] == "原有标签" for wrong_id in mistake_ids)
            )
            self.assertNotIn("knowledge_refs", by_id["math-9999"])

    def test_raw_mistake_validator_rejects_an_invalid_knowledge_ref_role(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            candidate = json.loads(RAW_MISTAKE_FIXTURE.read_text(encoding="utf-8"))
            candidate["knowledge_refs"] = [
                {
                    "node_id": "pz.math.complete-square.middle-term",
                    "role": "other",
                    "rationale": "invalid fixture",
                    "topic_id": "math.complete-square-structure-inverse-and-completing",
                    "graph_version": "k12-6c629a5-pz-normalizer-v1",
                }
            ]
            path = Path(temp_dir) / "candidate.json"
            path.write_text(json.dumps(candidate, ensure_ascii=False), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(VALIDATOR), "--kind", "raw-mistake", str(path)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("knowledge_refs[0].role", result.stderr)

    def test_selects_smaller_explanation_path_than_deep_learning_subgraph(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            mistake_ids = [
                "math-0013",
                "math-0018",
                "math-0019",
                "math-0020",
                "math-0030",
                "math-0033",
                "math-0034",
                "math-0045",
            ]
            mistake_bank = root / "math.json"
            mistake_bank.write_text(
                json.dumps(
                    [
                        {"wrong_question_id": wrong_id, "subject": "math", "is_wrong": True}
                        for wrong_id in mistake_ids
                    ]
                ),
                encoding="utf-8",
            )
            topic_slice = root / "topic.json"
            build = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "build-topic-slice",
                    "--topic",
                    "complete-square",
                    "--mistake-bank",
                    str(mistake_bank),
                    "--output",
                    str(topic_slice),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)

            selections = {}
            for mode in ("explanation", "deep-learning"):
                output = root / f"{mode}.json"
                result = subprocess.run(
                    [
                        sys.executable,
                        str(KNOWLEDGE_GRAPH),
                        "select-subgraph",
                        "--topic-slice",
                        str(topic_slice),
                        "--wrong-question-id",
                        "math-0013",
                        "--mode",
                        mode,
                        "--output",
                        str(output),
                        "--json",
                    ],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                selections[mode] = json.loads(output.read_text(encoding="utf-8"))

            explanation = selections["explanation"]
            deep = selections["deep-learning"]
            self.assertLess(len(explanation["selected_node_ids"]), len(deep["selected_node_ids"]))
            self.assertIn("pz.math.complete-square.formula-combination", explanation["selected_node_ids"])
            self.assertIn("pz.math.complete-square.cross-products", explanation["selected_node_ids"])
            self.assertEqual(
                len([node_id for node_id in deep["selected_node_ids"] if node_id.startswith("pz.math.complete-square.")]),
                10,
            )
            self.assertTrue(explanation["selection_reasons"])
            self.assertTrue(explanation["excluded_nodes"])
            self.assertEqual(
                [unit["unit_id"] for unit in deep["learning_units"]],
                [
                    "complete-square-core-structure",
                    "complete-square-formula-strategy",
                    "complete-square-square-properties",
                ],
            )
            self.assertEqual(
                explanation["learning_units"][0]["unit_id"],
                "complete-square-formula-strategy",
            )

    def test_refuses_to_select_unverified_candidate_exercises_for_students(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            selection = root / "selection.json"
            selection.write_text(
                json.dumps(
                    {
                        "schema_version": "knowledge_subgraph_selection.v1",
                        "topic_id": "math.complete-square-structure-inverse-and-completing",
                        "graph_version": "k12-6c629a5-pz-normalizer-v1",
                        "mode": "explanation",
                        "wrong_question_id": "math-0013",
                        "selected_node_ids": ["k12.math_8a_rjb_cpt57"],
                    }
                ),
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "select-practice",
                    "--selection",
                    str(selection),
                    "--exercise-pool",
                    str(
                        ROOT
                        / "skills"
                        / "peter-zhou"
                        / "references"
                        / "knowledge-graph"
                        / "math-junior-high"
                        / "exercises.json"
                    ),
                    "--output",
                    str(root / "practice.json"),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("verified", result.stderr.lower())

    def test_promotes_reviewed_exercises_and_selects_three_answer_hidden_tasks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_pool = (
                ROOT
                / "skills"
                / "peter-zhou"
                / "references"
                / "knowledge-graph"
                / "math-junior-high"
                / "exercises.json"
            )
            verification_file = (
                ROOT
                / "skills"
                / "peter-zhou"
                / "references"
                / "knowledge-graph"
                / "overlays"
                / "complete-square-exercise-verifications.json"
            )
            verified_pool = root / "verified-exercises.json"
            promote = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "apply-exercise-verifications",
                    "--exercise-pool",
                    str(source_pool),
                    "--verification-file",
                    str(verification_file),
                    "--output",
                    str(verified_pool),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(promote.returncode, 0, promote.stderr)

            selection = root / "selection.json"
            selection.write_text(
                json.dumps(
                    {
                        "schema_version": "knowledge_subgraph_selection.v1",
                        "topic_id": "math.complete-square-structure-inverse-and-completing",
                        "graph_version": "k12-6c629a5-pz-normalizer-v1",
                        "mode": "deep-learning",
                        "wrong_question_id": "math-0013",
                        "selected_node_ids": [
                            "pz.math.complete-square.cross-products",
                            "pz.math.complete-square.forward-expansion",
                            "pz.math.complete-square.middle-term",
                            "pz.math.complete-square.formula-combination",
                            "pz.math.complete-square.reverse-recognition",
                            "pz.math.complete-square.whole-substitution",
                        ],
                    }
                ),
                encoding="utf-8",
            )
            output = root / "practice.json"
            select = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "select-practice",
                    "--selection",
                    str(selection),
                    "--exercise-pool",
                    str(verified_pool),
                    "--output",
                    str(output),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(select.returncode, 0, select.stderr)
            practice = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(
                [task["practice_role"] for task in practice["student_tasks"]],
                ["prerequisite", "core", "transfer"],
            )
            self.assertTrue(all("answer" not in task for task in practice["student_tasks"]))
            self.assertTrue(
                all(task["linked_wrong_question_ids"] == ["math-0013"] for task in practice["student_tasks"])
            )
            self.assertTrue(all(item["expected_answer"] for item in practice["grading_key"]))

    def test_practice_does_not_credit_unrelated_curated_mistake_evidence(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            selection = root / "selection.json"
            selection.write_text(
                json.dumps(
                    {
                        "schema_version": "knowledge_subgraph_selection.v1",
                        "topic_id": "math.fixture",
                        "graph_version": "fixture-v1",
                        "mode": "deep-learning",
                        "wrong_question_id": "math-0001",
                        "selected_node_ids": ["node-a", "node-b"],
                        "wrong_question_mappings": [
                            {
                                "wrong_question_id": "math-0001",
                                "knowledge_refs": [
                                    {
                                        "node_id": "node-a",
                                        "role": "primary",
                                        "rationale": "Only node A caused this mistake.",
                                    }
                                ],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            exercise_pool = root / "exercise-pool.json"
            exercise_pool.write_text(
                json.dumps(
                    {
                        "schema_version": "knowledge_exercise_pool.v1",
                        "graph_version": "fixture-v1",
                        "exercises": [
                            {
                                "exercise_id": f"exercise-{role}",
                                "stem": f"{role} question",
                                "answer": "answer",
                                "analysis": "analysis",
                                "linked_node_ids": ["node-b"],
                                "review_status": "verified",
                                "practice_role": role,
                                "verification": {"status": "verified"},
                            }
                            for role in ("prerequisite", "core", "transfer")
                        ],
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "select-practice",
                    "--selection",
                    str(selection),
                    "--exercise-pool",
                    str(exercise_pool),
                    "--output",
                    str(root / "practice.json"),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("has no linked wrong question", result.stderr)

    def test_build_context_consumes_source_backed_graph_and_verified_practice(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_dir = root / "data"
            bank_dir = data_dir / "mistake-bank"
            bank_dir.mkdir(parents=True)
            base = json.loads(RAW_MISTAKE_FIXTURE.read_text(encoding="utf-8"))
            specs = {
                "math-0013": ("完全平方公式", "交叉项抵消"),
                "math-0018": ("完全平方式", "正负分支"),
                "math-0019": ("平方差公式", "公式组合"),
                "math-0020": ("整体代换", "目标倒推"),
                "math-0030": ("完全平方公式", "比较大小"),
                "math-0033": ("平方根", "正负分支"),
                "math-0034": ("完全平方式", "分类讨论"),
                "math-0045": ("配方法", "代数式最值"),
            }
            records = []
            for wrong_id, tags in specs.items():
                record = json.loads(json.dumps(base))
                record["wrong_question_id"] = wrong_id
                record["original_question"] = f"真实验收错题 {wrong_id}"
                record["student_answer"] = "错误答案"
                record["correct_answer"] = "正确答案"
                record["simple_mistake_analysis"] = f"{tags[0]}中的{tags[1]}掌握不稳。"
                record["solution_outline"] = f"按{tags[0]}的结构检查后完成。"
                record["knowledge_tags"] = [
                    {"tag": tag, "subject": "math", "confidence": 0.9} for tag in tags
                ]
                record["confidence"] = 0.62 if wrong_id == "math-0018" else 0.9
                records.append(record)
            mistake_bank = bank_dir / "math.json"
            mistake_bank.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")

            topic_slice = root / "topic.json"
            build_topic = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "build-topic-slice",
                    "--topic",
                    "complete-square",
                    "--mistake-bank",
                    str(mistake_bank),
                    "--output",
                    str(topic_slice),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build_topic.returncode, 0, build_topic.stderr)
            selection = root / "selection.json"
            select_graph = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "select-subgraph",
                    "--topic-slice",
                    str(topic_slice),
                    "--wrong-question-id",
                    "math-0013",
                    "--mode",
                    "deep-learning",
                    "--output",
                    str(selection),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(select_graph.returncode, 0, select_graph.stderr)

            verified_pool = root / "verified.json"
            verify = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "apply-exercise-verifications",
                    "--exercise-pool",
                    str(
                        ROOT
                        / "skills"
                        / "peter-zhou"
                        / "references"
                        / "knowledge-graph"
                        / "math-junior-high"
                        / "exercises.json"
                    ),
                    "--verification-file",
                    str(
                        ROOT
                        / "skills"
                        / "peter-zhou"
                        / "references"
                        / "knowledge-graph"
                        / "overlays"
                        / "complete-square-exercise-verifications.json"
                    ),
                    "--output",
                    str(verified_pool),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(verify.returncode, 0, verify.stderr)
            practice = root / "practice.json"
            select_practice = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_GRAPH),
                    "select-practice",
                    "--selection",
                    str(selection),
                    "--exercise-pool",
                    str(verified_pool),
                    "--output",
                    str(practice),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(select_practice.returncode, 0, select_practice.stderr)

            teaching_draft = root / "teaching-draft.json"
            teaching_draft.write_text(
                json.dumps(
                    {
                        "schema_version": "graph_teaching_draft.v1",
                        "topic_id": "math.complete-square-structure-inverse-and-completing",
                        "graph_version": "k12-6c629a5-pz-normalizer-v1",
                        "learning_unit_id": "complete-square-core-structure",
                        "generated_by": "agent-native-model",
                        "entry": {
                            "title": "完全平方：先看结构，再动笔",
                            "big_question": "为什么中间项一定是两倍乘积？",
                            "diagnostic_question": "看到 (x-3)^2，你能先说出中间项的符号吗？",
                            "diagnostic_hint": "先别展开，盯住括号里的减号。",
                        },
                        "mechanism_cards": [
                            {
                                "card_id": "cross-products",
                                "title": "2ab 从哪里来",
                                "source_node_ids": [
                                    "pz.math.complete-square.cross-products",
                                    "pz.math.complete-square.derivation",
                                ],
                                "core_sentence": "中间的 2ab，是两次交叉相乘合在一起。",
                                "explanation": "把平方还原成两个相同括号，四次乘法会把 ab 送来两次。",
                                "analogy": "一块正方形被切成 a²、b² 和两块一样大的 ab。",
                                "worked_example": "(x+3)^2=x^2+3x+3x+9",
                                "misconception": "只平方两头，会把两块交叉区域一起漏掉。",
                                "check": "不背公式，说出两个 3x 分别从哪次乘法来。",
                                "animation_spec": {
                                    "animation_id": "area-to-formula",
                                    "goal": "同时看见面积拆分和两次交叉相乘",
                                    "visual_kind": "area_model",
                                    "autoplay": False,
                                    "steps": [
                                        {"step_id": "s1", "formula": "(a+b)(a+b)", "caption": "先还原成两个相同括号。", "visible_parts": ["a2", "b2"], "highlight_parts": []},
                                        {"step_id": "s2", "formula": "a^2+ab+ba+b^2", "caption": "四次乘法里出现两块交叉项。", "visible_parts": ["a2", "ab-top", "ab-side", "b2"], "highlight_parts": ["ab-top", "ab-side"]},
                                        {"step_id": "s3", "formula": "a^2+2ab+b^2", "caption": "两块 ab 合并成 2ab。", "visible_parts": ["a2", "ab-top", "ab-side", "b2"], "highlight_parts": ["ab-top", "ab-side"]},
                                    ],
                                },
                            },
                            {
                                "card_id": "sign-boundary",
                                "title": "减号到底改了谁",
                                "source_node_ids": [
                                    "pz.math.complete-square.derivation",
                                    "pz.math.complete-square.forward-expansion",
                                    "pz.math.complete-square.middle-term",
                                ],
                                "core_sentence": "减号改变交叉项，b 自己平方后仍是正数。",
                                "explanation": "把 -b 当成完整一块：两次交叉相乘都带负号，(-b)^2 却是正数。",
                                "analogy": "方向会改变路上的两次相遇，但走完整个来回后距离仍是正的。",
                                "worked_example": "(a-b)^2=a^2-ab-ab+b^2",
                                "misconception": "把末项写成 -b^2。",
                                "check": "先判断 (-2x+5)^2 的中间项是正还是负。",
                                "animation_spec": {
                                    "animation_id": "minus-sign-trace",
                                    "goal": "追踪减号在四次乘法中的去向",
                                    "visual_kind": "formula_trace",
                                    "autoplay": False,
                                    "steps": [
                                        {"step_id": "s1", "formula": "(a-b)(a-b)", "caption": "把平方还原。", "visible_parts": [], "highlight_parts": ["minus"]},
                                        {"step_id": "s2", "formula": "a^2-ab-ab+(-b)(-b)", "caption": "两次交叉项为负，末项是负乘负。", "visible_parts": [], "highlight_parts": ["cross", "last"]},
                                        {"step_id": "s3", "formula": "a^2-2ab+b^2", "caption": "中间为负，末项仍为正。", "visible_parts": [], "highlight_parts": ["middle", "last"]},
                                    ],
                                },
                            },
                            {
                                "card_id": "reverse-branches",
                                "title": "逆用要检查三处",
                                "source_node_ids": [
                                    "pz.math.complete-square.middle-term",
                                    "pz.math.complete-square.reverse-recognition",
                                    "pz.math.complete-square.sign-branches",
                                ],
                                "core_sentence": "首尾平方只能定大小，中间项才决定正负分支。",
                                "explanation": "先锁定 a、b，再计算 2ab；中间项可能是 +2ab，也可能是 -2ab。",
                                "analogy": "两扇门外形一样，中间项的符号才是门牌。",
                                "worked_example": "x^2+kx+16=(x±4)^2，所以 k=±8",
                                "misconception": "只写 k=8，漏掉差平方分支。",
                                "check": "若 x^2+kx+9 是完全平方式，写出所有 k。",
                                "animation_spec": {
                                    "animation_id": "reverse-two-branches",
                                    "goal": "从同一组首末项展开正负两条路",
                                    "visual_kind": "branch_compare",
                                    "autoplay": False,
                                    "steps": [
                                        {"step_id": "s1", "formula": "x^2+kx+16", "caption": "首末项锁定 x 和 4。", "visible_parts": ["stem"], "highlight_parts": ["first", "last"]},
                                        {"step_id": "s2", "formula": "2·x·4=8x", "caption": "中间项的大小必须是 8x。", "visible_parts": ["stem", "middle-check"], "highlight_parts": ["middle"]},
                                        {"step_id": "s3", "formula": "(x+4)^2 或 (x-4)^2", "caption": "符号分出两条路。", "visible_parts": ["positive-branch", "negative-branch"], "highlight_parts": ["positive-branch", "negative-branch"]},
                                    ],
                                },
                            },
                        ],
                        "summary": {
                            "title": "考场 10 秒检查",
                            "checklist": ["两头是不是平方？", "中间是不是两倍乘积？", "正负分支是否完整？"],
                            "final_sentence": "先认结构，再展开；先查中间，再定符号。",
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            command = [
                sys.executable,
                str(KNOWLEDGE_LEARNING),
                "build-courseware",
                "--data-dir",
                str(data_dir),
                "--subject",
                "math",
                "--system-topic",
                "完全平方结构、逆用与配方",
                "--knowledge-selection",
                str(selection),
                "--knowledge-practice",
                str(practice),
                "--teaching-draft",
                str(teaching_draft),
                "--now",
                "2026-07-11T12:00:00+08:00",
                "--json",
            ]
            for wrong_id in specs:
                command.extend(["--wrong-question-id", wrong_id])
            build_context = subprocess.run(
                command,
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(build_context.returncode, 0, build_context.stderr)
            build_result = json.loads(build_context.stdout)
            context_path = Path(build_result["context_path"])
            context = json.loads(context_path.read_text(encoding="utf-8"))
            self.assertEqual(
                context["first_principles_model"]["model_id"],
                "source_backed_complete_square",
            )
            blueprint = context["lesson_blueprint"]
            self.assertEqual(blueprint["schema_version"], "graph_lesson_blueprint.v1")
            self.assertEqual(
                blueprint["active_learning_unit"]["unit_id"],
                "complete-square-core-structure",
            )
            self.assertEqual(
                [card["role"] for card in blueprint["cards"]],
                ["entry", "mechanism", "mechanism", "mechanism", "practice", "summary"],
            )
            self.assertTrue(
                all(
                    card.get("source_node_ids")
                    for card in blueprint["cards"]
                    if card["role"] == "mechanism"
                )
            )
            self.assertEqual(
                blueprint["content_source_policy"]["target_shares"],
                {
                    "graph_and_verified_exercises": 0.55,
                    "current_model_teaching_translation": 0.25,
                    "student_mistake_evidence": 0.15,
                    "fixed_template_copy": 0.05,
                },
            )
            self.assertLessEqual(
                blueprint["content_source_policy"]["legacy_frozen_agent_prose_max"],
                0.05,
            )
            self.assertNotIn("math-0018", context["linked_wrong_question_ids"])
            self.assertEqual(
                context["excluded_wrong_question_evidence"],
                [
                    {
                        "wrong_question_id": "math-0018",
                        "reasons": ["confidence_below_0.70"],
                    }
                ],
            )
            self.assertTrue(
                all(
                    "math-0018" not in task["linked_wrong_question_ids"]
                    for task in context["levelled_practice"]
                )
            )
            self.assertTrue(
                all(
                    "math-0018" not in task["linked_wrong_question_ids"]
                    for task in context["lesson_blueprint"]["cards"][4]["student_tasks"]
                )
            )
            self.assertEqual(len(context["first_principles_model"]["mechanisms"]), 4)
            self.assertEqual(len(context["knowledge_graph_selection"]["selected_node_ids"]), 18)
            self.assertEqual(
                len([atom for atom in context["knowledge_atoms"] if atom.get("source_node_id")]),
                10,
            )
            self.assertEqual(
                [item["question"] for item in context["levelled_practice"]],
                [item["question"] for item in json.loads(practice.read_text())["student_tasks"]],
            )
            self.assertTrue(all(item["task_id"] for item in context["levelled_practice"]))
            self.assertTrue(
                all(item["linked_wrong_question_ids"] for item in context["levelled_practice"])
            )
            self.assertTrue(
                all(item["source_exercise_ref"] for item in context["levelled_practice"])
            )

            html_path = Path(build_result["html_path"])
            markup = html_path.read_text(encoding="utf-8")
            self.assertIn("knowledge_module_html", markup)
            self.assertIn("inline_knowledge_practice", markup)
            self.assertIn("data-knowledge-practice-download", markup)
            self.assertEqual(markup.count('class="knowledge-practice-answer"'), 3)
            self.assertNotIn('"expected_answer"', markup)
            self.assertNotIn("达标：", markup)
            self.assertNotIn("反馈线索", markup)
            self.assertEqual(markup.count('data-submit-answer="inline-'), 3)
            self.assertEqual(markup.count('data-reveal-answer="inline-'), 3)
            self.assertEqual(markup.count('data-solution-panel="inline-'), 3)
            self.assertIn("提交答案", markup)
            self.assertIn("显示答案", markup)
            self.assertIn("正确答案", markup)
            self.assertIn("field.readOnly = true", markup)
            self.assertIn("reveal.disabled = !isSubmitted", markup)
            self.assertIn("solution.hidden = !isRevealed", markup)
            self.assertIn("display: inline-flex", markup)
            self.assertIn("vertical-align: middle", markup)
            self.assertNotIn("<sup>2<br>", markup)
            self.assertIn('data-lesson-blueprint="graph_lesson_blueprint.v1"', markup)
            self.assertEqual(markup.count('data-wrong-question-evidence="true"'), 2)
            self.assertIn('data-wrong-question-id="math-0013"', markup)
            self.assertIn('data-wrong-question-id="math-0019"', markup)
            self.assertIn("真实验收错题 math-0013", markup)
            self.assertIn("你当时的答案", markup)
            self.assertIn("错误答案", markup)
            self.assertIn("完全平方公式中的交叉项抵消掌握不稳", markup)
            self.assertNotIn('data-wrong-question-id="math-0018"', markup)
            self.assertIn('data-animation-autoplay="false"', markup)
            self.assertIn("data-animation-prev", markup)
            self.assertIn("data-animation-next", markup)
            self.assertIn("data-animation-replay", markup)
            self.assertNotIn("activateCardAnimations", markup)
            metadata = json.loads(
                (html_path.parent / "courseware-metadata.json").read_text(encoding="utf-8")
            )
            self.assertEqual(metadata["status"], "rendered_and_validated")
            self.assertIn("visible_mistake_evidence", metadata["passed_checks"])
            self.assertNotIn("source_asset_audit", metadata)
            self.assertEqual(
                metadata["lesson_blueprint_schema"],
                "graph_lesson_blueprint.v1",
            )
            self.assertEqual(
                metadata["knowledge_source"]["asset_origin"],
                "packaged_reviewed",
            )
            self.assertEqual(
                metadata["knowledge_source"]["verification_status"],
                "packaged_reviewed",
            )
            self.assertTrue(metadata["knowledge_source"]["source_refs"])
            validation = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "validate-courseware",
                    "--data-dir",
                    str(data_dir),
                    "--html",
                    str(html_path),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(validation.returncode, 0, validation.stderr)
            validation_result = json.loads(validation.stdout)
            self.assertIn("graph_lesson_blueprint", validation_result["passed_checks"])
            self.assertIn("manual_teaching_animations", validation_result["passed_checks"])
            self.assertIn("visible_mistake_evidence", validation_result["passed_checks"])
            self.assertIn("reference_architecture_absent", validation_result["passed_checks"])
            self.assertIsNone(validation_result["source_contracts"])

            html_path.write_text(markup.replace("错误答案", "", 1), encoding="utf-8")
            missing_visible_answer = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "validate-courseware",
                    "--data-dir",
                    str(data_dir),
                    "--html",
                    str(html_path),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(missing_visible_answer.returncode, 0)
            self.assertIn("visible_mistake_evidence", missing_visible_answer.stderr)
            html_path.write_text(markup, encoding="utf-8")

            tampered_context = json.loads(context_path.read_text(encoding="utf-8"))
            tampered_context["lesson_blueprint"]["cards"][1]["source_node_ids"] = [
                "pz.math.complete-square.not-selected"
            ]
            context_path.write_text(
                json.dumps(tampered_context, ensure_ascii=False),
                encoding="utf-8",
            )
            rejected = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "render-courseware",
                    "--data-dir",
                    str(data_dir),
                    "--context",
                    str(context_path),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("lesson blueprint", rejected.stderr.lower())


if __name__ == "__main__":
    unittest.main()
