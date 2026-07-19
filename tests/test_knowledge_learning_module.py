from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE_LEARNING = ROOT / "skills" / "peter-zhou" / "scripts" / "knowledge_learning.py"
VALIDATOR = ROOT / "skills" / "peter-zhou" / "scripts" / "validate_record.py"
TEACHANY_SOURCE = ROOT / "skills" / "peter-zhou" / "references" / "teachany-source"
RAW_FIXTURE = (
    ROOT
    / "skills"
    / "peter-zhou"
    / "references"
    / "fixtures"
    / "valid"
    / "raw_mistake.json"
)
PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c020000000b4944415478da63fcff1f0003030200efbfa7db0000000049454e44ae426082"
)


class KnowledgeLearningModuleTests(unittest.TestCase):
    def test_renders_k12_latex_without_corrupting_commands_or_delimiters(self):
        script_dir = KNOWLEDGE_LEARNING.parent
        source = r"$\left(\frac{3}{4}x-\frac{2}{3}y\right)^2$"
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    f"sys.path.insert(0, {str(script_dir)!r}); "
                    "from knowledge_learning import render_math_text; "
                    f"print(render_math_text({source!r}))"
                ),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        markup = result.stdout.strip()
        self.assertNotIn("$", markup)
        self.assertNotIn("≤ft", markup)
        self.assertNotIn("\\left", markup)
        self.assertNotIn("\\right", markup)
        self.assertNotIn("\\frac", markup)
        self.assertIn('class="math-frac"', markup)
        self.assertIn("<sup>2</sup>", markup)

    def test_vendors_teachany_source_assets_for_courseware_contract(self):
        expected = [
            TEACHANY_SOURCE / "LICENSE",
            TEACHANY_SOURCE / "NOTICE.md",
            TEACHANY_SOURCE / "references" / "phase1-checklist.md",
            TEACHANY_SOURCE / "docs" / "content-richness-standards.md",
            TEACHANY_SOURCE / "guides" / "interaction-patterns.md",
            TEACHANY_SOURCE / "guides" / "assessment.md",
            TEACHANY_SOURCE / "guides" / "examples.md",
            TEACHANY_SOURCE / "templates" / "course-skeleton-v2.html",
            TEACHANY_SOURCE / "templates" / "content-section-templates-v2.html",
            TEACHANY_SOURCE / "scripts" / "validate-courseware.cjs",
            TEACHANY_SOURCE / "tech" / "math-animations.md",
            TEACHANY_SOURCE / "tech" / "animation-toolchain.md",
        ]
        for path in expected:
            self.assertTrue(path.exists(), f"missing TeachAny source asset: {path}")

        self.assertIn("MIT License", (TEACHANY_SOURCE / "LICENSE").read_text(encoding="utf-8"))
        self.assertIn("Phase 1 输出合同", (TEACHANY_SOURCE / "references" / "phase1-checklist.md").read_text(encoding="utf-8"))
        self.assertIn("TeachAny v2 分页课件骨架", (TEACHANY_SOURCE / "templates" / "course-skeleton-v2.html").read_text(encoding="utf-8"))
        self.assertIn("TeachAny 课件完整性校验器", (TEACHANY_SOURCE / "scripts" / "validate-courseware.cjs").read_text(encoding="utf-8"))

    def test_audits_vendored_teachany_source_manifest_through_cli(self):
        result = subprocess.run(
            [sys.executable, str(KNOWLEDGE_LEARNING), "audit-teachany-source", "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        audit = json.loads(result.stdout)
        self.assertTrue(audit["ok"])
        self.assertEqual(audit["license"], "MIT")
        self.assertEqual(audit["source"], "weponusa/teachany nested teachany skill")
        self.assertGreaterEqual(audit["asset_count"], 12)

        assets_by_path = {asset["path"]: asset for asset in audit["assets"]}
        self.assertEqual(
            assets_by_path["templates/course-skeleton-v2.html"]["role"],
            "courseware_template_reference",
        )
        self.assertEqual(
            assets_by_path["scripts/validate-courseware.cjs"]["role"],
            "validator_reference",
        )
        self.assertTrue(all(asset["copy_mode"] == "verbatim" for asset in audit["assets"]))
        self.assertTrue(all(len(asset["sha256"]) == 64 for asset in audit["assets"]))
        self.assertEqual(audit["source_contracts"]["skeleton"]["template_version"], "2.0")
        self.assertTrue(audit["source_contracts"]["phase1"]["requires_abt"])
        self.assertIn("main_interaction", audit["source_contracts"]["phase1"]["required_contract_fields"])

        section_keys = [section["section_key"] for section in audit["source_contracts"]["content_sections"]]
        self.assertEqual(
            section_keys,
            [
                "pretest",
                "core_module",
                "scaffold",
                "conceptest",
                "main_interaction",
                "inquiry_record",
                "adaptive_branches",
                "synthesis",
                "posttest",
                "summary",
            ],
        )
        contracts_by_key = {section["section_key"]: section for section in audit["source_contracts"]["content_sections"]}
        self.assertEqual(contracts_by_key["conceptest"]["required_marker"], 'data-conceptest="true"')
        self.assertEqual(contracts_by_key["main_interaction"]["page_type"], "interactive")
        self.assertEqual(contracts_by_key["adaptive_branches"]["required_marker"], 'data-adaptive-branches="true"')

    def prepare_data(self, root: Path) -> Path:
        data_dir = root / "data"
        bank = data_dir / "mistake-bank"
        bank.mkdir(parents=True)
        base = json.loads(RAW_FIXTURE.read_text(encoding="utf-8"))

        first = dict(base)
        first.update(
            {
                "wrong_question_id": "math-0001",
                "paper_name": "指数方程练习",
                "question_number": "14",
                "original_question": "已知 (2x-3)^{x+3}-1=0，求 x 的值。",
                "student_answer": "-3",
                "correct_answer": "x=-3, x=1, x=2",
                "simple_mistake_analysis": "学生只考虑指数为 0 时幂等于 1，漏掉底数为 1 和 -1 的分类。",
                "solution_outline": "把 A^B=1 分为 A=1、B=0、A=-1 且 B 为偶数三类讨论。",
                "knowledge_tags": [
                    {"tag": "指数方程", "subject": "math", "confidence": 0.94},
                    {"tag": "分类讨论", "subject": "math", "confidence": 0.91},
                ],
            }
        )

        second = dict(base)
        second.update(
            {
                "wrong_question_id": "math-0002",
                "question_number": "16",
                "original_question": "若 (a-2)^{m}=1，讨论 a 与 m 的取值条件。",
                "student_answer": "m=0",
                "correct_answer": "a-2=1，或 m=0 且 a-2≠0，或 a-2=-1 且 m 为偶数。",
                "simple_mistake_analysis": "把幂等于 1 简化成指数为 0，忽略底数取特殊值。",
                "solution_outline": "先问底数能否直接为 1 或 -1，再处理指数为 0 的条件。",
                "knowledge_tags": [
                    {"tag": "指数方程", "subject": "math", "confidence": 0.9},
                    {"tag": "分类讨论", "subject": "math", "confidence": 0.88},
                ],
            }
        )

        unrelated = dict(base)
        unrelated.update(
            {
                "wrong_question_id": "math-0003",
                "original_question": "计算 2x+3x。",
                "knowledge_tags": [{"tag": "合并同类项", "subject": "math", "confidence": 0.9}],
            }
        )

        formula = dict(base)
        formula.update(
            {
                "wrong_question_id": "math-0004",
                "question_number": "19(6)",
                "original_question": "计算：(1/2x+2y)^2+(1/2x-2y)^2。",
                "student_answer": "1/4x²+4y²+4y",
                "correct_answer": "1/2x²+8y²",
                "simple_mistake_analysis": "平方公式展开和同类项合并出错，两个平方项相加时交叉项应抵消。",
                "solution_outline": "把两个平方看成 (a+b)^2+(a-b)^2，交叉项抵消，得到 2a^2+2b^2。",
                "knowledge_tags": [
                    {"tag": "完全平方公式", "subject": "math", "confidence": 0.94},
                    {"tag": "整式乘法", "subject": "math", "confidence": 0.9},
                ],
            }
        )

        substitution = dict(base)
        substitution.update(
            {
                "wrong_question_id": "math-0005",
                "question_number": "12",
                "original_question": "已知 m^2-n^2=21，m-n=3，则 m+n=____。",
                "student_answer": "33",
                "correct_answer": "7",
                "simple_mistake_analysis": "没有看出 m^2-n^2=(m-n)(m+n)，把已知条件直接乱代。",
                "solution_outline": "用平方差公式把 m^2-n^2 分解为 (m-n)(m+n)，再整体代入 m-n=3。",
                "knowledge_tags": [
                    {"tag": "平方差公式", "subject": "math", "confidence": 0.95},
                    {"tag": "整体代入", "subject": "math", "confidence": 0.92},
                ],
            }
        )

        whole = dict(base)
        whole.update(
            {
                "wrong_question_id": "math-0006",
                "question_number": "17",
                "original_question": "若 x=3^m+2，y=9^m，则用 x 的代数式表示 y 为____。",
                "student_answer": "x^2-4",
                "correct_answer": "(x-2)^2",
                "simple_mistake_analysis": "没有把 3^m 作为整体，直接把 x 平方后少了括号结构。",
                "solution_outline": "由 x=3^m+2 得 3^m=x-2；y=9^m=(3^m)^2=(x-2)^2。",
                "knowledge_tags": [
                    {"tag": "整体代换", "subject": "math", "confidence": 0.95},
                    {"tag": "代数式求值", "subject": "math", "confidence": 0.88},
                ],
            }
        )

        (bank / "math.json").write_text(
            json.dumps([first, second, unrelated, formula, substitution, whole]),
            encoding="utf-8",
        )
        return data_dir

    def test_builds_system_knowledge_module_context_from_related_mistakes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            (data_dir / "learning-profile.json").write_text(
                json.dumps(
                    {
                        "profile_id": "local-learning-profile",
                        "learner_alias": "Peter",
                        "grade_level": "八年级",
                        "current_term": "期末复习",
                        "exam_region": "",
                        "subjects": ["math"],
                        "learning_preferences": {
                            "explanation_style": "先讲本质，再做变式。",
                            "difficulty_preference": "balanced",
                            "video_recommendations": False,
                        },
                        "goals": ["期末前补齐分类讨论"],
                        "weak_subjects": ["math"],
                        "updated_at": "2026-07-01T08:00:00+08:00",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "build-context",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--system-topic",
                    "指数方程中的幂等于 1 与分类讨论",
                    "--tag",
                    "指数方程",
                    "--tag",
                    "分类讨论",
                    "--now",
                    "2026-07-01T09:00:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            context_path = Path(summary["context_path"])
            self.assertTrue(context_path.exists())
            context = json.loads(context_path.read_text(encoding="utf-8"))

            self.assertEqual(context["schema_version"], "knowledge_module_context.v1")
            self.assertEqual(context["subject"], "math")
            self.assertEqual(context["system_topic"], "指数方程中的幂等于 1 与分类讨论")
            self.assertEqual(context["linked_wrong_question_ids"], ["math-0001", "math-0002"])
            self.assertEqual(context["learner_profile_ref"], "learning-profile.json")
            self.assertEqual(context["phase1_contract"]["learner_context"]["grade_level"], "八年级")
            self.assertEqual(context["phase1_contract"]["learner_context"]["source"], "learning_profile")
            self.assertEqual(context["phase1_contract"]["lesson_type"], "review")
            self.assertIn("指数方程中的幂等于 1 与分类讨论", context["phase1_contract"]["big_question"])
            self.assertIn("先讲本质", context["phase1_contract"]["learner_context"]["explanation_style"])
            self.assertEqual(context["knowledge_context_pack"]["topic"], "指数方程中的幂等于 1 与分类讨论")
            self.assertGreaterEqual(len(context["knowledge_context_pack"]["prerequisites"]), 3)
            self.assertGreaterEqual(len(context["knowledge_context_pack"]["common_errors"]), 1)
            self.assertGreaterEqual(len(context["knowledge_context_pack"]["canonical_examples"]), 1)
            self.assertEqual(context["knowledge_context_pack"]["canonical_examples"][0]["source"], "generated_canonical")
            self.assertNotIn(
                context["knowledge_context_pack"]["canonical_examples"][0]["stem"],
                [anchor["question"] for anchor in context["problem_anchors"]],
            )
            self.assertGreaterEqual(len(context["knowledge_context_pack"]["variant_taxonomy"]), 3)
            first_principles_model = context["first_principles_model"]
            self.assertEqual(first_principles_model["model_id"], "power_equals_one")
            mechanism_text = json.dumps(first_principles_model["mechanisms"], ensure_ascii=False)
            self.assertIn("乘法单位元", mechanism_text)
            self.assertIn("零次幂", mechanism_text)
            self.assertIn("奇偶循环", mechanism_text)
            self.assertIn("A=1", mechanism_text)
            self.assertIn("B=0", mechanism_text)
            self.assertIn("A=-1", mechanism_text)
            self.assertGreaterEqual(len(first_principles_model["candidate_tests"]), 4)
            self.assertGreaterEqual(len(context["knowledge_atoms"]), 3)
            self.assertEqual(
                len({atom["first_principle"] for atom in context["knowledge_atoms"]}),
                len(context["knowledge_atoms"]),
            )
            self.assertIn("and", context["abt"])
            self.assertIn("but", context["abt"])
            self.assertIn("therefore", context["abt"])
            self.assertGreaterEqual(len(context["transfer_tasks"]), 3)
            self.assertGreaterEqual(len({task["bloom_level"] for task in context["transfer_tasks"]}), 3)
            self.assertTrue(all("=" in task["question"] for task in context["levelled_practice"]))
            self.assertNotIn(
                "用一句话说明",
                "\n".join(task["question"] for task in context["levelled_practice"]),
            )
            self.assertEqual(
                [item["purpose"] for item in context["teaching_illustrations"]],
                ["concept_anchor", "solution_path", "trap_guardrail"],
            )
            self.assertTrue(all(item["style"] == "xiaohei" for item in context["teaching_illustrations"]))

            accepted = subprocess.run(
                [sys.executable, str(VALIDATOR), "--kind", "knowledge-module-context", str(context_path)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(accepted.returncode, 0, accepted.stderr)

            rendered = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "render-page",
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
            self.assertEqual(rendered.returncode, 0, rendered.stderr)
            render_summary = json.loads(rendered.stdout)
            html_path = Path(render_summary["html_path"])
            self.assertEqual(render_summary["html_ref"], "knowledge-modules/math/topic-66b4989fa515/index.html")
            self.assertTrue(html_path.exists())
            html = html_path.read_text(encoding="utf-8")
            self.assertIn("knowledge-module-page", html)
            self.assertIn("pixel-world", html)
            self.assertIn("指数方程中的幂等于 1 与分类讨论", html)
            self.assertIn("大问题", html)
            self.assertIn("知识地图", html)
            self.assertIn("错题证据", html)
            self.assertIn("知识原子", html)
            self.assertIn("动态演示骨架", html)
            self.assertNotIn("小黑漫画计划", html)
            self.assertNotIn("concept_anchor", html)
            self.assertIn("math-0001", html)
            self.assertIn("你只考虑指数为 0", html)
            self.assertNotIn("学生", html)
            self.assertNotIn("老师", html)
            self.assertNotIn("家长", html)
            self.assertNotIn("教学", html)
            self.assertLess(html.index('id="stage-analysis"'), html.index('id="stage-evidence"'))
            self.assertNotIn("{{", html)
            metadata = json.loads((html_path.parent / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["module_id"], context["module_id"])
            self.assertEqual(metadata["html_ref"], render_summary["html_ref"])

            prompt_path = data_dir / "tmp" / "concept-anchor-prompt.txt"
            prompt = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "build-xiaohei-prompt",
                    "--data-dir",
                    str(data_dir),
                    "--context",
                    str(context_path),
                    "--purpose",
                    "concept_anchor",
                    "--output",
                    str(prompt_path),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(prompt.returncode, 0, prompt.stderr)
            prompt_text = prompt_path.read_text(encoding="utf-8")
            self.assertIn("原版小黑", prompt_text)
            self.assertIn("黑色实心", prompt_text)
            self.assertIn("文字必须画在漫画里", prompt_text)
            self.assertIn("指数方程中的幂等于 1 与分类讨论", prompt_text)
            self.assertIn("concept_anchor", prompt_text)
            self.assertIn("Knowledge-system structure", prompt_text)
            self.assertIn("Variant taxonomy", prompt_text)
            self.assertNotIn("Wrong-question evidence:", prompt_text)
            self.assertNotIn("题目=", prompt_text)
            self.assertNotIn("学生答案=", prompt_text)

            image_ref = "knowledge-modules/math/topic-66b4989fa515/assets/concept-anchor.png"
            image_path = data_dir / image_ref
            image_path.parent.mkdir(parents=True)
            image_path.write_bytes(PNG_1X1)
            attached = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "attach-xiaohei-image",
                    "--data-dir",
                    str(data_dir),
                    "--context",
                    str(context_path),
                    "--purpose",
                    "concept_anchor",
                    "--image-ref",
                    image_ref,
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(attached.returncode, 0, attached.stderr)
            attached_summary = json.loads(attached.stdout)
            self.assertEqual(attached_summary["image_ref"], image_ref)
            updated_context = json.loads(context_path.read_text(encoding="utf-8"))
            concept = next(item for item in updated_context["teaching_illustrations"] if item["purpose"] == "concept_anchor")
            self.assertEqual(concept["image_ref"], image_ref)
            self.assertFalse(concept["needs_review"])

            rerendered = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "render-page",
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
            self.assertEqual(rerendered.returncode, 0, rerendered.stderr)
            rerendered_html = html_path.read_text(encoding="utf-8")
            self.assertIn('class="xiaohei-image"', rerendered_html)
            self.assertIn("assets/concept-anchor.png", rerendered_html)

    def test_builds_algebra_structure_module_for_core_topic(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "build-context",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--system-topic",
                    "整式乘法中的结构识别与整体代换",
                    "--tag",
                    "完全平方公式",
                    "--tag",
                    "平方差公式",
                    "--tag",
                    "整体代入",
                    "--tag",
                    "整体代换",
                    "--now",
                    "2026-07-02T10:00:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            context_path = Path(json.loads(result.stdout)["context_path"])
            context = json.loads(context_path.read_text(encoding="utf-8"))

            self.assertEqual(context["system_topic"], "整式乘法中的结构识别与整体代换")
            self.assertGreaterEqual(len(context["linked_wrong_question_ids"]), 3)
            self.assertEqual(context["first_principles_model"]["model_id"], "algebraic_structure_substitution")
            model_text = json.dumps(context["first_principles_model"], ensure_ascii=False)
            self.assertIn("结构识别", model_text)
            self.assertIn("完全平方", model_text)
            self.assertIn("平方差", model_text)
            self.assertIn("整体代换", model_text)
            self.assertIn("目标倒推", model_text)
            self.assertIn("小例子", model_text)
            self.assertIn("animation_kind", model_text)
            self.assertIn("交叉项一正一负", model_text)
            self.assertTrue(
                all(
                    "simple_example" in mechanism and "animation_kind" in mechanism and "micro_steps" in mechanism
                    for mechanism in context["first_principles_model"]["mechanisms"]
                )
            )
            self.assertNotIn("乘法单位元", model_text)
            taxonomy_text = json.dumps(context["knowledge_context_pack"]["variant_taxonomy"], ensure_ascii=False)
            self.assertIn("公式结构", taxonomy_text)
            self.assertIn("整体替换", taxonomy_text)
            self.assertIn("目标式倒推", taxonomy_text)
            self.assertTrue(all(("=" in item["question"] or "^" in item["question"]) for item in context["levelled_practice"]))
            research_text = json.dumps(context["research_pack"], ensure_ascii=False)
            self.assertIn("OpenStax", research_text)
            self.assertIn("Mathigon", research_text)
            self.assertIn("GeoGebra", research_text)
            self.assertGreaterEqual(len(context["research_pack"]["sources"]), 3)
            student_pack = context["student_lesson_pack"]
            self.assertEqual(student_pack["pack_id"], "student-lesson-pack-v1")
            self.assertEqual(student_pack["estimated_minutes"], 7)
            self.assertEqual(student_pack["reference"]["source"], "built_in_fallback")
            self.assertEqual(
                student_pack["reference"]["canonical_name"],
                "整式乘法中的结构识别与整体代换",
            )
            student_pack_text = json.dumps(student_pack, ensure_ascii=False)
            self.assertIn("整式乘法中的结构识别与整体代换", student_pack_text)
            self.assertIn("初中", student_pack_text)
            self.assertIn("两头平方", student_pack_text)
            self.assertIn("错法", student_pack_text)
            self.assertIn("正法", student_pack_text)
            self.assertEqual(len(student_pack["micro_steps"]), 5)
            self.assertGreaterEqual(len(student_pack["quick_checks"]), 3)
            self.assertEqual(len(context["core_teaching_cards"]), 3)
            for card in context["core_teaching_cards"]:
                self.assertIn("metaphor", card)
                self.assertIn("minimal_example", card)
                self.assertIn("variant_example", card)
                self.assertIn("misconception", card)
                self.assertIn("animation_idea", card)
            game_spec = context["review_game_spec"]
            self.assertEqual(game_spec["game_type"], "minecraft_xfps_target_range")
            self.assertGreaterEqual(len(game_spec["waves"]), 3)
            self.assertTrue(all(wave["source_card_id"] for wave in game_spec["waves"]))
            game_text = json.dumps(game_spec, ensure_ascii=False)
            self.assertIn("正确靶标", game_text)
            self.assertIn("干扰靶标", game_text)

            rendered = subprocess.run(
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
            self.assertNotEqual(rendered.returncode, 0)
            self.assertIn("graph lesson blueprint", rendered.stderr)

    def test_renders_minecraft_courseware_page_from_knowledge_module_context(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            context_result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "build-context",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--system-topic",
                    "指数方程中的幂等于 1 与分类讨论",
                    "--tag",
                    "指数方程",
                    "--tag",
                    "分类讨论",
                    "--now",
                    "2026-07-01T09:00:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(context_result.returncode, 0, context_result.stderr)
            context_path = Path(json.loads(context_result.stdout)["context_path"])

            rendered = subprocess.run(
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

            self.assertNotEqual(rendered.returncode, 0)
            self.assertIn("graph lesson blueprint", rendered.stderr)

    def test_rejects_legacy_teachany_courseware_without_a_graph_blueprint(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            context_result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "build-context",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--system-topic",
                    "指数方程中的幂等于 1 与分类讨论",
                    "--tag",
                    "指数方程",
                    "--tag",
                    "分类讨论",
                    "--now",
                    "2026-07-01T09:00:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(context_result.returncode, 0, context_result.stderr)
            context_path = Path(json.loads(context_result.stdout)["context_path"])

            rendered = subprocess.run(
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
            self.assertNotEqual(rendered.returncode, 0)
            self.assertIn("graph lesson blueprint", rendered.stderr)

    def test_applies_agent_researched_pack_through_cli(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            build = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "build-context",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--system-topic",
                    "分类讨论中的完整解集检查",
                    "--tag",
                    "分类讨论",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            context_path = Path(json.loads(build.stdout)["context_path"])
            built_context = json.loads(context_path.read_text(encoding="utf-8"))
            self.assertEqual(built_context["first_principles_model"]["model_id"], "complete_solution_case_analysis")
            self.assertIn("成立入口枚举", json.dumps(built_context["core_teaching_cards"], ensure_ascii=False))
            candidate_path = data_dir / "live-research-pack.json"
            candidate_path.write_text(
                json.dumps(
                    {
                        "research_status": "agent_live_researched",
                        "topic": "分类讨论中的完整解集检查",
                        "subject": "math",
                        "sources": [
                            {
                                "source_id": "curriculum-standard",
                                "title": "义务教育数学课程标准中的推理与运算要求",
                                "url": "https://www.moe.gov.cn/",
                                "source_type": "curriculum_standard",
                                "usable_idea": "分类讨论要服务于完整推理：先列对象和限制，再逐支检查合法性。",
                            },
                            {
                                "source_id": "openstax-exponents",
                                "title": "OpenStax 指数与方程公开教材",
                                "url": "https://openstax.org/subjects/math",
                                "source_type": "open_textbook",
                                "usable_idea": "用定义和例题校准指数为 0、底数为 1、平方根正负等边界。",
                            },
                            {
                                "source_id": "nrich-systematic",
                                "title": "NRICH 系统化穷举与找规律任务",
                                "url": "https://nrich.maths.org/",
                                "source_type": "problem_solving",
                                "usable_idea": "把“还有没有别的情况”做成可视化清单，训练不漏解。",
                            },
                        ],
                        "teaching_distillation": [
                            "用一句核心问题开场：哪些入口都能让目标成立？",
                            "每个分支必须有成立条件、求解动作、合法性检查。",
                            "练习要混合幂等于 1、完全平方式和参数范围，逼学生迁移。",
                        ],
                        "misconception_signals": [
                            "只写最熟悉的一支答案。",
                            "把平方值直接当成原式值，漏掉正负。",
                            "忘记回代检查分母、底数、整数范围等限制。",
                        ],
                        "animation_game_affordances": [
                            "把分支树做成可点亮路径。",
                            "正确靶标是完整分支，干扰靶标是单一套路。",
                            "命中后要求学生说出合法性检查。",
                        ],
                        "production_note": "由 agent 联网调研后写入，脚本校验并落盘。",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "apply-research-pack",
                    "--data-dir",
                    str(data_dir),
                    "--context",
                    str(context_path),
                    "--research-pack",
                    str(candidate_path),
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["context_path"], str(context_path))
            self.assertEqual(summary["research_status"], "agent_live_researched")
            updated = json.loads(context_path.read_text(encoding="utf-8"))
            self.assertEqual(updated["research_pack"]["research_status"], "agent_live_researched")
            self.assertIn("NRICH", json.dumps(updated["research_pack"], ensure_ascii=False))

    def test_validator_rejects_shallow_tag_wrappers(self):
        shallow = {
            "schema_version": "knowledge_module_context.v1",
            "module_id": "knowledge-module-math-topic-123",
            "subject": "math",
            "system_topic": "指数方程",
            "normalized_topic": "topic-123",
            "generated_at": "2026-07-01T09:00:00+08:00",
            "source_tag_candidates": ["指数方程"],
            "linked_wrong_question_ids": ["math-0001"],
            "anchor_wrong_question_ids": ["math-0001"],
            "learner_profile_ref": None,
            "problem_anchors": [
                {
                    "wrong_question_id": "math-0001",
                    "question": "已知 (2x-3)^{x+3}-1=0，求 x。",
                    "student_answer": "-3",
                    "correct_answer": "x=-3, x=1, x=2",
                    "mistake_analysis": "漏分类。",
                }
            ],
            "knowledge_atoms": [
                {
                    "atom_id": "atom-001",
                    "title": "指数方程",
                    "first_principle": "记住公式。",
                    "prerequisites": ["会算"],
                    "common_misconceptions": ["漏分类"],
                    "evidence_wrong_question_ids": ["math-0001"],
                }
            ],
            "misconception_clusters": [
                {
                    "cluster_id": "misconception-001",
                    "title": "漏分类",
                    "root_cause": "只记公式",
                    "repair_check": "检查",
                    "evidence_wrong_question_ids": ["math-0001"],
                }
            ],
            "abt": {"and": "会公式", "but": "会错", "therefore": "要学"},
            "pretest": [
                {"question": "问1", "expected_answer": "答1"},
                {"question": "问2", "expected_answer": "答2"},
            ],
            "conceptest": {
                "question": "选什么",
                "choices": [
                    {"label": "A", "text": "A", "is_correct": True, "diagnosis": "对"},
                    {"label": "B", "text": "B", "is_correct": False, "diagnosis": "错"},
                    {"label": "C", "text": "C", "is_correct": False, "diagnosis": "错"},
                    {"label": "D", "text": "D", "is_correct": False, "diagnosis": "错"},
                ],
            },
            "scaffolded_examples": [
                {
                    "anchor_wrong_question_id": "math-0001",
                    "teaching_goal": "讲题",
                    "visible_steps": ["一步"],
                    "fade_out_plan": "遮住",
                }
            ],
            "transfer_tasks": [
                {"task_id": "transfer-001", "bloom_level": "understand", "question": "问", "success_criteria": "准则"},
                {"task_id": "transfer-002", "bloom_level": "apply", "question": "问", "success_criteria": "准则"},
                {"task_id": "transfer-003", "bloom_level": "analyze", "question": "问", "success_criteria": "准则"},
            ],
            "posttest": [
                {"question": "问1", "expected_answer": "答1"},
                {"question": "问2", "expected_answer": "答2"},
            ],
            "teaching_illustrations": [
                {
                    "purpose": "concept_anchor",
                    "linked_section": "first_principles",
                    "style": "xiaohei",
                    "structure_type": "anchor",
                    "core_idea": "核心",
                    "prompt": "画小黑",
                    "image_ref": None,
                    "alt_text": "图",
                    "needs_review": True,
                },
                {
                    "purpose": "solution_path",
                    "linked_section": "scaffolded_example",
                    "style": "xiaohei",
                    "structure_type": "path",
                    "core_idea": "路径",
                    "prompt": "画小黑",
                    "image_ref": None,
                    "alt_text": "图",
                    "needs_review": True,
                },
                {
                    "purpose": "trap_guardrail",
                    "linked_section": "trap_guardrail",
                    "style": "xiaohei",
                    "structure_type": "guard",
                    "core_idea": "避错",
                    "prompt": "画小黑",
                    "image_ref": None,
                    "alt_text": "图",
                    "needs_review": True,
                },
            ],
            "dynamic_visual_plan": {
                "visual_kind": "staged_reveal",
                "summary": "演示",
                "steps": ["一步"],
                "status": "planned",
                "confirmation_required": True,
            },
            "html_style": "peter-zhou-pixel-world",
            "gaps": [],
        }

        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as fp:
            json.dump(shallow, fp, ensure_ascii=False)
            path = Path(fp.name)
        try:
            rejected = subprocess.run(
                [sys.executable, str(VALIDATOR), "--kind", "knowledge-module-context", str(path)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
        finally:
            path.unlink(missing_ok=True)

        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("knowledge_context_pack", rejected.stderr)

    def test_validator_rejects_repeated_knowledge_atom_principles(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "build-context",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--system-topic",
                    "指数方程中的幂等于 1 与分类讨论",
                    "--tag",
                    "指数方程",
                    "--now",
                    "2026-07-01T09:00:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            context_path = Path(json.loads(result.stdout)["context_path"])
            context = json.loads(context_path.read_text(encoding="utf-8"))
            for atom in context["knowledge_atoms"]:
                atom["first_principle"] = "重复的第一性原理。"
            context_path.write_text(json.dumps(context, ensure_ascii=False), encoding="utf-8")

            rejected = subprocess.run(
                [sys.executable, str(VALIDATOR), "--kind", "knowledge-module-context", str(context_path)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("first_principle", rejected.stderr)

    def test_explicit_tags_do_not_expand_from_topic_words(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))
            records = json.loads((data_dir / "mistake-bank" / "math.json").read_text(encoding="utf-8"))
            broad_classification = dict(records[0])
            broad_classification.update(
                {
                    "wrong_question_id": "math-0004",
                    "original_question": "若 x²+kx+16 是完全平方式，则 k=____。",
                    "student_answer": "8",
                    "correct_answer": "±8",
                    "knowledge_tags": [
                        {"tag": "完全平方式", "subject": "math", "confidence": 0.9},
                        {"tag": "分类讨论", "subject": "math", "confidence": 0.9},
                    ],
                }
            )
            records.append(broad_classification)
            (data_dir / "mistake-bank" / "math.json").write_text(json.dumps(records), encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "build-context",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--system-topic",
                    "指数方程中的分类讨论",
                    "--tag",
                    "指数方程",
                    "--now",
                    "2026-07-01T09:00:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            context = json.loads(Path(json.loads(result.stdout)["context_path"]).read_text(encoding="utf-8"))
            self.assertEqual(context["linked_wrong_question_ids"], ["math-0001", "math-0002"])
            self.assertNotIn("math-0004", context["linked_wrong_question_ids"])

    def test_builds_phase1_contract_from_inferred_profile_when_profile_is_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "build-context",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--system-topic",
                    "指数方程中的幂等于 1 与分类讨论",
                    "--tag",
                    "指数方程",
                    "--now",
                    "2026-07-01T09:00:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            context = json.loads(Path(json.loads(result.stdout)["context_path"]).read_text(encoding="utf-8"))
            self.assertIsNone(context["learner_profile_ref"])
            self.assertEqual(context["phase1_contract"]["learner_context"]["source"], "inferred")
            self.assertEqual(context["phase1_contract"]["learner_context"]["grade_level"], "未提供")
            self.assertIn("学习档案缺失", context["phase1_contract"]["assumption_note"])

    def test_can_build_context_from_curated_wrong_question_ids(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = self.prepare_data(Path(temp_dir))

            result = subprocess.run(
                [
                    sys.executable,
                    str(KNOWLEDGE_LEARNING),
                    "build-context",
                    "--data-dir",
                    str(data_dir),
                    "--subject",
                    "math",
                    "--system-topic",
                    "幂等于1的完整分类讨论",
                    "--tag",
                    "幂等于1",
                    "--wrong-question-id",
                    "math-0002",
                    "--wrong-question-id",
                    "math-0001",
                    "--now",
                    "2026-07-01T09:00:00+08:00",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            context = json.loads(Path(json.loads(result.stdout)["context_path"]).read_text(encoding="utf-8"))
            self.assertEqual(context["linked_wrong_question_ids"], ["math-0002", "math-0001"])
            self.assertEqual(context["anchor_wrong_question_ids"], ["math-0002", "math-0001"])


if __name__ == "__main__":
    unittest.main()
