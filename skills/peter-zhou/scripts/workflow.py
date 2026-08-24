#!/usr/bin/env python3
"""Run resumable Peter Zhou workflows through one stable Agent-facing interface."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

from agent_chat_review import (
    build_plan as build_chat_review_plan,
    load_plan as load_chat_review_plan,
    question_action,
    select_original_question,
    write_transfer_prompt,
)
from intake_recognition import ingest_recognition_result, mark_source_failed
from json_store import atomic_write_bytes, atomic_write_json, atomic_write_text, load_store
from learning_access import refresh_after_grading
from mastery import mastery_score
from mistake_repository import get_mistake
from recognize_manifest import (
    build_prompt as build_recognition_prompt,
    doubao_fallback,
    load_manifest,
    select_result,
)
from submission_intake import (
    apply_grading,
    build_grading_prompt,
    import_submission,
    merge_grading_results,
    normalize_returned_scan,
    prepare_grading,
    route_source,
)
from validate_record import (
    ValidationError,
    validate_correction_paper,
    validate_source_document,
    validate_source_status_transition,
)
from workflow_store import (
    WORKFLOW_RESULT_SCHEMA,
    allocate_workflow_id,
    find_by_fingerprint,
    list_workflows,
    load_workflow,
    result_envelope,
    save_workflow,
    validate_agent_model_identity,
    workflow_fingerprint,
    workflow_path,
)
from workflow_metrics import (
    aggregate_workflow_metrics,
    empty_workflow_metrics,
    record_agent_task_resumed,
    record_boundary_issued,
    record_cache_event,
    record_external_call,
    record_inline_agent_task,
    record_script_call,
)


def next_action(
    kind: str,
    instructions_ref: Path | None,
    input_refs: list[str],
    output_schema: str,
    resume_command: str,
) -> dict[str, Any]:
    action = {
        "kind": kind,
        "input_refs": input_refs,
        "required_output_schema": output_schema,
        "resume_command": resume_command,
    }
    if instructions_ref is not None:
        action["instructions_ref"] = str(instructions_ref)
    return action


def new_run(
    data_dir: Path,
    kind: str,
    inputs: dict[str, Any],
    now: str,
    refresh: bool,
) -> tuple[dict[str, Any], bool]:
    fingerprint = workflow_fingerprint(kind, inputs)
    if not refresh:
        existing = find_by_fingerprint(data_dir, kind, fingerprint)
        if existing is not None:
            return existing, True
    workflow_id = allocate_workflow_id(data_dir, kind, fingerprint, refresh)
    return (
        {
            "schema_version": "workflow_run.v1",
            "workflow_id": workflow_id,
            "workflow_kind": kind,
            "fingerprint": fingerprint,
            "status": "prepared",
            "completed_steps": [],
            "current_step": "prepare",
            "next_action": None,
            "artifacts": [],
            "warnings": [],
            "error": None,
            "inputs": inputs,
            "performance_metrics": empty_workflow_metrics(),
            "created_at": now,
            "updated_at": now,
        },
        False,
    )


def recognition_start(data_dir: Path, run: dict[str, Any]) -> None:
    manifest_path = Path(run["inputs"]["source_manifest_path"])
    manifest = load_manifest(manifest_path)
    preparation_metrics = manifest.get("preparation_metrics")
    if isinstance(preparation_metrics, dict):
        cache_hit = preparation_metrics.get("rendered_pages_cache_hit")
        render_ms = preparation_metrics.get("pdf_render_ms")
        if isinstance(cache_hit, bool):
            record_cache_event(
                run,
                cache="rendered_pages",
                outcome="hit" if cache_hit else "miss",
                at=run["updated_at"],
            )
        if cache_hit is False and isinstance(render_ms, int) and render_ms >= 0:
            record_external_call(
                run,
                adapter="pdftoppm",
                duration_ms=render_ms,
                outcome="success",
                at=run["updated_at"],
            )
    pending_paper_ids = [
        paper["correction_paper_id"]
        for paper in load_store(data_dir / "correction-papers" / "index.json")
        if paper.get("status") == "generated"
        and isinstance(paper.get("correction_paper_id"), str)
    ]
    if pending_paper_ids:
        start_source_classification(data_dir, run, manifest, pending_paper_ids)
        return
    start_native_recognition(data_dir, run, manifest)


def start_source_classification(
    data_dir: Path,
    run: dict[str, Any],
    manifest: dict[str, Any],
    pending_paper_ids: list[str],
) -> None:
    run_dir = workflow_path(data_dir, run["workflow_id"]).parent
    prompt_path = run_dir / "source-classification-prompt.md"
    atomic_write_text(
        prompt_path,
        f"""# Peter Zhou Source Classification

Inspect only the first rendered page. Decide whether it is a returned Peter Zhou
correction paper or a normal school paper. Do not recognize questions, crop images,
read student answers, or create assets in this step.

Known unanswered correction-paper ids:

```json
{json.dumps(pending_paper_ids, ensure_ascii=False)}
```

Return `source_route_result.v1` only. Use the visible Peter Zhou title/layout and
printed correction-paper id as evidence. Never guess an id.

```json
{{
  "schema_version": "source_route_result.v1",
  "document_kind": "peter_zhou_correction_paper | school_paper",
  "correction_paper_id": "correction-paper-0001",
  "confidence": 0.95,
  "needs_review": false
}}
```
""",
    )
    first_page = manifest["pages"][0]["image_path"]
    run.update(
        {
            "status": "waiting_for_agent",
            "completed_steps": ["prepare", "build_route_prompt"],
            "current_step": "source_classification",
            "next_action": next_action(
                "agent_task",
                prompt_path,
                [first_page],
                "source_route_result.v1",
                (
                    f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                    f"--workflow-id {run['workflow_id']} --agent-output <source-route.json> --json"
                ),
            ),
        }
    )


def start_native_recognition(
    data_dir: Path,
    run: dict[str, Any],
    manifest: dict[str, Any],
) -> None:
    manifest_path = Path(run["inputs"]["source_manifest_path"])
    run_dir = workflow_path(data_dir, run["workflow_id"]).parent
    prompt_path = run_dir / "native-vision-prompt.md"
    atomic_write_text(prompt_path, build_recognition_prompt(manifest))
    run.update(
        {
            "status": "waiting_for_agent",
            "completed_steps": [*run["completed_steps"], "build_prompt"],
            "current_step": "native_vision",
            "next_action": next_action(
                "agent_task",
                prompt_path,
                [
                    str(manifest_path),
                    *(
                        [manifest["document_image_path"]]
                        if manifest.get("document_image_path")
                        else []
                    ),
                    *[page["image_path"] for page in manifest["pages"]],
                ],
                "recognition_result.v1",
                (
                    f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                    f"--workflow-id {run['workflow_id']} --agent-output <recognition.json> --json"
                ),
            ),
        }
    )


def batch_child_is_terminal(child: dict[str, Any]) -> bool:
    return child["status"] in {"completed", "failed"} or (
        child["status"] == "waiting_for_user_review"
        and child.get("current_step") == "review"
    )


def batch_item(child: dict[str, Any], manifest_path: Path, *, reused: bool) -> dict[str, Any]:
    manifest = load_manifest(manifest_path)
    item = {
        "paper_id": manifest["paper_id"],
        "source_file_name": manifest["source_file_name"],
        "child_workflow_id": child["workflow_id"],
        "child_workflow_ref": (
            f"workflows/{child['workflow_id']}/run.json"
        ),
        "outcome": "failed" if child["status"] == "failed" else "completed",
        "needs_review": (
            child["status"] == "waiting_for_user_review"
            and child.get("current_step") == "review"
        ),
        "reused": reused,
    }
    action = child.get("next_action")
    if isinstance(action, dict) and isinstance(action.get("review_report_ref"), str):
        item["review_report_ref"] = action["review_report_ref"]
    if child.get("error"):
        item["error"] = child["error"]
    return item


def update_batch_summary(run: dict[str, Any]) -> None:
    items = run["inputs"]["batch_items"]
    run["result_summary"] = {
        "schema_version": "paper_recognition_batch_summary.v1",
        "total_count": len(run["inputs"]["source_manifest_paths"]),
        "completed_count": sum(item["outcome"] == "completed" for item in items),
        "failed_count": sum(item["outcome"] == "failed" for item in items),
        "needs_review_count": sum(bool(item["needs_review"]) for item in items),
        "skipped_reused_count": sum(bool(item["reused"]) for item in items),
        "items": items,
    }


def mirror_batch_child_action(
    data_dir: Path,
    run: dict[str, Any],
    child: dict[str, Any],
) -> None:
    child_action = child.get("next_action")
    if not isinstance(child_action, dict):
        raise ValidationError("active recognition child is missing next_action")
    action = dict(child_action)
    action["resume_command"] = (
        f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
        f"--workflow-id {run['workflow_id']} --agent-output <agent-output.json> --json"
    )
    run.update(
        {
            "status": child["status"],
            "current_step": child.get("current_step"),
            "next_action": action,
            "error": None,
        }
    )


def advance_recognition_batch(data_dir: Path, run: dict[str, Any], now: str) -> None:
    manifest_paths = run["inputs"]["source_manifest_paths"]
    index = int(run["inputs"].get("current_manifest_index", 0))
    while index < len(manifest_paths):
        manifest_path = Path(manifest_paths[index])
        child_inputs = {"source_manifest_path": str(manifest_path)}
        if run["inputs"].get("agent_model_identity"):
            child_inputs["agent_model_identity"] = run["inputs"][
                "agent_model_identity"
            ]
        child, reused = new_run(
            data_dir,
            "paper_recognition",
            child_inputs,
            now,
            bool(run["inputs"].get("refresh_children")),
        )
        if not reused:
            recognition_start(data_dir, child)
            record_cache_event(
                child,
                cache="workflow_fingerprint",
                outcome="miss",
                at=now,
            )
            save_workflow(data_dir, child)
        run["inputs"]["current_manifest_index"] = index
        run["inputs"]["current_child_workflow_id"] = child["workflow_id"]
        run["inputs"]["current_child_reused"] = reused
        if batch_child_is_terminal(child):
            run["inputs"]["batch_items"].append(
                batch_item(child, manifest_path, reused=reused)
            )
            index += 1
            run["inputs"]["current_manifest_index"] = index
            continue
        mirror_batch_child_action(data_dir, run, child)
        update_batch_summary(run)
        run["updated_at"] = now
        return

    update_batch_summary(run)
    run.update(
        {
            "status": "completed",
            "completed_steps": ["prepare", "recognize_all", "aggregate"],
            "current_step": None,
            "next_action": None,
            "artifacts": [
                {
                    "kind": "paper_recognition_workflow",
                    "workflow_id": item["child_workflow_id"],
                    "ref": item["child_workflow_ref"],
                }
                for item in run["inputs"]["batch_items"]
            ],
            "error": None,
            "updated_at": now,
        }
    )


def recognition_batch_start(
    data_dir: Path,
    run: dict[str, Any],
    now: str,
    *,
    refresh_children: bool,
) -> None:
    run["inputs"]["current_manifest_index"] = 0
    run["inputs"]["current_child_workflow_id"] = None
    run["inputs"]["current_child_reused"] = False
    run["inputs"]["batch_items"] = []
    run["inputs"]["refresh_children"] = refresh_children
    run["completed_steps"] = ["prepare"]
    advance_recognition_batch(data_dir, run, now)


def reconcile_completed_batch_child(
    data_dir: Path,
    run: dict[str, Any],
    now: str,
) -> bool:
    if run["status"] == "completed":
        return False
    child_id = run["inputs"].get("current_child_workflow_id")
    if not isinstance(child_id, str):
        return False
    child = load_workflow(data_dir, child_id)
    if not batch_child_is_terminal(child):
        return False

    manifest_paths = run["inputs"]["source_manifest_paths"]
    index = int(run["inputs"]["current_manifest_index"])
    if index >= len(manifest_paths):
        raise ValidationError("recognition batch manifest index is out of range")
    manifest_path = Path(manifest_paths[index])
    if child["inputs"].get("source_manifest_path") != str(manifest_path):
        raise ValidationError("recognition batch child does not match current manifest")
    recorded_child_ids = {
        item.get("child_workflow_id")
        for item in run["inputs"]["batch_items"]
        if isinstance(item, dict)
    }
    if child_id not in recorded_child_ids:
        run["inputs"]["batch_items"].append(
            batch_item(
                child,
                manifest_path,
                reused=bool(run["inputs"].get("current_child_reused")),
            )
        )
    run["inputs"]["current_manifest_index"] = index + 1
    advance_recognition_batch(data_dir, run, now)
    return True


def resume_recognition_child(
    data_dir: Path,
    child: dict[str, Any],
    agent_output: Path,
    now: str,
) -> None:
    if child["current_step"] in {
        "source_classification",
        "native_vision",
        "source_route_review",
    }:
        resume_recognition(data_dir, child, agent_output, now)
    elif child["current_step"] == "returned_scan_extraction":
        resume_returned_scan(data_dir, child, agent_output, now)
    elif child["current_step"] == "returned_scan_review":
        start_returned_scan_grading(data_dir, child, agent_output, now)
    elif child["current_step"] == "returned_scan_grading":
        resume_returned_scan_grading(data_dir, child, agent_output, now)
    else:
        raise ValidationError(
            f"unsupported recognition step: {child['current_step']}"
        )


def resume_recognition_batch(
    data_dir: Path,
    run: dict[str, Any],
    agent_output: Path,
    now: str,
) -> None:
    if reconcile_completed_batch_child(data_dir, run, now):
        return
    child_id = run["inputs"].get("current_child_workflow_id")
    if not isinstance(child_id, str):
        raise ValidationError("recognition batch is missing current child workflow")
    child = load_workflow(data_dir, child_id)
    if child["status"] == "waiting_for_agent":
        record_agent_task_resumed(child, now)
    resume_recognition_child(data_dir, child, agent_output, now)
    save_workflow(data_dir, child)
    if not batch_child_is_terminal(child):
        mirror_batch_child_action(data_dir, run, child)
        run["updated_at"] = now
        return

    manifest_paths = run["inputs"]["source_manifest_paths"]
    index = int(run["inputs"]["current_manifest_index"])
    run["inputs"]["batch_items"].append(
        batch_item(
            child,
            Path(manifest_paths[index]),
            reused=bool(run["inputs"].get("current_child_reused")),
        )
    )
    run["inputs"]["current_manifest_index"] = index + 1
    advance_recognition_batch(data_dir, run, now)


def prepare_workflow_grading(
    data_dir: Path,
    run: dict[str, Any],
    submission_id: str,
    prompt_name: str,
    now: str,
) -> dict[str, Any]:
    run_dir = workflow_path(data_dir, run["workflow_id"]).parent
    prompt_path = run_dir / prompt_name
    preparation_path = run_dir / "grading-preparation.json"
    prepared = prepare_grading(
        data_dir,
        submission_id,
        prompt_path,
        preparation_path,
        now,
    )
    run["inputs"]["grading_preparation_path"] = str(preparation_path)
    run["artifacts"] = [
        *run["artifacts"],
        {"kind": "grading_preparation", "ref": str(preparation_path)},
    ]
    return prepared


def resolved_grading_result_path(
    data_dir: Path,
    run: dict[str, Any],
    agent_output: Path,
) -> Path:
    preparation_path_value = run["inputs"].get("grading_preparation_path")
    if not isinstance(preparation_path_value, str):
        return agent_output
    preparation_path = Path(preparation_path_value)
    preparation = json.loads(preparation_path.read_text(encoding="utf-8"))
    if not preparation.get("unresolved_item_ids"):
        return agent_output
    output = workflow_path(data_dir, run["workflow_id"]).parent / "merged-grading-result.json"
    merge_grading_results(
        data_dir,
        run["inputs"]["submission_id"],
        preparation_path,
        agent_output,
        output,
    )
    return output


def refresh_learning_access_after_grading(
    data_dir: Path,
    grading_summary: dict[str, Any],
    now: str,
) -> dict[str, Any]:
    awarded_points = sum(
        change["points_awarded"]
        for item in grading_summary["items"]
        for change in item["mastery_changes"]
    )
    return refresh_after_grading(data_dir, now, awarded_points)


def answer_grading_start(data_dir: Path, run: dict[str, Any]) -> None:
    submission_file = Path(run["inputs"]["submission_file_path"])
    imported = import_submission(data_dir, submission_file)
    run["inputs"]["submission_id"] = imported["submission_id"]
    run["artifacts"] = [{"kind": "answer_submission", "ref": imported["submission_ref"]}]
    prepared = prepare_workflow_grading(
        data_dir,
        run,
        imported["submission_id"],
        "grading-prompt.md",
        run["created_at"],
    )
    run["completed_steps"] = ["prepare", "import_submission", "prepare_grading"]
    if not prepared["requires_agent"]:
        resume_answer_grading(
            data_dir,
            run,
            Path(prepared["grading_result_path"]),
            run["created_at"],
        )
        return
    prompt_path = Path(prepared["prompt_path"])
    run.update(
        {
            "status": "waiting_for_agent",
            "current_step": "grading",
            "next_action": next_action(
                "agent_task",
                prompt_path,
                [imported["submission_ref"]],
                "answer_grading_result.v1",
                (
                    f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                    f"--workflow-id {run['workflow_id']} --agent-output <grading.json> --json"
                ),
            ),
        }
    )


def explanation_start(data_dir: Path, run: dict[str, Any]) -> None:
    from explain_mistake import build_explanation_prompt, explanation_input_refs

    wrong_question_id = run["inputs"]["wrong_question_id"]
    if not run["inputs"].get("regenerate"):
        subject = wrong_question_id.split("-", 1)[0]
        for artifact in load_store(data_dir / "explanations" / f"{subject}.json"):
            html_ref = artifact.get("html_ref")
            if (
                artifact.get("wrong_question_id") == wrong_question_id
                and isinstance(html_ref, str)
                and (data_dir / html_ref).is_file()
            ):
                run.update(
                    {
                        "status": "completed",
                        "completed_steps": ["prepare", "reuse_archived_explanation"],
                        "current_step": None,
                        "next_action": None,
                        "artifacts": [
                            {
                                "kind": "explanation_page",
                                "ref": html_ref,
                                "explanation_id": artifact["explanation_id"],
                            }
                        ],
                    }
                )
                record_cache_event(
                    run,
                    cache="explanation_archive",
                    outcome="hit",
                    at=run["updated_at"],
                )
                return
        record_cache_event(
            run,
            cache="explanation_archive",
            outcome="miss",
            at=run["updated_at"],
        )
    run_dir = workflow_path(data_dir, run["workflow_id"]).parent
    prompt_path = run_dir / "explanation-prompt.md"
    atomic_write_text(
        prompt_path,
        build_explanation_prompt(data_dir, wrong_question_id),
    )
    run.update(
        {
            "status": "waiting_for_agent",
            "completed_steps": ["prepare", "build_prompt"],
            "current_step": "generate_explanation",
            "next_action": next_action(
                "agent_task",
                prompt_path,
                explanation_input_refs(data_dir, wrong_question_id),
                "explanation_draft.v2",
                (
                    f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                    f"--workflow-id {run['workflow_id']} --agent-output <explanation.json> --json"
                ),
            ),
        }
    )


def build_teaching_draft_prompt(
    subject: str,
    system_topic: str,
    selection_path: Path,
    practice_path: Path,
) -> str:
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    practice = json.loads(practice_path.read_text(encoding="utf-8"))
    return f"""# Peter Zhou Graph Teaching Draft Task

Create one bounded `graph_teaching_draft.v1` for the selected learning unit.

Subject: {subject}
System topic: {system_topic}

Knowledge selection:

```json
{json.dumps(selection, ensure_ascii=False, indent=2)}
```

Verified practice:

```json
{json.dumps(practice, ensure_ascii=False, indent=2)}
```

Return JSON only. Required contract:

- `schema_version`: `graph_teaching_draft.v1`
- `topic_id` and `graph_version`: copy exactly from the selection
- `generated_by`: `agent-native-model`
- `learning_unit_id`: one selected learning unit
- `entry`: title, big_question, diagnostic_question, diagnostic_hint
- `mechanism_cards`: exactly 3 cards
- Every card: card_id, source_node_ids, title, core_sentence, explanation, analogy,
  worked_example, misconception, check, animation_spec
- Every animation_spec: animation_id, goal, visual_kind, autoplay=false, 3-6 cumulative steps
- Every step: step_id, formula, caption, visible_parts[], highlight_parts[]
- `summary`: title, checklist[], final_sentence

Do not change graph scope, practice, node ids, or prerequisite order.
Use concise student-facing Chinese.
"""


def knowledge_start(data_dir: Path, run: dict[str, Any]) -> None:
    run_dir = workflow_path(data_dir, run["workflow_id"]).parent
    prompt_path = run_dir / "graph-teaching-draft-prompt.md"
    atomic_write_text(
        prompt_path,
        build_teaching_draft_prompt(
            run["inputs"]["subject"],
            run["inputs"]["system_topic"],
            Path(run["inputs"]["knowledge_selection_path"]),
            Path(run["inputs"]["knowledge_practice_path"]),
        ),
    )
    run.update(
        {
            "status": "waiting_for_agent",
            "completed_steps": ["prepare", "resolve_graph_inputs", "build_prompt"],
            "current_step": "teaching_draft",
            "next_action": next_action(
                "agent_task",
                prompt_path,
                [
                    run["inputs"]["knowledge_selection_path"],
                    run["inputs"]["knowledge_practice_path"],
                ],
                "graph_teaching_draft.v1",
                (
                    f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                    f"--workflow-id {run['workflow_id']} --agent-output <teaching-draft.json> --json"
                ),
            ),
        }
    )


def correction_paper_start(data_dir: Path, run: dict[str, Any], now: str) -> None:
    from correction_practice import (
        generate_correction_paper,
        pending_printability_reviews,
        selected_wrong_questions,
        write_practice_candidate_prompt,
        write_printability_review_prompt,
    )

    selected = selected_wrong_questions(data_dir, int(run["inputs"]["max_wrong"]))
    if not selected:
        run.update(
            {
                "status": "completed",
                "completed_steps": [*run["completed_steps"], "select_mistakes", "no_op"],
                "current_step": None,
                "next_action": None,
                "result_summary": {
                    "outcome": "no_op",
                    "reason": "no_eligible_correction_questions",
                    "selected_count": 0,
                },
                "updated_at": now,
            }
        )
        return

    from doctor import check_python_module

    reportlab = check_python_module("reportlab", "reportlab.platypus")
    if not reportlab["ok"]:
        raise ValidationError(f"correction-paper preflight failed: {reportlab['detail']}")
    pending = pending_printability_reviews(data_dir, selected)
    record_cache_event(
        run,
        cache="printability_review",
        outcome="miss" if pending else "hit",
        at=now,
    )
    if pending:
        run_dir = workflow_path(data_dir, run["workflow_id"]).parent
        prompt_path = run_dir / "printability-review-prompt.md"
        prepared = write_printability_review_prompt(data_dir, prompt_path, selected)
        run["inputs"]["printability_review_ids"] = prepared["pending_wrong_question_ids"]
        run.update(
            {
                "status": "waiting_for_agent",
                "completed_steps": [*run["completed_steps"], "select_mistakes", "build_printability_review"],
                "current_step": "printability_review",
                "next_action": next_action(
                    "agent_task",
                    prompt_path,
                    prepared["input_refs"],
                    "correction_printability_review.v1",
                    (
                        f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                        f"--workflow-id {run['workflow_id']} --agent-output <printability-review.json> --json"
                    ),
                ),
                "updated_at": now,
            }
        )
        return

    candidate_path = run["inputs"].get("candidate_path")
    if not isinstance(candidate_path, str):
        run_dir = workflow_path(data_dir, run["workflow_id"]).parent
        prompt_path = run_dir / "practice-candidate-prompt.md"
        prepared = write_practice_candidate_prompt(prompt_path, selected)
        run.update(
            {
                "status": "waiting_for_agent",
                "completed_steps": [*run["completed_steps"], "select_mistakes", "build_practice_prompt"],
                "current_step": "generate_practice",
                "next_action": next_action(
                    "agent_task",
                    prompt_path,
                    [],
                    "correction_practice_candidate.v1",
                    (
                        f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                        f"--workflow-id {run['workflow_id']} --agent-output <practice-candidate.json> --json"
                    ),
                ),
                "updated_at": now,
            }
        )
        run["inputs"]["repeat_correction_wrong_question_ids"] = prepared[
            "repeat_correction_wrong_question_ids"
        ]
        return

    summary = generate_correction_paper(
        data_dir,
        Path(candidate_path),
        now,
        int(run["inputs"]["max_wrong"]),
    )
    run.update(
        {
            "status": "completed",
            "completed_steps": ["prepare", "select_mistakes", "generate_practice", "render_pdf"],
            "current_step": None,
            "next_action": None,
            "artifacts": [
                {
                    "kind": "correction_paper",
                    "correction_paper_id": summary["correction_paper_id"],
                    "ref": summary["output_pdf_ref"],
                }
            ],
        }
    )


def resume_correction_paper(
    data_dir: Path,
    run: dict[str, Any],
    agent_output: Path,
    now: str,
) -> None:
    if run["current_step"] == "generate_practice":
        candidate = json.loads(agent_output.read_text(encoding="utf-8"))
        if candidate.get("schema_version") != "correction_practice_candidate.v1":
            raise ValidationError(
                "correction practice candidate must use correction_practice_candidate.v1"
            )
        if not isinstance(candidate.get("practice_questions"), list):
            raise ValidationError("correction practice candidate must contain practice_questions")
        run_dir = workflow_path(data_dir, run["workflow_id"]).parent
        candidate_path = run_dir / "practice-candidate.json"
        atomic_write_json(candidate_path, candidate)
        run["inputs"]["candidate_path"] = str(candidate_path)
        run["completed_steps"] = [*run["completed_steps"], "generate_practice_candidate"]
        run["next_action"] = None
        run["status"] = "running"
        correction_paper_start(data_dir, run, now)
        return
    if run["current_step"] != "printability_review":
        raise ValidationError(f"unsupported correction-paper step: {run['current_step']}")
    from visual_asset_repair import apply_print_reviews

    expected_ids = run["inputs"].get("printability_review_ids")
    if not isinstance(expected_ids, list) or not expected_ids:
        raise ValidationError("correction-paper workflow is missing printability review ids")
    apply_print_reviews(data_dir, agent_output, now, expected_ids)
    run["completed_steps"] = [*run["completed_steps"], "apply_printability_review"]
    run["next_action"] = None
    run["status"] = "running"
    correction_paper_start(data_dir, run, now)


def start_workflow(args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    inputs: dict[str, Any]
    if args.kind == "paper_recognition":
        if len(args.source_manifest) != 1:
            raise ValidationError("paper_recognition requires --source-manifest")
        inputs = {"source_manifest_path": str(args.source_manifest[0].resolve())}
    elif args.kind == "paper_recognition_batch":
        if not args.source_manifest:
            raise ValidationError(
                "paper_recognition_batch requires one or more --source-manifest"
            )
        inputs = {
            "source_manifest_paths": [
                str(path.resolve()) for path in args.source_manifest
            ]
        }
    elif args.kind == "answer_grading":
        if args.submission_file is None:
            raise ValidationError("answer_grading requires --submission-file")
        inputs = {"submission_file_path": str(args.submission_file.resolve())}
    elif args.kind == "agent_chat_review":
        original = select_original_question(args.data_dir)
        inputs = {
            "wrong_question_id": original["wrong_question_id"],
            "subject": original["subject"],
            "mastery_score": mastery_score(original),
            "last_attempt_at": original["correction"].get("last_attempt_at"),
        }
    elif args.kind == "mistake_explanation":
        if len(args.wrong_question_id) != 1:
            raise ValidationError("mistake_explanation requires one --wrong-question-id")
        inputs = {
            "wrong_question_id": args.wrong_question_id[0],
            "regenerate": bool(args.refresh),
        }
    elif args.kind == "knowledge_courseware":
        if not args.subject or not args.system_topic:
            raise ValidationError("knowledge_courseware requires --subject and --system-topic")
        if args.knowledge_selection is None or args.knowledge_practice is None:
            raise ValidationError(
                "knowledge_courseware requires --knowledge-selection and --knowledge-practice"
            )
        inputs = {
            "subject": args.subject,
            "system_topic": args.system_topic,
            "tags": args.tag,
            "wrong_question_ids": args.wrong_question_id,
            "knowledge_selection_path": str(args.knowledge_selection.resolve()),
            "knowledge_practice_path": str(args.knowledge_practice.resolve()),
        }
    elif args.kind == "correction_paper":
        inputs = {
            "max_wrong": args.max_wrong,
        }
        if args.candidate is not None:
            inputs["candidate_path"] = str(args.candidate.resolve())
    else:
        raise ValidationError(f"workflow kind is not implemented yet: {args.kind}")

    agent_model_identity = args.agent_model_identity or os.environ.get(
        "PETER_ZHOU_AGENT_MODEL_IDENTITY"
    )
    if agent_model_identity:
        inputs["agent_model_identity"] = validate_agent_model_identity(
            agent_model_identity
        )

    run, reused = new_run(args.data_dir, args.kind, inputs, args.now, args.refresh)
    if reused:
        if args.kind == "paper_recognition_batch":
            reconcile_completed_batch_child(args.data_dir, run, args.now)
        return run, True
    if args.kind == "paper_recognition":
        recognition_start(args.data_dir, run)
    elif args.kind == "paper_recognition_batch":
        recognition_batch_start(
            args.data_dir,
            run,
            args.now,
            refresh_children=bool(args.refresh),
        )
    elif args.kind == "answer_grading":
        answer_grading_start(args.data_dir, run)
    elif args.kind == "agent_chat_review":
        original = select_original_question(args.data_dir)
        run_dir = workflow_path(args.data_dir, run["workflow_id"]).parent
        prompt_path = write_transfer_prompt(run_dir, original)
        run["inputs"]["current_task_index"] = 0
        run["inputs"]["outcomes_ref"] = (
            f"workflows/{run['workflow_id']}/agent-chat-outcomes.json"
        )
        write_chat_outcomes(args.data_dir, run, [])
        run.update(
            {
                "status": "waiting_for_agent",
                "completed_steps": ["prepare", "select_original"],
                "current_step": "generate_transfer",
                "next_action": next_action(
                    "agent_task",
                    prompt_path,
                    [],
                    "agent_chat_transfer_candidate.v1",
                    (
                        f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {args.data_dir} "
                        f"--workflow-id {run['workflow_id']} --agent-output <transfer.json> --json"
                    ),
                ),
            }
        )
    elif args.kind == "mistake_explanation":
        explanation_start(args.data_dir, run)
    elif args.kind == "knowledge_courseware":
        knowledge_start(args.data_dir, run)
    elif args.kind == "correction_paper":
        correction_paper_start(args.data_dir, run, args.now)
    return run, False


def resume_recognition(data_dir: Path, run: dict[str, Any], agent_output: Path, now: str) -> None:
    manifest_path = Path(run["inputs"]["source_manifest_path"])
    manifest = load_manifest(manifest_path)
    run_dir = workflow_path(data_dir, run["workflow_id"]).parent
    try:
        candidate = json.loads(agent_output.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        candidate = None
    if (
        run["current_step"] == "source_classification"
        and not (
            isinstance(candidate, dict)
            and candidate.get("schema_version") == "source_route_result.v1"
        )
    ):
        raise ValidationError(
            "source classification must return source_route_result.v1"
        )
    if isinstance(candidate, dict) and candidate.get("schema_version") == "source_route_result.v1":
        route = route_source(agent_output)
        if route["route"] != "answer_grading":
            if run["current_step"] not in {
                "source_classification",
                "source_route_review",
            }:
                raise ValidationError(
                    "school-paper route is only valid during source classification"
                )
            start_native_recognition(data_dir, run, manifest)
            run["updated_at"] = now
            return
        if route["needs_review"]:
            route_candidate_path = run_dir / "source-route-candidate.json"
            atomic_write_json(route_candidate_path, candidate)
            run.update(
                {
                    "status": "waiting_for_user_review",
                    "current_step": "source_route_review",
                    "next_action": {
                        "kind": "user_review",
                        "required_output_schema": "source_route_result.v1",
                        "candidate_ref": str(route_candidate_path),
                        "resume_command": (
                            f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                            f"--workflow-id {run['workflow_id']} --agent-output <reviewed-route.json> --json"
                        ),
                    },
                    "updated_at": now,
                }
            )
            return
        returned_file = Path(manifest["source_path"])
        returned_page_paths = [
            str(Path(page["image_path"]))
            for page in manifest["pages"]
            if isinstance(page, dict) and isinstance(page.get("image_path"), str)
        ]
        prompt_path = run_dir / "returned-scan-prompt.md"
        build_returned_scan_prompt(
            data_dir,
            route["correction_paper_id"],
            returned_file,
            prompt_path,
        )
        run["inputs"]["correction_paper_id"] = route["correction_paper_id"]
        run["inputs"]["returned_file_path"] = str(returned_file)
        run["inputs"]["returned_page_image_paths"] = returned_page_paths
        run.update(
            {
                "status": "waiting_for_agent",
                "completed_steps": [
                    *run["completed_steps"],
                    "route_returned_correction_paper",
                ],
                "current_step": "returned_scan_extraction",
                "next_action": next_action(
                    "agent_task",
                    prompt_path,
                    returned_page_paths or [str(returned_file)],
                    "returned_scan_answers.v1",
                    (
                        f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                        f"--workflow-id {run['workflow_id']} --agent-output <returned-answers.json> --json"
                    ),
                ),
                "updated_at": now,
            }
        )
        return
    fallback_path: Path | None = None
    try:
        selected = select_result(data_dir, manifest_path, agent_output, None)
    except ValidationError as native_error:
        fallback_path = run_dir / "doubao-fallback.json"
        fallback_started = time.perf_counter()
        try:
            doubao_fallback(manifest_path, fallback_path)
            selected = select_result(data_dir, manifest_path, agent_output, fallback_path)
        except ValidationError as fallback_error:
            record_external_call(
                run,
                adapter="doubao_fallback",
                duration_ms=int((time.perf_counter() - fallback_started) * 1000),
                outcome="failed",
                at=now,
            )
            mark_source_failed(
                data_dir,
                manifest["source_file_name"],
                now,
                str(fallback_error),
            )
            run.update(
                {
                    "status": "failed",
                    "current_step": "native_vision",
                    "next_action": run.get("next_action"),
                    "error": {
                        "code": "recognition_failed",
                        "message": str(fallback_error),
                        "retryable": True,
                        "native_error": str(native_error),
                    },
                    "updated_at": now,
                }
            )
            return
        record_external_call(
            run,
            adapter="doubao_fallback",
            duration_ms=int((time.perf_counter() - fallback_started) * 1000),
            outcome="success",
            at=now,
        )
    ingested = ingest_recognition_result(
        data_dir,
        Path(selected["canonical_result_path"]),
        manifest_path,
        now,
    )
    review_report_path = run_dir / "mistake-review-report.json"
    atomic_write_json(review_report_path, ingested["review_report"])
    run.update(
        {
            "status": "waiting_for_user_review",
            "completed_steps": [
                "prepare",
                "build_prompt",
                "native_vision",
                "select_result",
                "ingest",
            ],
            "current_step": "review",
            "next_action": {
                "kind": "user_review",
                "required_output_schema": "mistake_review_updates.v1",
                "review_report_ref": str(review_report_path),
                "resume_command": None,
            },
            "artifacts": [
                {
                    "kind": "recognition_result",
                    "ref": selected["canonical_result_path"],
                    "provider": selected["selected"],
                },
                {"kind": "mistake_bank", "ref": ingested["mistake_bank_ref"]},
            ],
            "error": None,
            "updated_at": now,
        }
    )


def build_returned_scan_prompt(
    data_dir: Path,
    correction_paper_id: str,
    returned_file: Path,
    output: Path,
) -> None:
    if not returned_file.is_file():
        raise ValidationError(f"returned file not found: {returned_file}")
    paper = next(
        (
            record
            for record in load_store(data_dir / "correction-papers" / "index.json")
            if record.get("correction_paper_id") == correction_paper_id
        ),
        None,
    )
    if paper is None:
        raise ValidationError(f"correction paper not found: {correction_paper_id}")
    item_map: list[dict[str, str]] = []
    display_index = 1
    for wrong_question_id in paper["source_wrong_question_ids"]:
        mistake = get_mistake(data_dir, wrong_question_id)
        item_map.append(
            {
                "question_number": str(display_index),
                "submission_item_id": f"item-{display_index:04d}",
                "target_kind": "original_wrong_question",
                "subject": wrong_question_id.split("-", 1)[0],
                "wrong_question_id": wrong_question_id,
                "expected_text_marks": mistake.get("text_marks") or [],
            }
        )
        display_index += 1
    for practice_question_id in paper["practice_question_ids"]:
        parts = practice_question_id.split("-")
        item_map.append(
            {
                "question_number": str(display_index),
                "submission_item_id": f"item-{display_index:04d}",
                "target_kind": "stored_practice_question",
                "subject": parts[1] if len(parts) > 2 else "unknown",
                "practice_question_id": practice_question_id,
            }
        )
        display_index += 1
    atomic_write_text(
        output,
        f"""# Peter Zhou Returned Correction Paper Prompt

Use model-native vision to read only the student's handwritten answers from the
provided rendered page images. Do not use OCR as the primary path. Use printed page numbers
and the printed correction-paper id instead of assuming render order is correct.

correction_paper_id: {correction_paper_id}

```json
{json.dumps(item_map, ensure_ascii=False, indent=2)}
```

Return JSON only using `returned_scan_answers.v1`. Every item must be a valid
AnswerSubmissionBundle item target. Include `extraction_confidence` and
`needs_review`; never guess unclear handwriting or an unclear item match. Include
only visibly answered items. Blank answers must not be submitted as attempts.

Do not crop or save per-question screenshots. Do not recreate stems, diagrams, or
question assets, and do not derive answer keys. The issued question and answer key
already exist in durable JSON.

For an unanswered item, add an `unanswered_item_reviews` entry only when a missing,
cropped, mismatched, or unreadable stem/diagram is directly visible, or when the scan
prevents deciding whether the item was answerable. Omit normal blank items. Long
questions may continue on the next printed page, so check that continuation before
reporting a defect.

Exception: every unanswered item whose `expected_text_marks` is non-empty must have
one review entry. Compare each expected target with the actual printed returned page,
not merely with the JSON wording. Return one `text_mark_checks` item for every expected
target, copying field/text/occurrence/style exactly and setting visibility to
`visible`, `missing`, or `unclear`. Missing marks require
`question_status=defective` and `issue_types=["missing_text_marks"]`; unclear marks
require `question_status=unclear` and `issue_types=["unclear_text_marks"]`.

```json
{{
  "question_number": "8",
  "subject": "chinese",
  "wrong_question_id": "chinese-0003",
  "question_status": "defective",
  "issue_types": ["missing_text_marks"],
  "review_notes": "题面写有“加点字”，但目标字下方没有显示着重号。",
  "confidence": 0.98,
  "text_mark_checks": [
    {{
      "field": "original_question",
      "text": "善",
      "occurrence": 1,
      "style": "dot",
      "visibility": "visible | missing | unclear"
    }}
  ]
}}
```

Use `question_status=defective` with concrete `issue_types` such as
`missing_stem`, `missing_diagram`, `cropped_diagram`, `diagram_label_mismatch`, or
`missing_text_marks`.
Use `unclear` only when the scan itself prevents a reliable decision.
""",
    )


def resume_returned_scan(
    data_dir: Path,
    run: dict[str, Any],
    agent_output: Path,
    now: str,
) -> None:
    run_dir = workflow_path(data_dir, run["workflow_id"]).parent
    bundle_path = run_dir / "returned-scan-submission.json"
    normalized = normalize_returned_scan(
        data_dir,
        agent_output,
        Path(run["inputs"]["returned_file_path"]),
        bundle_path,
        now,
    )
    if normalized["unanswered_item_reviews"]:
        review_path = run_dir / "returned-scan-question-review.json"
        atomic_write_json(
            review_path,
            {
                "schema_version": "returned_scan_question_review.v1",
                "correction_paper_id": run["inputs"]["correction_paper_id"],
                "items": normalized["unanswered_item_reviews"],
            },
        )
        run["artifacts"] = [
            *run["artifacts"],
            {"kind": "returned_scan_question_review", "ref": str(review_path)},
        ]
    if normalized["needs_review"]:
        run.update(
            {
                "status": "waiting_for_user_review",
                "completed_steps": [*run["completed_steps"], "normalize_returned_scan"],
                "current_step": "returned_scan_review",
                "next_action": {
                    "kind": "user_review",
                    "required_output_schema": "answer_submission_bundle.v1",
                    "candidate_ref": str(bundle_path),
                    "resume_command": (
                        f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                        f"--workflow-id {run['workflow_id']} --agent-output <reviewed-submission.json> --json"
                    ),
                },
                "updated_at": now,
            }
        )
        return
    start_returned_scan_grading(data_dir, run, bundle_path, now)


def start_returned_scan_grading(
    data_dir: Path,
    run: dict[str, Any],
    bundle_path: Path,
    now: str,
) -> None:
    imported = import_submission(data_dir, bundle_path)
    run["inputs"]["submission_id"] = imported["submission_id"]
    run["artifacts"] = [
        *run["artifacts"],
        {"kind": "answer_submission", "ref": imported["submission_ref"]},
    ]
    prepared = prepare_workflow_grading(
        data_dir,
        run,
        imported["submission_id"],
        "returned-scan-grading-prompt.md",
        now,
    )
    run["completed_steps"] = [
        *run["completed_steps"],
        "normalize_returned_scan",
        "import_submission",
        "prepare_grading",
    ]
    if not prepared["requires_agent"]:
        resume_returned_scan_grading(
            data_dir,
            run,
            Path(prepared["grading_result_path"]),
            now,
        )
        return
    prompt_path = Path(prepared["prompt_path"])
    grading_input_refs = [imported["submission_ref"]]
    run.update(
        {
            "status": "waiting_for_agent",
            "current_step": "returned_scan_grading",
            "next_action": next_action(
                "agent_task",
                prompt_path,
                grading_input_refs,
                "answer_grading_result.v1",
                (
                    f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                    f"--workflow-id {run['workflow_id']} --agent-output <grading.json> --json"
                ),
            ),
            "updated_at": now,
        }
    )


def complete_returned_correction_paper(
    data_dir: Path,
    run: dict[str, Any],
    now: str,
) -> None:
    manifest_path = Path(run["inputs"]["source_manifest_path"])
    manifest = load_manifest(manifest_path)
    source_path = data_dir / "source-documents.json"
    sources = load_store(source_path)
    source_file_name = manifest["source_file_name"]
    for index, source in enumerate(sources):
        if source.get("file_name") != source_file_name:
            continue
        validate_source_document(source)
        if source["status"] not in {"processed", "confirmed"}:
            if source["status"] != "processing":
                validate_source_status_transition(source["status"], "processing")
            validate_source_status_transition("processing", "processed")
            updated = dict(source)
            updated["status"] = "processed"
            updated["processed_at"] = now
            if not updated["paper_name"]:
                updated["paper_name"] = (
                    f"Peter Zhou 订正练习卷 {run['inputs']['correction_paper_id']}"
                )
            validate_source_document(updated)
            sources[index] = updated
            atomic_write_json(source_path, sources)
        break
    else:
        raise ValidationError(f"source document not found: {source_file_name}")

    if manifest.get("status") != "processed":
        manifest["status"] = "processed"
        atomic_write_json(manifest_path, manifest)

    paper_path = data_dir / "correction-papers" / "index.json"
    papers = load_store(paper_path)
    correction_paper_id = run["inputs"]["correction_paper_id"]
    for index, paper in enumerate(papers):
        if paper.get("correction_paper_id") != correction_paper_id:
            continue
        validate_correction_paper(paper)
        if paper["status"] == "generated":
            updated = dict(paper)
            updated["status"] = "answered"
            validate_correction_paper(updated)
            papers[index] = updated
            atomic_write_json(paper_path, papers)
        break
    else:
        raise ValidationError(f"correction paper not found: {correction_paper_id}")


def resume_returned_scan_grading(
    data_dir: Path,
    run: dict[str, Any],
    agent_output: Path,
    now: str,
) -> None:
    raw_grading = json.loads(agent_output.read_text(encoding="utf-8"))
    raw_items = raw_grading.get("items") if isinstance(raw_grading, dict) else None
    if isinstance(raw_items, list) and any(
        isinstance(item, dict) and item.get("needs_review") is True
        for item in raw_items
    ):
        review_path = (
            workflow_path(data_dir, run["workflow_id"]).parent
            / "returned-scan-grading-review.json"
        )
        atomic_write_json(review_path, raw_grading)
        run.update(
            {
                "status": "waiting_for_user_review",
                "completed_steps": [*run["completed_steps"], "grade_unresolved"],
                "current_step": "returned_scan_grading_review",
                "next_action": {
                    "kind": "user_review",
                    "required_output_schema": "answer_grading_result.v1",
                    "candidate_ref": str(review_path),
                    "resume_command": (
                        f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                        f"--workflow-id {run['workflow_id']} --agent-output <reviewed-grading.json> --json"
                    ),
                },
                "updated_at": now,
            }
        )
        return
    grading_result_path = resolved_grading_result_path(data_dir, run, agent_output)
    summary = apply_grading(
        data_dir,
        run["inputs"]["submission_id"],
        grading_result_path,
    )
    learning_access = refresh_learning_access_after_grading(
        data_dir, summary["grading_summary"], now
    )
    complete_returned_correction_paper(data_dir, run, now)
    run.update(
        {
            "status": "completed",
            "completed_steps": [*run["completed_steps"], "grade", "apply_grading"],
            "current_step": None,
            "next_action": None,
            "artifacts": [
                *run["artifacts"],
                {"kind": "processed_submission", "ref": summary["processed_ref"]},
            ],
            "result_summary": summary["grading_summary"],
            "learning_access": learning_access,
            "updated_at": now,
        }
    )


def resume_answer_grading(data_dir: Path, run: dict[str, Any], agent_output: Path, now: str) -> None:
    grading_result_path = resolved_grading_result_path(data_dir, run, agent_output)
    summary = apply_grading(
        data_dir,
        run["inputs"]["submission_id"],
        grading_result_path,
    )
    learning_access = refresh_learning_access_after_grading(
        data_dir, summary["grading_summary"], now
    )
    run.update(
        {
            "status": "completed",
            "completed_steps": [*run["completed_steps"], "grade", "apply_grading"],
            "current_step": None,
            "next_action": None,
            "artifacts": [
                *run["artifacts"],
                {"kind": "processed_submission", "ref": summary["processed_ref"]},
            ],
            "result_summary": summary["grading_summary"],
            "learning_access": learning_access,
            "error": None,
            "updated_at": now,
        }
    )


def find_explanation(
    data_dir: Path, wrong_question_id: str, explanation_id: str
) -> dict[str, Any]:
    subject = wrong_question_id.split("-", 1)[0]
    for record in load_store(data_dir / "explanations" / f"{subject}.json"):
        if record.get("explanation_id") == explanation_id:
            return record
    raise ValidationError(f"explanation artifact not found: {explanation_id}")


def resume_explanation(
    data_dir: Path,
    run: dict[str, Any],
    agent_output: Path | None,
    now: str,
    *,
    skip_optional_asset: bool = False,
) -> None:
    from explain_mistake import (
        attach_xiaohei_image,
        build_xiaohei_prompt,
        cache_explanation_artifact,
        render_explanation_page,
    )

    wrong_question_id = run["inputs"]["wrong_question_id"]
    subject = wrong_question_id.split("-", 1)[0]
    if run["current_step"] == "generate_explanation":
        if agent_output is None:
            raise ValidationError("explanation generation requires --agent-output")
        cached = cache_explanation_artifact(
            data_dir,
            wrong_question_id,
            agent_output,
            now,
            regenerate=bool(run["inputs"].get("regenerate")),
        )
        explanation_id = cached["explanation_id"]
        run["inputs"]["explanation_id"] = explanation_id
        artifact = find_explanation(data_dir, wrong_question_id, explanation_id)
        image_ref = next(
            (
                item.get("image_ref")
                for item in artifact.get("teaching_illustrations", [])
                if item.get("purpose") == "root_cause_portrait"
            ),
            None,
        )
        if isinstance(image_ref, str) and (data_dir / image_ref).is_file():
            rendered = render_explanation_page(data_dir, subject, explanation_id)
            run.update(
                {
                    "status": "completed",
                    "completed_steps": [*run["completed_steps"], "cache_artifact", "render_page"],
                    "current_step": None,
                    "next_action": None,
                    "artifacts": [
                        {
                            "kind": "explanation_page",
                            "ref": rendered["page_ref"],
                            "explanation_id": explanation_id,
                        }
                    ],
                    "updated_at": now,
                }
            )
            return
        run_dir = workflow_path(data_dir, run["workflow_id"]).parent
        prompt_path = run_dir / "xiaohei-prompt.md"
        atomic_write_text(prompt_path, build_xiaohei_prompt(data_dir, subject, explanation_id))
        image_action = next_action(
            "agent_image_task",
            prompt_path,
            [],
            "image/png",
            (
                f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                f"--workflow-id {run['workflow_id']} --agent-output <xiaohei.png> --json"
            ),
        )
        image_action["skip_command"] = (
            f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
            f"--workflow-id {run['workflow_id']} --skip-optional-asset --json"
        )
        run.update(
            {
                "status": "waiting_for_agent",
                "completed_steps": [*run["completed_steps"], "cache_artifact"],
                "current_step": "generate_xiaohei",
                "next_action": image_action,
                "updated_at": now,
            }
        )
        return
    if run["current_step"] == "generate_xiaohei":
        explanation_id = run["inputs"]["explanation_id"]
        if skip_optional_asset:
            rendered = render_explanation_page(data_dir, subject, explanation_id)
            run.update(
                {
                    "status": "completed",
                    "completed_steps": [
                        *run["completed_steps"],
                        "skip_xiaohei",
                        "render_page",
                    ],
                    "current_step": None,
                    "next_action": None,
                    "artifacts": [
                        {
                            "kind": "explanation_page",
                            "ref": rendered["page_ref"],
                            "explanation_id": explanation_id,
                        }
                    ],
                    "warnings": [
                        *run.get("warnings", []),
                        "Xiaohei image generation was unavailable; the archived prompt was retained.",
                    ],
                    "updated_at": now,
                }
            )
            return
        if agent_output is None:
            raise ValidationError("Xiaohei generation requires --agent-output")
        suffix = agent_output.suffix.lower() if agent_output.suffix.lower() in {".png", ".jpg", ".jpeg"} else ".png"
        image_ref = f"explanation-assets/{wrong_question_id}/xiaohei-root-cause{suffix}"
        atomic_write_bytes(data_dir / image_ref, agent_output.read_bytes())
        attach_xiaohei_image(data_dir, subject, explanation_id, image_ref)
        rendered = render_explanation_page(data_dir, subject, explanation_id)
        run.update(
            {
                "status": "completed",
                "completed_steps": [
                    *run["completed_steps"],
                    "generate_xiaohei",
                    "attach_xiaohei",
                    "render_page",
                ],
                "current_step": None,
                "next_action": None,
                "artifacts": [
                    {"kind": "xiaohei_image", "ref": image_ref},
                    {
                        "kind": "explanation_page",
                        "ref": rendered["page_ref"],
                        "explanation_id": explanation_id,
                    },
                ],
                "updated_at": now,
            }
        )
        return
    raise ValidationError(f"unsupported explanation step: {run['current_step']}")


def resume_knowledge(
    data_dir: Path,
    run: dict[str, Any],
    agent_output: Path,
    now: str,
) -> None:
    from knowledge_learning import build_courseware

    if run["current_step"] != "teaching_draft":
        raise ValidationError(f"unsupported knowledge step: {run['current_step']}")
    summary = build_courseware(
        data_dir,
        run["inputs"]["subject"],
        run["inputs"]["system_topic"],
        run["inputs"]["tags"],
        run["inputs"]["wrong_question_ids"],
        now,
        Path(run["inputs"]["knowledge_selection_path"]),
        Path(run["inputs"]["knowledge_practice_path"]),
        agent_output,
    )
    run.update(
        {
            "status": "completed",
            "completed_steps": [
                *run["completed_steps"],
                "teaching_draft",
                "build_courseware",
                "validate_courseware",
            ],
            "current_step": None,
            "next_action": None,
            "artifacts": [
                {
                    "kind": "knowledge_courseware",
                    "module_id": summary["module_id"],
                    "ref": summary["html_ref"],
                }
            ],
            "updated_at": now,
        }
    )


def resume_workflow(args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    run = load_workflow(args.data_dir, args.workflow_id)
    if run["status"] == "completed":
        return run, True
    if (
        run["workflow_kind"] == "paper_recognition_batch"
        and reconcile_completed_batch_child(args.data_dir, run, args.now)
    ):
        return run, False
    if run["status"] == "waiting_for_agent" and (
        args.agent_output is not None or args.skip_optional_asset
    ):
        record_agent_task_resumed(run, args.now, args.agent_output)
    if args.stop:
        if run["workflow_kind"] != "agent_chat_review":
            raise ValidationError("--stop is only supported for agent_chat_review")
        outcomes = load_chat_outcomes(args.data_dir, run)
        original = get_mistake(args.data_dir, run["inputs"]["wrong_question_id"])
        weak_tag = (
            original.get("knowledge_tags", [{}])[0].get("tag", "")
            if original.get("knowledge_tags")
            else ""
        )
        reusable_asset = find_reusable_learning_asset(
            args.data_dir, run["inputs"]["wrong_question_id"]
        )
        summary = {
            "answered_count": len(outcomes),
            "correct_count": sum(
                1 for outcome in outcomes if outcome.get("is_correct")
            ),
            "stopped_early": True,
            "weak_topic": weak_tag,
            "outcomes": outcomes,
            "knowledge_module_confirmation_required": reusable_asset is None,
        }
        if reusable_asset is not None:
            summary["reusable_learning_asset"] = reusable_asset
        summary_ref = write_chat_summary(args.data_dir, run, summary)
        run.update(
            {
                "status": "completed",
                "current_step": None,
                "next_action": None,
                "completed_steps": [*run["completed_steps"], "stopped"],
                "artifacts": [
                    *run["artifacts"],
                    {
                        "kind": "review_summary",
                        "ref": summary_ref,
                    },
                ],
                "updated_at": args.now,
            }
        )
        return run, False
    if run["workflow_kind"] == "agent_chat_review":
        resume_agent_chat_review(args.data_dir, run, args)
        return run, False
    skip_explanation_asset = (
        args.skip_optional_asset
        and run["workflow_kind"] == "mistake_explanation"
        and run["current_step"] == "generate_xiaohei"
    )
    if args.skip_optional_asset and not skip_explanation_asset:
        raise ValidationError("--skip-optional-asset is not supported for the current step")
    if args.agent_output is None and not skip_explanation_asset:
        raise ValidationError("resume requires --agent-output for the current step")
    if args.agent_output is not None and not args.agent_output.is_file():
        raise ValidationError(f"agent output not found: {args.agent_output}")
    if run["workflow_kind"] == "paper_recognition":
        if run["current_step"] in {
            "source_classification",
            "native_vision",
            "source_route_review",
        }:
            resume_recognition(args.data_dir, run, args.agent_output, args.now)
        elif run["current_step"] == "returned_scan_extraction":
            resume_returned_scan(args.data_dir, run, args.agent_output, args.now)
        elif run["current_step"] == "returned_scan_review":
            start_returned_scan_grading(args.data_dir, run, args.agent_output, args.now)
        elif run["current_step"] in {
            "returned_scan_grading",
            "returned_scan_grading_review",
        }:
            resume_returned_scan_grading(args.data_dir, run, args.agent_output, args.now)
        else:
            raise ValidationError(f"unsupported recognition step: {run['current_step']}")
    elif run["workflow_kind"] == "paper_recognition_batch":
        resume_recognition_batch(
            args.data_dir,
            run,
            args.agent_output,
            args.now,
        )
    elif run["workflow_kind"] == "answer_grading":
        resume_answer_grading(args.data_dir, run, args.agent_output, args.now)
    elif run["workflow_kind"] == "mistake_explanation":
        resume_explanation(
            args.data_dir,
            run,
            args.agent_output,
            args.now,
            skip_optional_asset=skip_explanation_asset,
        )
    elif run["workflow_kind"] == "knowledge_courseware":
        resume_knowledge(args.data_dir, run, args.agent_output, args.now)
    elif run["workflow_kind"] == "correction_paper":
        resume_correction_paper(args.data_dir, run, args.agent_output, args.now)
    else:
        raise ValidationError(f"resume is not implemented for {run['workflow_kind']}")
    return run, False


def chat_submission_id(workflow_id: str, task_index: int) -> str:
    import hashlib

    suffix = hashlib.sha256(workflow_id.encode("utf-8")).hexdigest()[:12]
    return f"submission-agent-chat-{suffix}-{task_index + 1:04d}"


def start_chat_item_grading(
    data_dir: Path,
    run: dict[str, Any],
    student_answer: str,
    now: str,
    *,
    issue_agent_task: bool = True,
) -> None:
    plan = load_chat_review_plan(Path(run["inputs"]["review_plan_path"]))
    task_index = int(run["inputs"]["current_task_index"])
    task = plan["tasks"][task_index]
    submission_id = chat_submission_id(run["workflow_id"], task_index)
    item = {
        "submission_item_id": "item-0001",
        "target_kind": task["target_kind"],
        "subject": task["subject"],
        "answer_format": "text",
        "student_answer": student_answer,
        "answered_at": now,
    }
    if task["target_kind"] == "original_wrong_question":
        item["wrong_question_id"] = task["wrong_question_id"]
    else:
        item.update(
            {
                "linked_wrong_question_ids": task["linked_wrong_question_ids"],
                "question_snapshot": task["question"],
                "grading_ref": {
                    "artifact_kind": "agent_chat_review",
                    "workflow_id": run["workflow_id"],
                    "task_id": task["task_id"],
                    "context_ref": run["inputs"]["grading_context_ref"],
                },
            }
        )
    bundle = {
        "schema_version": "answer_submission_bundle.v1",
        "submission_id": submission_id,
        "submission_source": "agent_chat_review",
        "client_status": "submitted",
        "created_at": now,
        "submitted_at": now,
        "source_artifact": {
            "artifact_kind": "agent_chat_review",
            "workflow_id": run["workflow_id"],
        },
        "items": [item],
    }
    run_dir = workflow_path(data_dir, run["workflow_id"]).parent
    bundle_path = run_dir / f"{submission_id}.json"
    atomic_write_json(bundle_path, bundle)
    imported = import_submission(data_dir, bundle_path)
    run["inputs"]["pending_submission_id"] = submission_id
    next_grading_action = None
    status = "validating"
    if issue_agent_task:
        prompt_path = run_dir / f"{submission_id}-grading-prompt.md"
        build_grading_prompt(data_dir, submission_id, prompt_path)
        next_grading_action = next_action(
            "agent_task",
            prompt_path,
            [imported["submission_ref"]],
            "answer_grading_result.v1",
            (
                f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                f"--workflow-id {run['workflow_id']} --agent-output <grading.json> --json"
            ),
        )
        status = "waiting_for_agent"
    run.update(
        {
            "status": status,
            "current_step": "grading",
            "next_action": next_grading_action,
            "artifacts": [
                *run["artifacts"],
                {
                    "kind": "answer_submission",
                    "submission_id": submission_id,
                    "ref": imported["submission_ref"],
                },
            ],
            "updated_at": now,
        }
    )


def validate_chat_item_grading(path: Path, expected_task_id: str) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError("invalid Agent-chat item grading JSON") from exc
    if not isinstance(raw, dict) or raw.get("schema_version") != "agent_chat_item_grading.v1":
        raise ValidationError("Agent-chat item grading must use agent_chat_item_grading.v1")
    if raw.get("task_id") != expected_task_id:
        raise ValidationError("Agent-chat item grading task_id does not match current question")
    if not isinstance(raw.get("is_correct"), bool):
        raise ValidationError("Agent-chat item grading is_correct must be boolean")
    if not isinstance(raw.get("grading_notes"), str) or not raw["grading_notes"].strip():
        raise ValidationError("Agent-chat item grading requires grading_notes")
    confidence = raw.get("confidence")
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not 0 <= confidence <= 1
    ):
        raise ValidationError("Agent-chat item grading confidence must be between 0 and 1")
    if not isinstance(raw.get("needs_review"), bool):
        raise ValidationError("Agent-chat item grading needs_review must be boolean")
    return raw


def write_chat_grading_result(
    data_dir: Path,
    run: dict[str, Any],
    compact_grading: dict[str, Any],
    now: str,
) -> Path:
    submission_id = run["inputs"]["pending_submission_id"]
    path = (
        workflow_path(data_dir, run["workflow_id"]).parent
        / f"{submission_id}-grading.json"
    )
    atomic_write_json(
        path,
        {
            "schema_version": "answer_grading_result.v1",
            "submission_id": submission_id,
            "graded_at": now,
            "items": [
                {
                    "submission_item_id": "item-0001",
                    "is_correct": compact_grading["is_correct"],
                    "grading_notes": compact_grading["grading_notes"],
                    "confidence": float(compact_grading["confidence"]),
                    "needs_review": compact_grading["needs_review"],
                }
            ],
        },
    )
    return path


def grading_result_needs_review(path: Path) -> bool:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError("invalid answer grading result JSON") from exc
    items = raw.get("items") if isinstance(raw, dict) else None
    return isinstance(items, list) and any(
        isinstance(item, dict) and item.get("needs_review") is True
        for item in items
    )


def defer_chat_grading_review(
    data_dir: Path,
    run: dict[str, Any],
    grading_path: Path,
    now: str,
) -> None:
    task_index = int(run["inputs"]["current_task_index"])
    step = f"grade_task_{task_index + 1}_needs_review"
    completed_steps = list(run["completed_steps"])
    if step not in completed_steps:
        completed_steps.append(step)
    run.update(
        {
            "status": "waiting_for_user_review",
            "current_step": "grading_review",
            "next_action": {
                "kind": "user_review",
                "required_output_schema": "answer_grading_result.v1",
                "candidate_ref": str(grading_path),
                "resume_command": (
                    f"python3 skills/peter-zhou/scripts/workflow.py resume --data-dir {data_dir} "
                    f"--workflow-id {run['workflow_id']} "
                    "--agent-output <reviewed-grading.json> --json"
                ),
            },
            "completed_steps": completed_steps,
            "updated_at": now,
        }
    )


def finish_chat_item_grading(
    data_dir: Path,
    run: dict[str, Any],
    grading_path: Path,
    now: str,
) -> None:
    submission_id = run["inputs"]["pending_submission_id"]
    summary = apply_grading(data_dir, submission_id, grading_path)
    run["learning_access"] = refresh_learning_access_after_grading(
        data_dir, summary["grading_summary"], now
    )
    processed_path = data_dir / summary["processed_ref"]
    processed = json.loads(processed_path.read_text(encoding="utf-8"))
    grade = processed["grading_result"]["items"][0]
    task_index = int(run["inputs"]["current_task_index"])
    plan = load_chat_review_plan(Path(run["inputs"]["review_plan_path"]))
    task = plan["tasks"][task_index]
    score_changes = summary["grading_summary"]["items"][0]["mastery_changes"]
    outcomes = load_chat_outcomes(data_dir, run)
    outcomes.append(
        {
            "task_index": task_index,
            "submission_id": submission_id,
            "is_correct": grade["is_correct"],
            "grading_notes": grade["grading_notes"],
            "mastery_changes": score_changes,
        }
    )
    write_chat_outcomes(data_dir, run, outcomes)
    run["inputs"]["current_task_index"] = task_index + 1
    run["inputs"].pop("pending_submission_id", None)
    feedback = {
        "received_answer": processed["submission"]["items"][0]["student_answer"],
        "is_correct": grade["is_correct"],
        "grading_notes": grade["grading_notes"],
        "mastery_changes": score_changes,
    }
    grading_context_path = run["inputs"].get("grading_context_path")
    if not isinstance(grading_context_path, str):
        grading_context_path = str(data_dir / run["inputs"]["grading_context_ref"])
    if task_index + 1 < len(plan["tasks"]):
        run.update(
            {
                "status": "waiting_for_user_review",
                "current_step": "user_answer",
                "next_action": question_action(
                    plan["tasks"][task_index + 1],
                    task_index + 1,
                    len(plan["tasks"]),
                    previous_feedback=feedback,
                    agent_context_ref=grading_context_path,
                ),
                "completed_steps": [*run["completed_steps"], f"grade_task_{task_index + 1}"],
                "updated_at": now,
            }
        )
        return
    original = get_mistake(data_dir, run["inputs"]["wrong_question_id"])
    weak_tag = ""
    if original.get("knowledge_tags"):
        weak_tag = original["knowledge_tags"][0].get("tag", "")
    reusable_asset = find_reusable_learning_asset(
        data_dir, run["inputs"]["wrong_question_id"]
    )
    summary = {
        "answered_count": len(outcomes),
        "correct_count": sum(1 for outcome in outcomes if outcome["is_correct"]),
        "weak_topic": weak_tag,
        "outcomes": outcomes,
        "knowledge_module_confirmation_required": reusable_asset is None,
    }
    if reusable_asset is not None:
        summary["reusable_learning_asset"] = reusable_asset
    summary_ref = write_chat_summary(data_dir, run, summary)
    run.update(
        {
            "status": "completed",
            "current_step": None,
            "next_action": None,
            "completed_steps": [*run["completed_steps"], "complete_review"],
            "artifacts": [
                *run["artifacts"],
                {
                    "kind": "review_summary",
                    "ref": summary_ref,
                },
            ],
            "updated_at": now,
        }
    )


def chat_outcomes_path(data_dir: Path, run: dict[str, Any]) -> Path:
    return workflow_path(data_dir, run["workflow_id"]).parent / "agent-chat-outcomes.json"


def load_chat_outcomes(data_dir: Path, run: dict[str, Any]) -> list[dict[str, Any]]:
    path = chat_outcomes_path(data_dir, run)
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    outcomes = raw.get("outcomes") if isinstance(raw, dict) else None
    if not isinstance(outcomes, list):
        raise ValidationError("invalid Agent-chat outcomes artifact")
    return outcomes


def write_chat_outcomes(
    data_dir: Path,
    run: dict[str, Any],
    outcomes: list[dict[str, Any]],
) -> str:
    path = chat_outcomes_path(data_dir, run)
    atomic_write_json(
        path,
        {
            "schema_version": "agent_chat_outcomes.v1",
            "workflow_id": run["workflow_id"],
            "outcomes": outcomes,
        },
    )
    return str(path.relative_to(data_dir))


def write_chat_summary(
    data_dir: Path,
    run: dict[str, Any],
    summary: dict[str, Any],
) -> str:
    path = workflow_path(data_dir, run["workflow_id"]).parent / "agent-chat-summary.json"
    atomic_write_json(
        path,
        {
            "schema_version": "agent_chat_review_summary.v1",
            "workflow_id": run["workflow_id"],
            **summary,
        },
    )
    return str(path.relative_to(data_dir))


def find_reusable_learning_asset(
    data_dir: Path, wrong_question_id: str
) -> dict[str, str] | None:
    for path in sorted(data_dir.glob("knowledge-modules/*/*/courseware-metadata.json")):
        try:
            metadata = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        html_ref = metadata.get("html_ref")
        if (
            metadata.get("status") == "rendered_and_validated"
            and wrong_question_id in metadata.get("linked_wrong_question_ids", [])
            and isinstance(html_ref, str)
            and (data_dir / html_ref).is_file()
        ):
            return {
                "kind": "knowledge_courseware",
                "title": str(metadata.get("system_topic", "")),
                "ref": html_ref,
            }
    subject = wrong_question_id.split("-", 1)[0]
    for artifact in load_store(data_dir / "explanations" / f"{subject}.json"):
        html_ref = artifact.get("html_ref")
        if (
            artifact.get("wrong_question_id") == wrong_question_id
            and isinstance(html_ref, str)
            and (data_dir / html_ref).is_file()
        ):
            return {
                "kind": "mistake_explanation",
                "title": str(artifact.get("summary", "错题详解")),
                "ref": html_ref,
            }
    return None


def resume_agent_chat_review(
    data_dir: Path, run: dict[str, Any], args: argparse.Namespace
) -> None:
    if run["current_step"] == "generate_transfer":
        if args.agent_output is None or not args.agent_output.is_file():
            raise ValidationError("transfer generation requires --agent-output")
        run_dir = workflow_path(data_dir, run["workflow_id"]).parent
        refs = build_chat_review_plan(
            data_dir,
            run["workflow_id"],
            get_mistake(data_dir, run["inputs"]["wrong_question_id"]),
            args.agent_output,
            run_dir,
        )
        run["inputs"]["review_plan_path"] = refs["plan_path"]
        run["inputs"]["grading_context_path"] = refs["grading_context_path"]
        run["inputs"]["grading_context_ref"] = refs["grading_context_ref"]
        plan = load_chat_review_plan(Path(refs["plan_path"]))
        run.update(
            {
                "status": "waiting_for_user_review",
                "current_step": "user_answer",
                "next_action": question_action(
                    plan["tasks"][0],
                    0,
                    len(plan["tasks"]),
                    agent_context_ref=refs["grading_context_path"],
                ),
                "completed_steps": [*run["completed_steps"], "generate_transfer", "build_plan"],
                "updated_at": args.now,
            }
        )
        return
    if run["current_step"] == "user_answer":
        if args.student_answer is None:
            raise ValidationError("current review question requires --student-answer")
        if args.agent_output is not None:
            if not args.agent_output.is_file():
                raise ValidationError(f"agent output not found: {args.agent_output}")
            plan = load_chat_review_plan(Path(run["inputs"]["review_plan_path"]))
            task_index = int(run["inputs"]["current_task_index"])
            compact = validate_chat_item_grading(
                args.agent_output,
                plan["tasks"][task_index]["task_id"],
            )
            record_inline_agent_task(
                run,
                step="grading",
                at=args.now,
                prompt_path=run["inputs"].get("grading_context_path"),
            )
            start_chat_item_grading(
                data_dir,
                run,
                args.student_answer,
                args.now,
                issue_agent_task=False,
            )
            grading_path = write_chat_grading_result(data_dir, run, compact, args.now)
            if compact["needs_review"]:
                defer_chat_grading_review(
                    data_dir,
                    run,
                    grading_path,
                    args.now,
                )
            else:
                finish_chat_item_grading(data_dir, run, grading_path, args.now)
            return
        start_chat_item_grading(data_dir, run, args.student_answer, args.now)
        return
    if run["current_step"] == "grading":
        if args.agent_output is None or not args.agent_output.is_file():
            raise ValidationError("grading requires --agent-output")
        if grading_result_needs_review(args.agent_output):
            defer_chat_grading_review(
                data_dir,
                run,
                args.agent_output,
                args.now,
            )
        else:
            finish_chat_item_grading(data_dir, run, args.agent_output, args.now)
        return
    if run["current_step"] == "grading_review":
        if args.agent_output is None or not args.agent_output.is_file():
            raise ValidationError("grading review requires --agent-output")
        if grading_result_needs_review(args.agent_output):
            raise ValidationError("reviewed grading still requires review")
        finish_chat_item_grading(data_dir, run, args.agent_output, args.now)
        return
    raise ValidationError(f"unsupported Agent-chat review step: {run['current_step']}")


def list_envelope(data_dir: Path) -> dict[str, Any]:
    runs = list_workflows(data_dir)
    return {
        "schema_version": WORKFLOW_RESULT_SCHEMA,
        "workflow_id": "workflow-list-000000000000",
        "workflow_kind": "workflow_list",
        "status": "completed",
        "completed_steps": ["list"],
        "current_step": None,
        "next_action": None,
        "artifacts": [],
        "warnings": [],
        "error": None,
        "reused": False,
        "runs": [
            {
                "workflow_id": run["workflow_id"],
                "workflow_kind": run["workflow_kind"],
                "status": run["status"],
                "current_step": run.get("current_step"),
                "updated_at": run.get("updated_at", ""),
            }
            for run in runs
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run resumable Peter Zhou workflows.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    start = subparsers.add_parser("start")
    start.add_argument("--data-dir", required=True, type=Path)
    start.add_argument("--kind", required=True)
    start.add_argument("--source-manifest", action="append", default=[], type=Path)
    start.add_argument("--submission-file", type=Path)
    start.add_argument("--wrong-question-id", action="append", default=[])
    start.add_argument("--subject")
    start.add_argument("--system-topic")
    start.add_argument("--tag", action="append", default=[])
    start.add_argument("--knowledge-selection", type=Path)
    start.add_argument("--knowledge-practice", type=Path)
    start.add_argument("--candidate", type=Path)
    start.add_argument("--max-wrong", type=int, default=10)
    start.add_argument("--agent-model-identity")
    start.add_argument("--now", default="")
    start.add_argument("--refresh", action="store_true")
    start.add_argument("--json", action="store_true")

    resume = subparsers.add_parser("resume")
    resume.add_argument("--data-dir", required=True, type=Path)
    resume.add_argument("--workflow-id", required=True)
    resume.add_argument("--agent-output", type=Path)
    resume.add_argument("--student-answer")
    resume.add_argument("--stop", action="store_true")
    resume.add_argument("--skip-optional-asset", action="store_true")
    resume.add_argument("--now", default="")
    resume.add_argument("--json", action="store_true")

    status = subparsers.add_parser("status")
    status.add_argument("--data-dir", required=True, type=Path)
    status.add_argument("--workflow-id", required=True)
    status.add_argument("--json", action="store_true")

    list_parser = subparsers.add_parser("list")
    list_parser.add_argument("--data-dir", required=True, type=Path)
    list_parser.add_argument("--json", action="store_true")

    metrics = subparsers.add_parser("metrics")
    metrics.add_argument("--data-dir", required=True, type=Path)
    metrics.add_argument("--json", action="store_true")
    return parser


def resolved_now(value: str) -> str:
    return value or datetime.now().astimezone().isoformat(timespec="seconds")


def main() -> int:
    args = build_parser().parse_args()
    if hasattr(args, "now"):
        args.now = resolved_now(args.now)
    started_at = getattr(args, "now", resolved_now(""))
    started_clock = time.perf_counter()
    try:
        if args.command == "start":
            run, reused = start_workflow(args)
            if not reused:
                record_cache_event(
                    run,
                    cache="workflow_fingerprint",
                    outcome="miss",
                    at=args.now,
                )
            record_boundary_issued(run, args.now)
            record_script_call(
                run,
                operation="start",
                started_at=started_at,
                duration_ms=int((time.perf_counter() - started_clock) * 1000),
                reused=reused,
            )
            save_workflow(args.data_dir, run)
            payload = result_envelope(run, reused=reused)
        elif args.command == "resume":
            run, reused = resume_workflow(args)
            record_boundary_issued(run, args.now)
            record_script_call(
                run,
                operation="resume",
                started_at=started_at,
                duration_ms=int((time.perf_counter() - started_clock) * 1000),
                reused=reused,
            )
            save_workflow(args.data_dir, run)
            payload = result_envelope(run, reused=reused)
        elif args.command == "status":
            payload = result_envelope(load_workflow(args.data_dir, args.workflow_id))
        elif args.command == "list":
            payload = list_envelope(args.data_dir)
        elif args.command == "metrics":
            payload = aggregate_workflow_metrics(list_workflows(args.data_dir))
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        error = {
            "schema_version": WORKFLOW_RESULT_SCHEMA,
            "workflow_id": getattr(args, "workflow_id", "") or "",
            "workflow_kind": getattr(args, "kind", "") or "",
            "status": "failed",
            "completed_steps": [],
            "current_step": None,
            "next_action": None,
            "artifacts": [],
            "warnings": [],
            "error": {"code": "validation_error", "message": str(exc), "retryable": False},
            "reused": False,
        }
        if getattr(args, "json", False):
            print(json.dumps(error, ensure_ascii=False))
        else:
            print(f"workflow: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
