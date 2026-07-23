#!/usr/bin/env python3
"""Deterministic planning for short Agent-chat correction sessions."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from json_store import atomic_write_json, atomic_write_text
from mastery import is_currently_mastered, mastery_score, needs_repeat_correction
from mistake_repository import load_all_mistakes
from validate_record import ValidationError, validate_wrong_question_id


TRANSFER_SCHEMA = "agent_chat_transfer_candidate.v1"
GRADING_CONTEXT_SCHEMA = "agent_chat_grading_context.v1"
PLAN_SCHEMA = "agent_chat_review_plan.v1"


def has_complete_visual_material(data_dir: Path, record: dict[str, Any]) -> bool:
    if record.get("question_kind", "text") != "visual":
        return True
    assets = record.get("student_facing_assets", [])
    for asset in assets if isinstance(assets, list) else []:
        if not isinstance(asset, dict):
            continue
        asset_ref = asset.get("asset_ref")
        if isinstance(asset_ref, str) and (data_dir / asset_ref).is_file():
            return True
        if isinstance(asset.get("content"), str) and asset["content"].strip():
            return True
    return False


def select_original_question(data_dir: Path) -> dict[str, Any]:
    candidates = [
        record
        for record in load_all_mistakes(data_dir)
        if record["is_wrong"]
        and not is_currently_mastered(record)
        and record.get("original_question", "").strip()
        and has_complete_visual_material(data_dir, record)
    ]
    if not candidates:
        raise ValidationError("no eligible unmastered wrong question for Agent-chat review")
    return min(
        candidates,
        key=lambda record: (
            0 if needs_repeat_correction(record) else 1,
            mastery_score(record),
            1 if record["correction"].get("last_attempt_at") else 0,
            record["correction"].get("last_attempt_at") or "",
            record["wrong_question_id"],
        ),
    )


def student_question(record: dict[str, Any]) -> dict[str, Any]:
    context = str(record.get("context_text", "")).strip()
    stem = str(record.get("original_question", "")).strip()
    question_text = f"{context}\n\n{stem}" if context else stem
    safe_assets = []
    for asset in record.get("student_facing_assets", []):
        if not isinstance(asset, dict):
            continue
        safe_assets.append(
            {
                key: asset[key]
                for key in ("asset_type", "title", "content", "asset_ref")
                if key in asset
            }
        )
    return {
        "task_id": "task-0001",
        "target_kind": "original_wrong_question",
        "subject": record["subject"],
        "wrong_question_id": record["wrong_question_id"],
        "question": question_text,
        "student_facing_assets": safe_assets,
    }


def build_transfer_prompt(record: dict[str, Any]) -> str:
    return f"""# Peter Zhou Agent-chat Transfer Practice Task

Create exactly 3 genuine transfer questions for a short student correction session.

Source mistake evidence:

```json
{json.dumps(record, ensure_ascii=False, indent=2)}
```

Return only JSON:

```json
{{
  "schema_version": "agent_chat_transfer_candidate.v1",
  "tasks": [
    {{
      "task_id": "task-0002",
      "subject": "{record['subject']}",
      "linked_wrong_question_ids": ["{record['wrong_question_id']}"],
      "question": "student-facing question with all required context/options",
      "expected_answer": "hidden grading answer",
      "solution_notes": "brief Chinese grading basis"
    }}
  ]
}}
```

Rules:

- Generate 2 or 3 real new questions; prefer 3.
- Keep one subject only and link every task to the source wrong question.
- Preserve all context and options needed to answer.
- Do not ask the student to explain or repeat the original question.
- Do not include answers inside `question`.
- Use Chinese for grading notes.
"""


def validate_transfer_candidate(
    candidate: Any, subject: str, allowed_wrong_question_ids: set[str]
) -> list[dict[str, Any]]:
    if not isinstance(candidate, dict) or candidate.get("schema_version") != TRANSFER_SCHEMA:
        raise ValidationError(f"transfer candidate schema must be {TRANSFER_SCHEMA}")
    tasks = candidate.get("tasks")
    if not isinstance(tasks, list) or not 2 <= len(tasks) <= 3:
        raise ValidationError("transfer candidate must contain 2 or 3 tasks")
    seen_questions = set()
    normalized = []
    for index, task in enumerate(tasks, start=2):
        if not isinstance(task, dict):
            raise ValidationError("transfer tasks must be objects")
        if task.get("subject") != subject:
            raise ValidationError("transfer tasks must stay in the selected subject")
        linked = task.get("linked_wrong_question_ids")
        if not isinstance(linked, list) or not linked:
            raise ValidationError("transfer task requires linked_wrong_question_ids")
        for wrong_question_id in linked:
            validate_wrong_question_id(wrong_question_id, subject)
            if wrong_question_id not in allowed_wrong_question_ids:
                raise ValidationError("transfer task links an out-of-scope wrong question")
        question = task.get("question")
        expected_answer = task.get("expected_answer")
        solution_notes = task.get("solution_notes")
        if not all(isinstance(value, str) and value.strip() for value in (question, expected_answer, solution_notes)):
            raise ValidationError("transfer task question, expected_answer, and solution_notes are required")
        if question in seen_questions:
            raise ValidationError("transfer task questions must be unique")
        seen_questions.add(question)
        normalized.append(
            {
                "task_id": f"task-{index:04d}",
                "subject": subject,
                "linked_wrong_question_ids": linked,
                "question": question,
                "expected_answer": expected_answer,
                "solution_notes": solution_notes,
            }
        )
    return normalized


def build_plan(
    data_dir: Path,
    workflow_id: str,
    original: dict[str, Any],
    candidate_path: Path,
    run_dir: Path,
) -> dict[str, str]:
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    transfer = validate_transfer_candidate(
        candidate,
        original["subject"],
        {original["wrong_question_id"]},
    )
    visible_tasks = [student_question(original)]
    visible_tasks.extend(
        {
            "task_id": task["task_id"],
            "target_kind": "inline_agent_chat_practice",
            "subject": task["subject"],
            "linked_wrong_question_ids": task["linked_wrong_question_ids"],
            "question": task["question"],
            "student_facing_assets": [],
        }
        for task in transfer
    )
    plan = {
        "schema_version": PLAN_SCHEMA,
        "workflow_id": workflow_id,
        "tasks": visible_tasks,
    }
    grading_tasks = [
        {
            "task_id": "task-0001",
            "expected_answer": original["correct_answer"],
            "solution_notes": original.get("solution_outline", ""),
        }
    ]
    grading_tasks.extend(
        {
            "task_id": task["task_id"],
            "expected_answer": task["expected_answer"],
            "solution_notes": task["solution_notes"],
        }
        for task in transfer
    )
    grading = {
        "schema_version": GRADING_CONTEXT_SCHEMA,
        "workflow_id": workflow_id,
        "tasks": grading_tasks,
    }
    plan_path = run_dir / "agent-chat-plan.json"
    grading_path = run_dir / "agent-chat-grading.json"
    atomic_write_json(plan_path, plan)
    atomic_write_json(grading_path, grading)
    return {
        "plan_path": str(plan_path),
        "grading_context_path": str(grading_path),
        "grading_context_ref": str(grading_path.relative_to(data_dir)),
    }


def load_plan(path: Path) -> dict[str, Any]:
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError("invalid Agent-chat review plan") from exc
    if plan.get("schema_version") != PLAN_SCHEMA or not isinstance(plan.get("tasks"), list):
        raise ValidationError("invalid Agent-chat review plan")
    return plan


def question_action(
    task: dict[str, Any],
    position: int,
    total: int,
    previous_feedback: dict[str, Any] | None = None,
    agent_context_ref: str | None = None,
) -> dict[str, Any]:
    action = {
        "kind": "user_question",
        "required_output_schema": "student_answer.text",
        "question": task,
        "progress": {"position": position + 1, "total": total},
        "resume_command": (
            "resume with --student-answer <answer> "
            "--agent-output <agent-chat-item-grading.json>"
        ),
    }
    if agent_context_ref is not None:
        action["agent_context_ref"] = agent_context_ref
        action["agent_output_schema"] = "agent_chat_item_grading.v1"
    if previous_feedback is not None:
        action["previous_feedback"] = previous_feedback
    return action


def write_transfer_prompt(run_dir: Path, original: dict[str, Any]) -> Path:
    path = run_dir / "transfer-generation-prompt.md"
    atomic_write_text(path, build_transfer_prompt(original))
    return path
