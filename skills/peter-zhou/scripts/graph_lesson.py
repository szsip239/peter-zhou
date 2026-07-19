#!/usr/bin/env python3
"""Build a source-traceable lesson blueprint from a selected knowledge graph."""

from __future__ import annotations

from typing import Any


BLUEPRINT_SCHEMA = "graph_lesson_blueprint.v1"
TEACHING_DRAFT_SCHEMA = "graph_teaching_draft.v1"


class GraphLessonError(ValueError):
    pass


def require_text(payload: dict[str, Any], key: str, label: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise GraphLessonError(f"{label}.{key} must be a non-empty string")
    return value.strip()


def require_text_list(payload: dict[str, Any], key: str, label: str) -> list[str]:
    value = payload.get(key)
    if not isinstance(value, list) or not value or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise GraphLessonError(f"{label}.{key} must be a non-empty string list")
    return [item.strip() for item in value]


def validate_animation_spec(spec: Any, label: str) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise GraphLessonError(f"{label}.animation_spec must be an object")
    require_text(spec, "animation_id", f"{label}.animation_spec")
    require_text(spec, "goal", f"{label}.animation_spec")
    require_text(spec, "visual_kind", f"{label}.animation_spec")
    if spec.get("autoplay") is not False:
        raise GraphLessonError(f"{label}.animation_spec.autoplay must be false")
    steps = spec.get("steps")
    if not isinstance(steps, list) or not 3 <= len(steps) <= 6:
        raise GraphLessonError(f"{label}.animation_spec.steps must contain 3 to 6 steps")
    step_ids: set[str] = set()
    for index, step in enumerate(steps):
        step_label = f"{label}.animation_spec.steps[{index}]"
        if not isinstance(step, dict):
            raise GraphLessonError(f"{step_label} must be an object")
        step_id = require_text(step, "step_id", step_label)
        if step_id in step_ids:
            raise GraphLessonError(f"duplicate animation step id: {step_id}")
        step_ids.add(step_id)
        require_text(step, "formula", step_label)
        require_text(step, "caption", step_label)
        for field in ("visible_parts", "highlight_parts"):
            value = step.get(field)
            if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
                raise GraphLessonError(f"{step_label}.{field} must be a string list")
    return spec


def build_graph_lesson_blueprint(
    selection: dict[str, Any],
    practice: dict[str, Any],
    teaching_draft: dict[str, Any],
    linked_wrong_question_ids: list[str],
) -> dict[str, Any]:
    if selection.get("schema_version") != "knowledge_subgraph_selection.v1":
        raise GraphLessonError("knowledge selection must use knowledge_subgraph_selection.v1")
    if practice.get("schema_version") != "knowledge_practice_selection.v1":
        raise GraphLessonError("knowledge practice must use knowledge_practice_selection.v1")
    if teaching_draft.get("schema_version") != TEACHING_DRAFT_SCHEMA:
        raise GraphLessonError(f"teaching draft must use {TEACHING_DRAFT_SCHEMA}")
    for field in ("topic_id", "graph_version"):
        if teaching_draft.get(field) != selection.get(field):
            raise GraphLessonError(f"teaching draft {field} must match knowledge selection")
    if teaching_draft.get("generated_by") != "agent-native-model":
        raise GraphLessonError("teaching draft generated_by must be agent-native-model")

    selected_node_ids = set(require_text_list(selection, "selected_node_ids", "knowledge selection"))
    learning_units = selection.get("learning_units")
    if not isinstance(learning_units, list) or not learning_units:
        raise GraphLessonError("knowledge selection must contain learning_units")
    requested_unit_id = require_text(teaching_draft, "learning_unit_id", "teaching draft")
    active_unit = next(
        (
            unit
            for unit in learning_units
            if isinstance(unit, dict) and unit.get("unit_id") == requested_unit_id
        ),
        None,
    )
    if active_unit is None:
        raise GraphLessonError(f"teaching draft learning unit is not selected: {requested_unit_id}")
    active_target_ids = set(require_text_list(active_unit, "target_node_ids", "active learning unit"))

    entry = teaching_draft.get("entry")
    if not isinstance(entry, dict):
        raise GraphLessonError("teaching draft entry must be an object")
    for field in ("title", "big_question", "diagnostic_question", "diagnostic_hint"):
        require_text(entry, field, "teaching draft entry")

    draft_cards = teaching_draft.get("mechanism_cards")
    if not isinstance(draft_cards, list) or len(draft_cards) != 3:
        raise GraphLessonError("teaching draft must contain exactly three mechanism_cards")
    mechanism_cards: list[dict[str, Any]] = []
    card_ids: set[str] = set()
    for index, card in enumerate(draft_cards):
        label = f"teaching draft mechanism_cards[{index}]"
        if not isinstance(card, dict):
            raise GraphLessonError(f"{label} must be an object")
        card_id = require_text(card, "card_id", label)
        if card_id in card_ids:
            raise GraphLessonError(f"duplicate teaching card id: {card_id}")
        card_ids.add(card_id)
        source_node_ids = set(require_text_list(card, "source_node_ids", label))
        if not source_node_ids.issubset(selected_node_ids):
            raise GraphLessonError(f"{label} references nodes outside the selected graph")
        if not source_node_ids.intersection(active_target_ids):
            raise GraphLessonError(f"{label} is not grounded in the active learning unit")
        for field in (
            "title",
            "core_sentence",
            "explanation",
            "analogy",
            "worked_example",
            "misconception",
            "check",
        ):
            require_text(card, field, label)
        animation_spec = validate_animation_spec(card.get("animation_spec"), label)
        mechanism_cards.append(
            {
                **card,
                "role": "mechanism",
                "source_node_ids": sorted(source_node_ids),
                "animation_spec": animation_spec,
                "provenance": {
                    "knowledge": "selected_graph_nodes",
                    "teaching_translation": "current_agent_model",
                },
            }
        )

    student_tasks = practice.get("student_tasks")
    if not isinstance(student_tasks, list) or len(student_tasks) != 3:
        raise GraphLessonError("knowledge practice must contain exactly three student tasks")
    if any("expected_answer" in task or "answer" in task for task in student_tasks if isinstance(task, dict)):
        raise GraphLessonError("student practice tasks must not expose answers")

    summary = teaching_draft.get("summary")
    if not isinstance(summary, dict):
        raise GraphLessonError("teaching draft summary must be an object")
    require_text(summary, "title", "teaching draft summary")
    require_text_list(summary, "checklist", "teaching draft summary")
    require_text(summary, "final_sentence", "teaching draft summary")

    source_policy = {
        "factual_claim_rule": "Every knowledge claim must reference selected graph nodes or a verified exercise.",
        "target_shares": {
            "graph_and_verified_exercises": 0.55,
            "current_model_teaching_translation": 0.25,
            "student_mistake_evidence": 0.15,
            "fixed_template_copy": 0.05,
        },
        "legacy_frozen_agent_prose_max": 0.05,
    }
    cards = [
        {
            **entry,
            "card_id": "entry",
            "role": "entry",
            "source_node_ids": sorted(active_target_ids),
            "linked_wrong_question_ids": sorted(set(linked_wrong_question_ids)),
        },
        *mechanism_cards,
        {
            "card_id": "practice",
            "role": "practice",
            "student_tasks": student_tasks,
            "source_exercise_refs": [str(task.get("source_exercise_ref", "")) for task in student_tasks],
        },
        {
            **summary,
            "card_id": "summary",
            "role": "summary",
            "source_node_ids": sorted(active_target_ids),
        },
    ]
    return {
        "schema_version": BLUEPRINT_SCHEMA,
        "topic_id": selection["topic_id"],
        "graph_version": selection["graph_version"],
        "active_learning_unit": active_unit,
        "available_learning_units": learning_units,
        "content_source_policy": source_policy,
        "generated_by": teaching_draft["generated_by"],
        "cards": cards,
    }
