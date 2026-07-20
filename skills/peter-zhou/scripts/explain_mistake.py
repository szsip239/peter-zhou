#!/usr/bin/env python3
"""Build explanation prompts and cache ExplanationArtifact records."""

from __future__ import annotations

import argparse
import html
import json
import os
import sys
from pathlib import Path
from typing import Any

from allocate_id import allocate_id
from asset_publisher import publish_directory
from json_store import atomic_write_json, atomic_write_text, load_store
from math_rendering import render_html_math
from validate_record import (
    EXPLANATION_SECTIONS,
    ValidationError,
    load_json,
    validate_explanation_artifact,
    validate_raw_mistake,
)


SKILL_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = SKILL_ROOT / "templates" / "explanation-page.html"
SECTION_LABELS = {
    "question_restatement": "读题目标",
    "student_mistake": "学生走偏",
    "root_cause": "错因矿点",
    "visual_explanation": "证据观察",
    "step_by_step_solution": "搭桥解法",
    "wrong_vs_right_comparison": "岔路对比",
    "method_card": "方法方块",
    "common_traps": "陷阱护栏",
    "follow_up_practice_plan": "练习路线",
}
ASSET_LABELS = {
    "subject_diagram": "学科图示",
    "dynamic_visual": "动态演示",
    "teaching_illustration": "小黑插图",
    "html_page": "讲解页面",
}


def mistake_store_paths(data_dir: Path) -> list[Path]:
    mistake_dir = data_dir / "mistake-bank"
    if not mistake_dir.exists():
        return []
    return sorted(mistake_dir.glob("*.json"))


def load_raw_mistake(data_dir: Path, wrong_question_id: str) -> dict[str, Any]:
    for path in mistake_store_paths(data_dir):
        for record in load_store(path):
            if record.get("wrong_question_id") == wrong_question_id:
                validate_raw_mistake(record)
                return record
    raise ValidationError(f"wrong question not found: {wrong_question_id}")


def crop_image_path(data_dir: Path, raw_mistake: dict[str, Any]) -> Path:
    path = data_dir / raw_mistake["crop_image_ref"]
    if not path.exists():
        raise ValidationError(f"crop image not found: {raw_mistake['crop_image_ref']}")
    return path


def build_explanation_prompt(data_dir: Path, wrong_question_id: str) -> str:
    raw_mistake = load_raw_mistake(data_dir, wrong_question_id)
    crop_path = crop_image_path(data_dir, raw_mistake)
    required_sections = "\n".join(f"- {section}" for section in sorted(EXPLANATION_SECTIONS))
    return f"""# Peter Zhou Explanation Prompt

Use model-native vision to re-read the wrong-question crop, then compare that visual interpretation with the stored RawMistakeRecord.

wrong_question_id: {raw_mistake['wrong_question_id']}
subject: {raw_mistake['subject']}
paper_id: {raw_mistake['paper_id']}
crop_image_path: {crop_path}

RawMistakeRecord:

```json
{json.dumps(raw_mistake, ensure_ascii=False, indent=2)}
```

Return a structured explanation candidate JSON object with:

- summary
- systematic_explanation
- sections object containing exactly these teaching sections:
{required_sections}
- core_concept_analysis object. Explain the examiner's intent before explaining this exact item. Include:
  - core_knowledge_point: the single core knowledge point being tested.
  - first_principle: the invariant or first principle behind this knowledge point, phrased so it still works across problem variants.
  - examiner_intent: what the question setter wants to distinguish or diagnose.
  - why_this_question_tests_it: why this item is a good test of that core point.
  - invariant_across_variants: how to recognize the same underlying idea when the surface form changes.
  - extension_to_this_question: how the core point extends into this concrete wrong question.
- student_reasoning_reconstruction object. Reconstruct the student's likely wrong solving path from the student's answer and visible work, not just the final error. Include:
  - likely_steps array: what the student probably did step by step before writing the wrong answer.
  - misapplied_rule: the mistaken rule, shortcut, memory, or reading strategy the student seems to have used.
  - why_it_looked_reasonable: why that wrong path may have felt plausible to the student at the time.
  - missing_check: the concrete check or question that would have caught the error.
- teaching_sequence array for dynamic-demo scaffolding. Each item must include step_id, title, goal, teacher_explanation, student_action, reveal. This is source material for animation or fallback, not a long standalone explanation when a dynamic visual exists.
- interactive_checks array for low-cost self-checks. Each item must include check_id, check_kind, question, expected_answer, feedback. These checks diagnose understanding; they are not the "练一下" practice questions.
- transfer_practice_questions array with 2-3 real 举一反三 questions. These must be new concrete questions, not questions about the original mistake. Each item must include question, expected_answer, solution_notes, difficulty_tier. Vary the surface form while preserving the core knowledge point.
- dynamic_visual_plan object or null. Include a plan only when staged geometry/physics/process visualization would help. This is a plan only; do not generate animation assets in the default explanation.
- teaching_illustrations array with one default original Xiaohei-style multi-panel teaching comic plan:
  - root_cause_portrait linked to root_cause: Xiaohei represents the student/current wrong thinking and shows the exact error.
  It must include purpose, linked_section, style="xiaohei", structure_type, core_idea, prompt, alt_text, image_ref=null, needs_review=false.
  The plan must ask for a 16:9 comic/storyboard, not a single mascot scene or a side-caption illustration. It should use 2-4 small scenes,
  several Xiaohei actions, orange arrows/paths, and short Chinese labels inside the image so the diagnosis is visible in the comic itself.
  Follow the original Xiaohei IP: pure white background, black solid uneven creature, white dot eyes, thin legs, blank serious expression,
  sparse red/orange/blue handwritten annotations, lots of whitespace, not cute, not a glasses-wearing human, not a PPT/course diagram.
  The prompt must be suitable for the `xiaohei-illustration/` child skill: text and drawing are generated together. Do not request blank
  label boxes, later local text overlay, HTML captions, or PIL/SVG post-processing as the default explanation.
  The running agent should generate the real Xiaohei bitmap by default after caching, then attach image_ref through the script-owned update command before rendering HTML.
- optional_generation_tasks array for natural reminders about high-cost assets only. High-cost assets require user confirmation before generation.
  Valid task kinds include dynamic_visual, subject_diagram, knowledge_page, and video_search. Do not put the default Xiaohei comic here.
  Each item must include task_kind, asset_kind, label, reason, status="suggested", confirmation_required=true.
- video_recommendations array
- html_ref, usually null unless a rich page already exists
- model metadata

Video recommendation rule:

Video recommendations are not part of the default output. Return "video_recommendations": [] unless the user explicitly asks for verified videos. Do not invent video links.
"""


def load_candidate(path: Path) -> dict[str, Any]:
    raw = load_json(path)
    if not isinstance(raw, dict):
        raise ValidationError("explanation candidate must be a JSON object")
    return raw


def cache_explanation_artifact(
    data_dir: Path,
    wrong_question_id: str,
    candidate_path: Path,
    now: str,
    regenerate: bool = False,
) -> dict[str, Any]:
    raw_mistake = load_raw_mistake(data_dir, wrong_question_id)
    subject = raw_mistake["subject"]
    store_path = data_dir / "explanations" / f"{subject}.json"
    existing = load_store(store_path)
    if not regenerate:
        for record in existing:
            if record.get("wrong_question_id") == wrong_question_id:
                validate_explanation_artifact(record)
                return {
                    "explanation_id": record["explanation_id"],
                    "wrong_question_id": wrong_question_id,
                    "artifact_path": str(store_path),
                    "reused": True,
                }
    explanation_id = allocate_id("explanation", existing, subject)
    candidate = load_candidate(candidate_path)

    sections = candidate.get("sections")
    if not isinstance(sections, dict):
        sections = {}
    artifact = {
        "explanation_id": explanation_id,
        "subject": subject,
        "wrong_question_id": wrong_question_id,
        "generated_at": now,
        "summary": candidate.get("summary", ""),
        "systematic_explanation": candidate.get("systematic_explanation", ""),
        "sections": candidate.get("sections"),
        "core_concept_analysis": candidate.get("core_concept_analysis")
        or infer_core_concept_analysis(raw_mistake, sections),
        "student_reasoning_reconstruction": candidate.get("student_reasoning_reconstruction")
        or infer_student_reasoning_reconstruction(sections),
        "teaching_sequence": candidate.get("teaching_sequence"),
        "interactive_checks": candidate.get("interactive_checks"),
        "transfer_practice_questions": candidate.get("transfer_practice_questions"),
        "dynamic_visual_plan": candidate.get("dynamic_visual_plan"),
        "teaching_illustrations": candidate.get("teaching_illustrations"),
        "generated_assets": candidate.get("generated_assets", []),
        "optional_generation_tasks": candidate.get("optional_generation_tasks", []),
        "video_recommendations": candidate.get("video_recommendations", []),
        "html_ref": candidate.get("html_ref"),
        "model": candidate.get("model"),
    }
    validate_explanation_artifact(artifact)
    atomic_write_json(store_path, existing + [artifact])
    return {
        "explanation_id": explanation_id,
        "wrong_question_id": wrong_question_id,
        "artifact_path": str(store_path),
        "reused": False,
    }


def load_explanation_artifact(
    data_dir: Path,
    subject: str,
    explanation_id: str,
) -> tuple[Path, list[dict[str, Any]], int, dict[str, Any]]:
    store_path = data_dir / "explanations" / f"{subject}.json"
    records = load_store(store_path)
    for index, record in enumerate(records):
        if record.get("explanation_id") == explanation_id:
            validate_explanation_artifact(record)
            return store_path, records, index, record
    raise ValidationError(f"explanation artifact not found: {explanation_id}")


def first_xiaohei_illustration(artifact: dict[str, Any]) -> dict[str, Any]:
    for item in artifact.get("teaching_illustrations", []):
        if item.get("style") == "xiaohei" and item.get("purpose") == "root_cause_portrait":
            return item
    raise ValidationError("root_cause_portrait Xiaohei illustration plan not found")


def build_short_xiaohei_labels(artifact: dict[str, Any]) -> list[str]:
    core = artifact.get("core_concept_analysis") or {}
    sections = artifact.get("sections") or {}
    core_point = str(core.get("core_knowledge_point", "")).strip()
    student_mistake = str(sections.get("student_mistake", "")).strip()
    first_principle = str(core.get("first_principle", "")).strip()

    if "A^B=1" in core_point or "A^B=1" in first_principle or "B=0" in student_mistake:
        return ["只看 B=0", "漏掉 A=1", "漏掉 A=-1", "三类入口", "先分类"]

    labels = ["错路", "漏掉检查", "回到本质", "换题也一样"]
    if core_point and len(core_point) <= 12:
        labels.insert(0, core_point)
    else:
        labels.insert(0, "核心考点")
    return labels[:5]


def build_xiaohei_prompt(data_dir: Path, subject: str, explanation_id: str) -> str:
    _, _, _, artifact = load_explanation_artifact(data_dir, subject, explanation_id)
    illustration = first_xiaohei_illustration(artifact)
    core = artifact.get("core_concept_analysis") or {}
    reconstruction = artifact.get("student_reasoning_reconstruction") or {}
    sections = artifact.get("sections") or {}
    labels = build_short_xiaohei_labels(artifact)
    label_block = "\n".join(f"- {label}" for label in labels)

    return f"""Generate one standalone 16:9 horizontal Peter Zhou wrong-question Xiaohei teaching comic.

Use the original Xiaohei illustration style:
Pure white background; minimalist black hand-drawn line art; slightly wobbly pen lines; lots of whitespace; sparse red, orange, and blue handwritten Chinese annotations. Xiaohei is a small solid-black absurd creature with white dot eyes, tiny thin legs, a blank serious expression, and a slightly uneven hand-drawn body. Xiaohei must perform the core conceptual action, not stand as decoration. Not cute, not a mascot, not a glasses-wearing human, not Xiaojing, not a PPT/course slide.

Peter Zhou teaching purpose:
This is the default root-cause comic for one wrong-question explanation. It must make the student's wrong path visible from the student's perspective, then show the missing check and the core idea.

Wrong question:
- explanation_id: {artifact["explanation_id"]}
- subject: {artifact["subject"]}
- wrong_question_id: {artifact["wrong_question_id"]}
- summary: {artifact.get("summary", "")}
- student mistake: {sections.get("student_mistake", "")}
- root cause: {sections.get("root_cause", "")}
- likely wrong path: {json.dumps(reconstruction.get("likely_steps", []), ensure_ascii=False)}
- missing check: {reconstruction.get("missing_check", "")}
- core knowledge point: {core.get("core_knowledge_point", "")}
- first principle: {core.get("first_principle", "")}
- invariant across variants: {core.get("invariant_across_variants", "")}

Comic plan from ExplanationArtifact:
- structure_type: {illustration.get("structure_type", "")}
- core_idea: {illustration.get("core_idea", "")}
- shot prompt: {illustration.get("prompt", "")}

Chinese handwritten labels to generate inside the image:
{label_block}

Hard constraints:
- Generate the text together with the comic image. Do not leave blank label boxes for later text overlay.
- Do not rely on post-processing, external captions, side panels, HTML text, or later local drawing to explain the comic.
- Use at most 5-8 short Chinese handwritten labels; each label should be short and readable.
- One comic explains one root-cause structure only.
- Prefer 2-4 small scenes or one clear absurd mechanism, connected by orange arrows/paths.
- Use red only for the mistake, missing check, or warning; use orange for the main thinking path; use blue only for secondary notes.
- Do not add a top-left title such as “常见坑”, “流程图”, “路线图”, or “系统架构图”.
- Do not replace exact source diagrams, formulas, or student-facing problem figures; this comic is for explaining thinking only.
"""


def attach_xiaohei_image(
    data_dir: Path,
    subject: str,
    explanation_id: str,
    image_ref: str,
    structure_type: str | None = None,
    core_idea: str | None = None,
    prompt: str | None = None,
    alt_text: str | None = None,
) -> dict[str, Any]:
    image_path = data_dir / image_ref
    if not image_path.exists():
        raise ValidationError(f"xiaohei image not found: {image_ref}")
    store_path, records, index, artifact = load_explanation_artifact(data_dir, subject, explanation_id)
    updated = dict(artifact)
    illustrations = [dict(item) for item in updated.get("teaching_illustrations", [])]
    target_index = next(
        (
            idx
            for idx, item in enumerate(illustrations)
            if item.get("style") == "xiaohei" and item.get("purpose") == "root_cause_portrait"
        ),
        None,
    )
    if target_index is None:
        raise ValidationError("root_cause_portrait Xiaohei illustration plan not found")
    illustrations[target_index]["image_ref"] = image_ref
    if structure_type is not None:
        illustrations[target_index]["structure_type"] = structure_type
    if core_idea is not None:
        illustrations[target_index]["core_idea"] = core_idea
    if prompt is not None:
        illustrations[target_index]["prompt"] = prompt
    if alt_text is not None:
        illustrations[target_index]["alt_text"] = alt_text
    updated["teaching_illustrations"] = illustrations

    generated_assets = [
        asset
        for asset in updated.get("generated_assets", [])
        if not (asset.get("asset_kind") == "teaching_illustration" and asset.get("asset_ref") != image_ref)
    ]
    image_asset = {"asset_kind": "teaching_illustration", "asset_ref": image_ref, "status": "generated"}
    if image_asset not in generated_assets:
        generated_assets.append(image_asset)
    updated["generated_assets"] = generated_assets
    optional_tasks = [
        task
        for task in updated.get("optional_generation_tasks", [])
        if task.get("task_kind") != "teaching_illustration_image"
    ]
    updated["optional_generation_tasks"] = optional_tasks

    validate_explanation_artifact(updated)
    records[index] = updated
    atomic_write_json(store_path, records)
    return {
        "explanation_id": explanation_id,
        "image_ref": image_ref,
        "artifact_path": str(store_path),
    }


def render_sections(sections: dict[str, str]) -> str:
    rendered = []
    ordered_sections = [
        "question_restatement",
        "student_mistake",
        "root_cause",
        "visual_explanation",
        "step_by_step_solution",
        "wrong_vs_right_comparison",
        "method_card",
        "common_traps",
        "follow_up_practice_plan",
    ]
    for section in ordered_sections:
        rendered.append(
            f'<section class="quest-block section-{html.escape(section, quote=True)}">'
            f'<h2>{html.escape(SECTION_LABELS[section])} <span>{html.escape(section)}</span></h2>'
            f"<p>{html.escape(sections[section])}</p>"
            "</section>"
        )
    return "\n    ".join(rendered)


def render_videos(videos: list[dict[str, Any]]) -> str:
    if not videos:
        return "<p>No verified video recommendation was added.</p>"
    items = []
    for video in videos:
        title = html.escape(str(video["title"]))
        url = html.escape(str(video["url"]), quote=True)
        items.append(f'<li><a href="{url}">{title}</a></li>')
    return "<ul>" + "".join(items) + "</ul>"


def render_teaching_sequence(steps: list[dict[str, Any]]) -> str:
    items = []
    for step in steps:
        items.append(
            '<article class="teaching-step">'
            f'<h3>{html.escape(step["title"])}</h3>'
            f'<p><strong>目标</strong>: {render_math_text(step["goal"])}</p>'
            f'<p><strong>讲解</strong>: {render_math_text(step["teacher_explanation"])}</p>'
            f'<details><summary>{render_math_text(step["student_action"])}</summary>'
            f'<p>{render_math_text(step["reveal"])}</p></details>'
            "</article>"
        )
    return "\n      ".join(items)


def render_interactive_checks(checks: list[dict[str, Any]]) -> str:
    items = []
    for check in checks:
        items.append(
            '<article class="interactive-check-item">'
            f'<h3>{render_math_text(check["question"])}</h3>'
            f'<p class="section-key">{html.escape(check["check_kind"])}</p>'
            f'<details><summary>先自己作答，再展开参考答案。</summary>'
            f'<p><strong>参考答案</strong>: {render_math_text(check["expected_answer"])}</p>'
            f'<p><strong>反馈</strong>: {render_math_text(check["feedback"])}</p></details>'
            "</article>"
        )
    return "\n      ".join(items)


def render_dynamic_visual_plan(plan: dict[str, Any] | None) -> str:
    if plan is None:
        return "<p>这道题暂不需要动态图示。</p>"
    steps = "".join(f"<li>{html.escape(step)}</li>" for step in plan["steps"])
    return (
        f'<p><strong>{html.escape(plan["visual_kind"])}</strong>: {render_math_text(plan["summary"])}</p>'
        f"<ol>{steps}</ol>"
        "<p><em>需要确认后生成动态素材。</em></p>"
    )


def render_math_expression(raw: str) -> str:
    text = raw.strip()
    replacements = {
        "\\pm": "±",
        "\\le": "≤",
        "\\ge": "≥",
        "\\neq": "≠",
        "\\times": "×",
        "\\cdot": "·",
        "\\,": " ",
        "−": "-",
    }
    for source, target in replacements.items():
        text = text.replace(source, target)

    def parse_group(source: str, start: int) -> tuple[str, int]:
        if start >= len(source):
            return "", start
        opener = source[start]
        if opener not in "{(":
            return source[start], start + 1
        closer = "}" if opener == "{" else ")"
        depth = 1
        cursor = start + 1
        while cursor < len(source) and depth:
            char = source[cursor]
            if char == opener:
                depth += 1
            elif char == closer:
                depth -= 1
            cursor += 1
        if depth == 0:
            return source[start + 1 : cursor - 1], cursor
        return source[start + 1 :], len(source)

    def parse_fraction(source: str, start: int) -> tuple[str, int]:
        numerator, after_num = parse_group(source, start)
        denominator, after_den = parse_group(source, after_num)
        return (
            '<span class="math-frac"><span>'
            + render_math_expression(numerator)
            + "</span><span>"
            + render_math_expression(denominator)
            + "</span></span>",
            after_den,
        )

    output: list[str] = []
    cursor = 0
    while cursor < len(text):
        if text.startswith("\\frac", cursor):
            fraction, cursor = parse_fraction(text, cursor + len("\\frac"))
            output.append(fraction)
            continue
        char = text[cursor]
        if char in {"^", "_"}:
            group, cursor = parse_group(text, cursor + 1)
            tag = "sup" if char == "^" else "sub"
            output.append(f"<{tag}>{render_math_expression(group)}</{tag}>")
            continue
        output.append(html.escape(char))
        cursor += 1
    return '<span class="math-expression">' + "".join(output) + "</span>"


def render_latex_expression(raw: str) -> str:
    latex = raw.strip()
    if not latex:
        return ""
    escaped_latex = html.escape(latex)
    fallback = render_math_expression(latex)
    return (
        '<span class="math-expression latex-expression">'
        f'<span class="latex-source">\\({escaped_latex}\\)</span>'
        f'<span class="latex-fallback" aria-hidden="true">{fallback}</span>'
        "</span>"
    )


def render_math_text(raw: str) -> str:
    return render_html_math(raw)


def infer_core_concept_analysis(raw_mistake: dict[str, Any], sections: dict[str, Any]) -> dict[str, str]:
    tags = raw_mistake.get("knowledge_tags") or []
    core = tags[0]["tag"] if tags and isinstance(tags[0], dict) and tags[0].get("tag") else raw_mistake["subject"]
    root_cause = str(sections.get("root_cause", "")).strip()
    question = str(raw_mistake.get("original_question", "")).strip()
    return {
        "core_knowledge_point": core,
        "first_principle": f"先识别题目真正考的结构，再把表面数字或图形代入同一个结构检查。",
        "examiner_intent": f"出题人想看学生是否真正掌握“{core}”，而不是只套一个熟悉步骤。",
        "why_this_question_tests_it": root_cause or "题目通过一个容易漏检的条件来暴露概念是否完整。",
        "invariant_across_variants": "换数字、换字母、换表达式时，先找不变的概念结构，再做计算。",
        "extension_to_this_question": question or "把核心知识点落实到本题条件，逐项检查学生答案。",
    }


def render_core_concept_analysis(raw: dict[str, Any] | None) -> str:
    analysis = raw or {
        "core_knowledge_point": "待确认核心知识点",
        "first_principle": "需要结合题目继续提炼不随变体改变的底层结构。",
        "examiner_intent": "需要结合原题继续确认出题意图。",
        "why_this_question_tests_it": "需要结合题目条件继续确认。",
        "invariant_across_variants": "需要继续比较同类题的表面变化与不变本质。",
        "extension_to_this_question": "需要结合本题作答继续确认。",
    }
    return (
        '<article class="concept-panel core-concept-analysis">'
        '<div class="concept-kicker">核心考察点 <span class="section-key">core_concept_analysis</span></div>'
        '<p class="core-principle"><span>归到核心知识点</span>'
        f'<strong>{render_math_text(str(analysis.get("core_knowledge_point", "")))}</strong></p>'
        '<div class="concept-reasoning-grid">'
        '<p class="concept-reasoning-item concept-intent"><span>出题人想考</span>'
        f'<strong>{render_math_text(str(analysis.get("examiner_intent", "")))}</strong></p>'
        '<p class="concept-reasoning-item first-principle"><span>第一性原理</span>'
        f'<strong>{render_math_text(str(analysis.get("first_principle", "")))}</strong></p>'
        '<p class="concept-reasoning-item"><span>透过变体看本质</span>'
        f'{render_math_text(str(analysis.get("invariant_across_variants", "")))}</p>'
        '<p class="concept-reasoning-item"><span>落到本题</span>'
        f'{render_math_text(str(analysis.get("extension_to_this_question", "")))}</p>'
        "</div>"
        "</article>"
    )


def infer_student_reasoning_reconstruction(sections: dict[str, Any]) -> dict[str, Any]:
    student_mistake = str(sections.get("student_mistake", "")).strip()
    root_cause = str(sections.get("root_cause", "")).strip()
    wrong_vs_right = str(sections.get("wrong_vs_right_comparison", "")).strip()
    common_traps = str(sections.get("common_traps", "")).strip()
    return {
        "likely_steps": [
            student_mistake or "学生先按自己的理解完成了作答。",
            root_cause or "错误出现在某个关键概念或检查步骤被跳过。",
        ],
        "misapplied_rule": wrong_vs_right or root_cause or "需要从学生答案和书写痕迹继续复核具体误用规则。",
        "why_it_looked_reasonable": common_traps or "这条错误路径当时可能看起来省事或符合直觉。",
        "missing_check": "回到题目条件、学生答案和正确方法逐项核对。",
    }


def render_student_reasoning_reconstruction(raw: dict[str, Any] | None) -> str:
    reconstruction = raw or infer_student_reasoning_reconstruction({})
    steps = reconstruction.get("likely_steps")
    if not isinstance(steps, list) or not steps:
        steps = ["学生的错误解题路径需要结合原题截图继续复核。"]
    step_items = "".join(f"<li>{render_math_text(str(step))}</li>" for step in steps)
    return (
        '<article class="compact-field student-reasoning-reconstruction">'
        '<h3>学生可能怎么解 <span class="section-key">student_reasoning_reconstruction</span></h3>'
        f"<ol>{step_items}</ol>"
        f'<p><strong>误用规则</strong>: {render_math_text(str(reconstruction.get("misapplied_rule", "")))}</p>'
        f'<p><strong>为什么当时像是对的</strong>: {render_math_text(str(reconstruction.get("why_it_looked_reasonable", "")))}</p>'
        f'<p><strong>漏掉的检查</strong>: {render_math_text(str(reconstruction.get("missing_check", "")))}</p>'
        "</article>"
    )


def render_root_cause_flashcard(sections: dict[str, str], raw: dict[str, Any] | None) -> str:
    reconstruction = raw or infer_student_reasoning_reconstruction(sections)
    steps = reconstruction.get("likely_steps")
    if not isinstance(steps, list) or not steps:
        steps = [sections.get("student_mistake", "先按自己的理解写出答案。")]
    preview_steps = "".join(f"<li>{render_math_text(str(step))}</li>" for step in steps[:3])
    return (
        '<article class="story-card root-cause-flashcard">'
        '<div class="flashcard-kicker">让我猜猜你为什么错</div>'
        f'<h3>{render_math_text(sections["root_cause"])}</h3>'
        f"<ol>{preview_steps}</ol>"
        '<p class="flashcard-check"><strong>漏掉的检查</strong>'
        f'{render_math_text(str(reconstruction.get("missing_check", "")))}</p>'
        "</article>"
    )


def render_xiaohei_comic_panel(
    data_dir: Path,
    illustrations: list[dict[str, Any]],
    page_path: Path,
    artifact: dict[str, Any],
) -> str:
    xiaohei = next((item for item in illustrations if item.get("style") == "xiaohei"), None)
    image_markup = (
        '<div class="xiaohei-stage" aria-hidden="true">'
        '<div class="xiaohei-note note-left">只看一扇门</div>'
        '<div class="xiaohei-path"></div>'
        '<div class="xiaohei-door door-open">B=0</div>'
        '<div class="xiaohei-figure"><span></span></div>'
        '<div class="xiaohei-door">A=1</div>'
        '<div class="xiaohei-door">A=-1 偶次方</div>'
        '<div class="xiaohei-note note-right">三类入口都要查</div>'
        "</div>"
    )
    if xiaohei and xiaohei.get("image_ref"):
        image_path = data_dir / xiaohei["image_ref"]
        relative_ref = os.path.relpath(image_path, start=page_path.parent)
        image_markup = (
            '<figure class="xiaohei-comic-frame">'
            f'<img class="teaching-illustration-image" src="{html.escape(relative_ref, quote=True)}" '
            f'alt="{html.escape(xiaohei.get("alt_text", "小黑错因漫画"), quote=True)}">'
            "</figure>"
        )
    return (
        '<article class="wide-card xiaohei-comic teaching-illustrations">'
        '<div class="wide-card-heading">'
        '<h3>小黑错因漫画</h3><span>漫画内含错因</span>'
        "</div>"
        '<div class="xiaohei-comic-layout">'
        f"{image_markup}"
        "</div>"
        "</article>"
    )


def render_generated_assets(data_dir: Path, assets: list[dict[str, Any]], page_path: Path) -> str:
    rendered = []
    for asset in assets:
        if asset["status"] != "generated" or asset["asset_kind"] == "html_page":
            continue
        asset_path = data_dir / asset["asset_ref"]
        relative_ref = os.path.relpath(asset_path, start=page_path.parent)
        escaped_ref = html.escape(relative_ref, quote=True)
        label = html.escape(asset["asset_kind"])
        if asset["asset_ref"].lower().endswith((".html", ".htm")):
            rendered.append(
                '<article class="generated-asset">'
                f"<h3>{label}</h3>"
                f'<iframe class="generated-asset-frame" src="{escaped_ref}" title="{label}" scrolling="no"></iframe>'
                "</article>"
            )
        elif asset["asset_ref"].lower().endswith((".png", ".jpg", ".jpeg", ".svg", ".webp")):
            rendered.append(
                '<article class="generated-asset">'
                f"<h3>{label}</h3>"
                f'<img class="generated-asset-image" src="{escaped_ref}" alt="{label}">'
                "</article>"
            )
        else:
            rendered.append(
                '<article class="generated-asset">'
                f"<h3>{label}</h3>"
                f'<p><a href="{escaped_ref}">{html.escape(asset["asset_ref"])}</a></p>'
                "</article>"
            )
    if not rendered:
        return "<p>暂无已生成的高级素材。</p>"
    return "\n      ".join(rendered)


def render_generated_asset_cards(
    data_dir: Path,
    assets: list[dict[str, Any]],
    page_path: Path,
    asset_kinds: set[str],
    *,
    bare: bool = False,
) -> str:
    cards = []
    for asset in assets:
        if asset["status"] != "generated" or asset["asset_kind"] not in asset_kinds:
            continue
        asset_path = data_dir / asset["asset_ref"]
        relative_ref = os.path.relpath(asset_path, start=page_path.parent)
        escaped_ref = html.escape(relative_ref, quote=True)
        label = html.escape(ASSET_LABELS.get(asset["asset_kind"], asset["asset_kind"]))
        if asset["asset_ref"].lower().endswith((".html", ".htm")):
            body = f'<iframe class="generated-asset-frame" src="{escaped_ref}" title="{label}" scrolling="no"></iframe>'
        elif asset["asset_ref"].lower().endswith((".png", ".jpg", ".jpeg", ".svg", ".webp")):
            body = f'<img class="generated-asset-image" src="{escaped_ref}" alt="{label}">'
        else:
            body = f'<p class="asset-link"><a href="{escaped_ref}">{html.escape(asset["asset_ref"])}</a></p>'
        if bare:
            cards.append(f'<div class="generated-asset generated-asset-surface" aria-label="{label}">{body}</div>')
        else:
            cards.append(
                '<article class="media-card generated-asset">'
                f"<h3>{label} <span>{html.escape(asset['asset_kind'])}</span></h3>"
                f"{body}"
                "</article>"
            )
    return "\n        ".join(cards)


def render_generated_asset_index(data_dir: Path, assets: list[dict[str, Any]], page_path: Path) -> str:
    links = []
    for asset in assets:
        if asset["status"] != "generated":
            continue
        asset_path = data_dir / asset["asset_ref"]
        relative_ref = os.path.relpath(asset_path, start=page_path.parent)
        label = html.escape(ASSET_LABELS.get(asset["asset_kind"], asset["asset_kind"]))
        links.append(
            f'<li><a class="asset-link" href="{html.escape(relative_ref, quote=True)}">'
            f'{label}: {html.escape(asset["asset_ref"])}</a></li>'
        )
    if not links:
        return (
            '<details id="generated-assets" class="asset-index generated-assets">'
            "<summary>素材索引</summary>"
            "<p>暂无已生成的高级素材。</p>"
            "</details>"
        )
    return (
        '<details id="generated-assets" class="asset-index generated-assets">'
        "<summary>素材索引</summary>"
        "<ul>"
        + "".join(links)
        + "</ul>"
        "</details>"
    )


def render_teaching_illustrations(
    data_dir: Path,
    illustrations: list[dict[str, Any]],
    page_path: Path,
) -> str:
    items = []
    for illustration in illustrations:
        image_ref = illustration.get("image_ref")
        image_markup = ""
        if image_ref:
            image_path = data_dir / image_ref
            relative_ref = os.path.relpath(image_path, start=page_path.parent)
            image_markup = (
                f'<img class="teaching-illustration-image" src="{html.escape(relative_ref, quote=True)}" '
                f'alt="{html.escape(illustration["alt_text"], quote=True)}">'
            )
        items.append(
            '<article class="teaching-illustration">'
            f'<h3>{html.escape(illustration["purpose"])}</h3>'
            f'<p><strong>{html.escape(illustration["linked_section"])}</strong>: '
            f'{html.escape(illustration["core_idea"])}</p>'
            f'<p class="illustration-shot">{html.escape(illustration["prompt"])}</p>'
            f"{image_markup}"
            "</article>"
        )
    return "\n      ".join(items)


def render_inline_teaching_illustrations(
    data_dir: Path,
    illustrations: list[dict[str, Any]],
    page_path: Path,
    linked_sections: set[str],
) -> str:
    cards = []
    for illustration in illustrations:
        if illustration["linked_section"] not in linked_sections:
            continue
        image_ref = illustration.get("image_ref")
        if image_ref:
            image_path = data_dir / image_ref
            relative_ref = os.path.relpath(image_path, start=page_path.parent)
            media = (
                f'<img class="teaching-illustration-image" src="{html.escape(relative_ref, quote=True)}" '
                f'alt="{html.escape(illustration["alt_text"], quote=True)}">'
            )
        else:
            media = (
                "<details>"
                "<summary>插图未生成，查看镜头提示</summary>"
                f'<p>{html.escape(illustration["prompt"])}</p>'
                "</details>"
            )
        cards.append(
            '<article class="media-card teaching-illustrations">'
            f'<h3>{html.escape(illustration["purpose"])} <span>{html.escape(illustration["style"])}</span></h3>'
            f'<p>{render_math_text(illustration["core_idea"])}</p>'
            f"{media}"
            "</article>"
        )
    return "\n        ".join(cards)


def render_optional_generation_tasks(tasks: list[dict[str, Any]]) -> str:
    if not tasks:
        return "<p>本页已经包含完整解析。暂无需要额外确认生成的高成本素材。</p>"
    items = []
    for task in tasks:
        items.append(
            '<li class="optional-generation-task">'
            f'<strong>{html.escape(task["label"])}</strong>'
            f'<span>{html.escape(task["task_kind"])}</span>'
            f'<p>{html.escape(task["reason"])}</p>'
            "<em>需要确认后生成</em>"
            "</li>"
        )
    return '<ul class="optional-generation-list">' + "".join(items) + "</ul>"


def render_trap_flashcard(
    sections: dict[str, str],
    checks: list[dict[str, Any]],
    core_concept_analysis: dict[str, Any] | None,
) -> str:
    first_check = checks[0] if checks else None
    first_principle = (
        str((core_concept_analysis or {}).get("first_principle", "")).strip()
        or sections["method_card"]
    )
    invariant = (
        str((core_concept_analysis or {}).get("invariant_across_variants", "")).strip()
        or sections["wrong_vs_right_comparison"]
    )
    return (
        '<article class="story-card trap-flashcard">'
        '<div class="flashcard-kicker">防陷阱</div>'
        f'<h3>{render_math_text(sections["common_traps"])}</h3>'
        f'<p><strong>第一性原理</strong>{render_math_text(first_principle)}</p>'
        f'<p><strong>透过变体看本质</strong>{render_math_text(invariant)}</p>'
        f'<p><strong>检查逻辑</strong>{render_math_text(first_check["feedback"] if first_check else sections["wrong_vs_right_comparison"])}</p>'
        "</article>"
    )


def render_practice_flashcard(
    transfer_practice_questions: list[dict[str, Any]] | None,
    checks: list[dict[str, Any]],
    sections: dict[str, str],
    artifact: dict[str, Any],
) -> str:
    practice_items = []
    submission_items = []
    transfer_items = transfer_practice_questions or []
    for index, item in enumerate(transfer_items[:3], start=1):
        practice_key = f"transfer-{index:04d}"
        answer_id = f"pz-practice-answer-{practice_key}"
        question = str(item["question"])
        submission_items.append(
            {
                "practice_key": practice_key,
                "subject": artifact["subject"],
                "linked_wrong_question_ids": [artifact["wrong_question_id"]],
                "question_snapshot": question,
                "grading_ref": {
                    "artifact_kind": "explanation_artifact",
                    "explanation_id": artifact["explanation_id"],
                    "inline_practice_key": practice_key,
                },
                "answer_element_id": answer_id,
            }
        )
        practice_items.append(
            '<li class="practice-question">'
            f'<p><strong>{index}.</strong> {render_math_text(item["question"])}</p>'
            f'<label class="practice-answer-label" for="{answer_id}">答：</label>'
            f'<textarea id="{answer_id}" class="practice-answer" data-practice-key="{practice_key}"></textarea>'
            "</li>"
        )
    if not practice_items:
        for index, check in enumerate(checks[:2], start=1):
            practice_key = f"check-{index:04d}"
            answer_id = f"pz-practice-answer-{practice_key}"
            question = str(check["question"])
            submission_items.append(
                {
                    "practice_key": practice_key,
                    "subject": artifact["subject"],
                    "linked_wrong_question_ids": [artifact["wrong_question_id"]],
                    "question_snapshot": question,
                    "grading_ref": {
                        "artifact_kind": "explanation_artifact",
                        "explanation_id": artifact["explanation_id"],
                        "inline_practice_key": practice_key,
                    },
                    "answer_element_id": answer_id,
                }
            )
            practice_items.append(
                '<li class="practice-question practice-fallback">'
                f'<p><strong>{index}.</strong> {render_math_text(check["question"])}</p>'
                f'<label class="practice-answer-label" for="{answer_id}">答：</label>'
                f'<textarea id="{answer_id}" class="practice-answer" data-practice-key="{practice_key}"></textarea>'
                "</li>"
            )
    while len(practice_items) < 2:
        practice_key = f"generated-{len(practice_items) + 1:04d}"
        answer_id = f"pz-practice-answer-{practice_key}"
        question = "用本题方法重做一道同类题，并写出完整检查清单。"
        submission_items.append(
            {
                "practice_key": practice_key,
                "subject": artifact["subject"],
                "linked_wrong_question_ids": [artifact["wrong_question_id"]],
                "question_snapshot": question,
                "grading_ref": {
                    "artifact_kind": "explanation_artifact",
                    "explanation_id": artifact["explanation_id"],
                    "inline_practice_key": practice_key,
                },
                "answer_element_id": answer_id,
            }
        )
        practice_items.append(
            '<li class="practice-question">'
            f'<p><strong>{len(practice_items) + 1}.</strong> {render_math_text(question)}</p>'
            f'<label class="practice-answer-label" for="{answer_id}">答：</label>'
            f'<textarea id="{answer_id}" class="practice-answer" data-practice-key="{practice_key}"></textarea>'
            "</li>"
        )
    submission_config = {
        "schema_version": "answer_submission_bundle.v1",
        "submission_source": "explanation_practice_html",
        "source_artifact": {
            "artifact_kind": "explanation_page",
            "explanation_id": artifact["explanation_id"],
            "wrong_question_id": artifact["wrong_question_id"],
            "html_ref": f"explanation-pages/{artifact['subject']}/{artifact['explanation_id']}/index.html",
        },
        "items": submission_items,
    }
    config_json = json.dumps(submission_config, ensure_ascii=False).replace("</", "<\\/")
    return (
        '<article class="story-card practice-flashcard interactive-checks">'
        '<div class="flashcard-kicker">练一下</div>'
        '<h3>先答题，提交后由 Peter Zhou 批改。</h3>'
        '<ol class="practice-question-list">'
        + "".join(practice_items)
        + "</ol>"
        '<div class="practice-submit-actions">'
        '<button type="button" class="practice-submit-button" data-practice-download>下载提交 JSON</button>'
        '<span class="practice-submit-status" data-practice-status>草稿自动保存在当前浏览器。</span>'
        "</div>"
        f'<script type="application/json" data-practice-config>{config_json}</script>'
        """<script>
(function () {
  var card = document.currentScript.closest(".practice-flashcard");
  var configNode = card.querySelector("[data-practice-config]");
  var config = JSON.parse(configNode.textContent);
  var draftKey = "peter-zhou:practice-draft:" + config.source_artifact.explanation_id;
  function nowIso() { return new Date().toISOString(); }
  function submissionId() {
    return "submission-" + new Date().toISOString().replace(/[-:.TZ]/g, "").slice(0, 14);
  }
  function fieldValue(id) {
    var field = document.getElementById(id);
    return field ? field.value : "";
  }
  function bundle() {
    var now = nowIso();
    return {
      schema_version: config.schema_version,
      submission_id: submissionId(),
      submission_source: config.submission_source,
      client_status: "submitted",
      created_at: now,
      submitted_at: now,
      source_artifact: config.source_artifact,
      items: config.items.map(function (item, index) {
        return {
          submission_item_id: "item-" + String(index + 1).padStart(4, "0"),
          target_kind: "inline_explanation_practice",
          subject: item.subject,
          linked_wrong_question_ids: item.linked_wrong_question_ids,
          question_snapshot: item.question_snapshot,
          grading_ref: item.grading_ref,
          answer_format: "text",
          student_answer: fieldValue(item.answer_element_id),
          answered_at: now
        };
      })
    };
  }
  function saveDraft() {
    try {
      var draft = {};
      config.items.forEach(function (item) {
        draft[item.practice_key] = fieldValue(item.answer_element_id);
      });
      localStorage.setItem(draftKey, JSON.stringify({ saved_at: nowIso(), answers: draft }));
    } catch (error) {}
  }
  function restoreDraft() {
    try {
      var raw = localStorage.getItem(draftKey);
      if (!raw) return;
      var draft = JSON.parse(raw);
      config.items.forEach(function (item) {
        var field = document.getElementById(item.answer_element_id);
        if (field && draft.answers && draft.answers[item.practice_key]) {
          field.value = draft.answers[item.practice_key];
        }
      });
    } catch (error) {}
  }
  function downloadSubmission() {
    var payload = bundle();
    var blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = payload.submission_id + ".json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    var status = card.querySelector("[data-practice-status]");
    if (status) status.textContent = "已下载提交 JSON。";
  }
  card.querySelectorAll(".practice-answer").forEach(function (field) {
    field.addEventListener("input", saveDraft);
  });
  var button = card.querySelector("[data-practice-download]");
  if (button) button.addEventListener("click", downloadSubmission);
  restoreDraft();
})();
</script>"""
        "</article>"
    )


def render_solution_demo_body(
    dynamic_assets: str,
    teaching_sequence: list[dict[str, Any]],
    dynamic_visual_plan: dict[str, Any] | None,
) -> str:
    if dynamic_assets.strip():
        return dynamic_assets
    return (
        '<div class="teaching-sequence-fallback">'
        f"{render_teaching_sequence(teaching_sequence)}"
        '<article class="compact-field dynamic-visual-plan">'
        '<h3>动态图示计划 <span class="section-key">dynamic_visual_plan</span></h3>'
        f"{render_dynamic_visual_plan(dynamic_visual_plan)}"
        "</article>"
        "</div>"
    )


def render_crop_image(data_dir: Path, artifact: dict[str, Any], page_path: Path) -> str:
    raw_mistake = load_raw_mistake(data_dir, artifact["wrong_question_id"])
    crop_path = crop_image_path(data_dir, raw_mistake)
    relative_ref = os.path.relpath(crop_path, start=page_path.parent)
    return (
        f'<img class="crop-image" src="{html.escape(relative_ref, quote=True)}" '
        f'alt="Wrong-question crop for {html.escape(artifact["wrong_question_id"], quote=True)}">'
    )


def render_formula_card(data_dir: Path, artifact: dict[str, Any]) -> str:
    raw_mistake = load_raw_mistake(data_dir, artifact["wrong_question_id"])
    formulas = raw_mistake.get("formula_latex") or []
    if not formulas:
        return ""
    items = []
    for formula in formulas:
        if not isinstance(formula, dict) or not formula.get("latex"):
            continue
        items.append(f"<li>{render_latex_expression(str(formula['latex']))}</li>")
    if not items:
        return ""
    return (
        '<article class="compact-field formula-card">'
        '<h3>公式 <span class="section-key">formula_latex</span></h3>'
        "<ul>"
        + "".join(items)
        + "</ul>"
        "</article>"
    )


def render_compact_field(section: str, content: str) -> str:
    return (
        f'<article class="compact-field section-{html.escape(section, quote=True)}">'
        f'<h3>{html.escape(SECTION_LABELS[section])} <span class="section-key">{html.escape(section)}</span></h3>'
        f"<p>{render_math_text(content)}</p>"
        "</article>"
    )


def render_lesson_stages(data_dir: Path, artifact: dict[str, Any], page_path: Path) -> str:
    sections = artifact["sections"]
    subject_assets = render_generated_asset_cards(
        data_dir,
        artifact["generated_assets"],
        page_path,
        {"subject_diagram"},
        bare=True,
    )
    dynamic_assets = render_generated_asset_cards(
        data_dir,
        artifact["generated_assets"],
        page_path,
        {"dynamic_visual"},
        bare=True,
    )
    asset_index = render_generated_asset_index(data_dir, artifact["generated_assets"], page_path)
    return f"""
    <section id="stage-source" class="lesson-stage source-strip wrong-question-crop">
      <h2>原题截图 <span>wrong-question-crop</span></h2>
      <article class="media-card source-crop-card">
        {render_crop_image(data_dir, artifact, page_path)}
      </article>
    </section>
    <section id="stage-diagnosis" class="lesson-stage diagnosis-card">
      <h2>分析原题和找错因 <span>analysis-root-cause</span></h2>
      <div class="diagnosis-grid">
        <div class="analysis-flashcard-stack">
          <article class="compact-field summary-block">
            <h3>一句话判断 <span class="section-key">summary</span></h3>
            <p>{render_math_text(artifact["summary"])}</p>
          </article>
          {render_core_concept_analysis(artifact.get("core_concept_analysis"))}
        </div>
        {render_root_cause_flashcard(sections, artifact.get("student_reasoning_reconstruction"))}
      </div>
      {render_xiaohei_comic_panel(data_dir, artifact["teaching_illustrations"], page_path, artifact)}
    </section>
    <section id="stage-solution" class="lesson-stage solution-card">
      <h2>搭正解 <span>solution-build</span></h2>
      <div class="solution-stack">
        <article class="wide-card dynamic-demo-card teaching-sequence">
          <div class="wide-card-heading">
            <h3>分步讲解就是动态演示 <span class="section-key">teaching_sequence</span></h3>
            <span>step reveal</span>
          </div>
          <p class="solution-summary">{render_math_text(sections["step_by_step_solution"])}</p>
          {render_solution_demo_body(dynamic_assets, artifact["teaching_sequence"], artifact["dynamic_visual_plan"])}
        </article>
        <article class="wide-card subject-concept-card">
          <div class="wide-card-heading">
            <h3>学科图示：核心考察点</h3>
            <span>subject visual</span>
          </div>
          {subject_assets or render_dynamic_visual_plan(artifact["dynamic_visual_plan"])}
        </article>
      </div>
    </section>
    <section id="stage-practice" class="lesson-stage guard-practice-card">
      <h2>防陷阱和练一下 <span>guard-practice</span></h2>
      <div class="guard-practice-grid">
        {render_trap_flashcard(sections, artifact["interactive_checks"], artifact.get("core_concept_analysis"))}
        {render_practice_flashcard(artifact.get("transfer_practice_questions"), artifact["interactive_checks"], sections, artifact)}
      </div>
      {asset_index}
    </section>
    """


def validate_rendered_html(markup: str) -> None:
    if "{{" in markup or "}}" in markup:
        raise ValidationError("rendered HTML contains template placeholders")
    if "interactive-check" not in markup:
        raise ValidationError("rendered HTML must include the declared interaction")
    if "wrong-question-crop" not in markup or "<img" not in markup:
        raise ValidationError("rendered HTML must include the wrong-question crop")
    if "teaching-illustrations" not in markup or "xiaohei-comic" not in markup:
        raise ValidationError("rendered HTML must include one default Xiaohei teaching comic")
    if "teaching-sequence" not in markup:
        raise ValidationError("rendered HTML must include the teaching sequence")
    if "interactive-checks" not in markup:
        raise ValidationError("rendered HTML must include interactive checks")
    if "generated-assets" not in markup:
        raise ValidationError("rendered HTML must include generated assets")
    for anchor in ("#stage-source", "#stage-diagnosis", "#stage-solution", "#stage-practice"):
        if f'href="{anchor}"' not in markup:
            raise ValidationError(f"rendered HTML must include clickable nav anchor {anchor}")


def render_explanation_page(data_dir: Path, subject: str, explanation_id: str) -> dict[str, Any]:
    store_path, records, index, artifact = load_explanation_artifact(data_dir, subject, explanation_id)
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    page_ref = f"explanation-pages/{subject}/{explanation_id}/index.html"
    page_path = data_dir / page_ref
    replacements = {
        "{{title}}": f"Peter Zhou Explanation {explanation_id}",
        "{{meta}}": f"subject={subject} wrong_question_id={artifact['wrong_question_id']}",
        "{{lesson_stages}}": render_lesson_stages(data_dir, artifact, page_path),
    }
    markup = template
    for token, value in replacements.items():
        markup = markup.replace(token, value)
    validate_rendered_html(markup)
    publish_directory(
        page_path.parent,
        {"index.html": markup},
        lambda stage: validate_rendered_html(
            (stage / "index.html").read_text(encoding="utf-8")
        ),
    )

    updated = dict(artifact)
    updated["html_ref"] = page_ref
    generated_assets = list(updated.get("generated_assets", []))
    html_asset = {"asset_kind": "html_page", "asset_ref": page_ref, "status": "generated"}
    if html_asset not in generated_assets:
        generated_assets.append(html_asset)
    updated["generated_assets"] = generated_assets
    validate_explanation_artifact(updated)
    records[index] = updated
    atomic_write_json(store_path, records)
    return {"explanation_id": explanation_id, "page_ref": page_ref, "page_path": str(page_path)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and cache Peter Zhou explanations.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    prompt = subparsers.add_parser("build-prompt", help="build a crop-aware explanation prompt")
    prompt.add_argument("--data-dir", required=True, type=Path)
    prompt.add_argument("--wrong-question-id", required=True)
    prompt.add_argument("--output", required=True, type=Path)
    prompt.add_argument("--json", action="store_true")

    cache = subparsers.add_parser("cache-artifact", help="cache a structured ExplanationArtifact")
    cache.add_argument("--data-dir", required=True, type=Path)
    cache.add_argument("--wrong-question-id", required=True)
    cache.add_argument("--candidate", required=True, type=Path)
    cache.add_argument("--now", required=True)
    cache.add_argument("--regenerate", action="store_true", help="create a new archive entry instead of reusing an existing one")
    cache.add_argument("--json", action="store_true")

    render = subparsers.add_parser("render-page", help="render a local TeachAny-style ExplanationPage")
    render.add_argument("--data-dir", required=True, type=Path)
    render.add_argument("--subject", required=True)
    render.add_argument("--explanation-id", required=True)
    render.add_argument("--json", action="store_true")

    xiaohei_prompt = subparsers.add_parser("build-xiaohei-prompt", help="build a Peter Zhou Xiaohei comic image-generation prompt")
    xiaohei_prompt.add_argument("--data-dir", required=True, type=Path)
    xiaohei_prompt.add_argument("--subject", required=True)
    xiaohei_prompt.add_argument("--explanation-id", required=True)
    xiaohei_prompt.add_argument("--output", required=True, type=Path)
    xiaohei_prompt.add_argument("--json", action="store_true")

    attach = subparsers.add_parser("attach-xiaohei-image", help="attach a generated Xiaohei comic image to an explanation")
    attach.add_argument("--data-dir", required=True, type=Path)
    attach.add_argument("--subject", required=True)
    attach.add_argument("--explanation-id", required=True)
    attach.add_argument("--image-ref", required=True)
    attach.add_argument("--structure-type")
    attach.add_argument("--core-idea")
    attach.add_argument("--prompt")
    attach.add_argument("--alt-text")
    attach.add_argument("--json", action="store_true")

    args = parser.parse_args()

    try:
        if args.command == "build-prompt":
            prompt_text = build_explanation_prompt(args.data_dir, args.wrong_question_id)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(args.output, prompt_text)
            summary = {"prompt_path": str(args.output), "wrong_question_id": args.wrong_question_id}
        elif args.command == "cache-artifact":
            summary = cache_explanation_artifact(
                args.data_dir,
                args.wrong_question_id,
                args.candidate,
                args.now,
                regenerate=args.regenerate,
            )
        elif args.command == "render-page":
            summary = render_explanation_page(args.data_dir, args.subject, args.explanation_id)
        elif args.command == "build-xiaohei-prompt":
            prompt_text = build_xiaohei_prompt(args.data_dir, args.subject, args.explanation_id)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(args.output, prompt_text)
            summary = {
                "prompt_path": str(args.output),
                "subject": args.subject,
                "explanation_id": args.explanation_id,
            }
        elif args.command == "attach-xiaohei-image":
            summary = attach_xiaohei_image(
                args.data_dir,
                args.subject,
                args.explanation_id,
                args.image_ref,
                structure_type=args.structure_type,
                core_idea=args.core_idea,
                prompt=args.prompt,
                alt_text=args.alt_text,
            )
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"explain-mistake: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
