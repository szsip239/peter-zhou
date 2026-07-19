#!/usr/bin/env python3
"""Create and update the local Peter Zhou LearningProfile."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from json_store import atomic_write_json
from validate_record import ValidationError, load_json, validate_learning_profile


PROFILE_REF = "learning-profile.json"
PROFILE_ID = "local-learning-profile"


INTERVIEW_PROMPT = {
    "profile_id": PROFILE_ID,
    "purpose": "first_use_learning_profile",
    "questions": [
        {
            "field": "learner_alias",
            "question": "我以后怎么称呼你或这位学生？可以留空。",
            "required": False,
        },
        {
            "field": "grade_level",
            "question": "目前年级/学段是什么？例如八年级、初三、高一。",
            "required": True,
        },
        {
            "field": "current_term",
            "question": "现在是哪个学期或复习阶段？不知道可以留空。",
            "required": False,
        },
        {
            "field": "subjects",
            "question": "主要关注哪些学科？例如 math, english, physics。",
            "required": True,
        },
        {
            "field": "explanation_style",
            "question": "讲解偏好是什么？例如先讲本质、步骤更细、少废话、图示多一些。",
            "required": True,
        },
        {
            "field": "difficulty_preference",
            "question": "练习难度偏好是什么？例如 easier、balanced、harder。",
            "required": False,
        },
        {
            "field": "goals_or_weak_subjects",
            "question": "近期目标或薄弱学科/知识点有哪些？可以列 1-3 个。",
            "required": False,
        },
    ],
    "candidate_shape": {
        "learner_alias": "optional string",
        "grade_level": "required string",
        "current_term": "optional string",
        "exam_region": "optional string",
        "subjects": ["math", "english"],
        "learning_preferences": {
            "explanation_style": "required string",
            "difficulty_preference": "balanced",
            "video_recommendations": False,
        },
        "goals": ["optional goal"],
        "weak_subjects": ["optional subject"],
    },
}


def profile_path(data_dir: Path) -> Path:
    return data_dir / PROFILE_REF


def empty_profile() -> dict[str, Any]:
    return {
        "profile_id": PROFILE_ID,
        "learner_alias": "",
        "grade_level": "",
        "current_term": "",
        "exam_region": "",
        "subjects": [],
        "learning_preferences": {
            "explanation_style": "",
            "difficulty_preference": "balanced",
            "video_recommendations": False,
        },
        "goals": [],
        "weak_subjects": [],
        "updated_at": "",
    }


def require_object(raw: Any, label: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValidationError(f"{label} must be a JSON object")
    return raw


def optional_string(candidate: dict[str, Any], field: str) -> str | None:
    if field not in candidate:
        return None
    value = candidate[field]
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string")
    return value


def optional_string_list(candidate: dict[str, Any], field: str) -> list[str] | None:
    if field not in candidate:
        return None
    value = candidate[field]
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValidationError(f"{field} must be a list of strings")
    return value


def optional_bool(candidate: dict[str, Any], field: str) -> bool | None:
    if field not in candidate:
        return None
    value = candidate[field]
    if not isinstance(value, bool):
        raise ValidationError(f"{field} must be a boolean")
    return value


def load_existing_profile(data_dir: Path) -> dict[str, Any]:
    path = profile_path(data_dir)
    if not path.exists():
        return empty_profile()
    profile = require_object(load_json(path), "LearningProfile")
    validate_learning_profile(profile)
    merged = empty_profile()
    merged.update(profile)
    merged["learning_preferences"] = {
        **empty_profile()["learning_preferences"],
        **profile.get("learning_preferences", {}),
    }
    return merged


def merge_candidate(existing: dict[str, Any], candidate: dict[str, Any], now: str) -> dict[str, Any]:
    if "student_id" in candidate:
        raise ValidationError("student_id is not used in the single-user local profile")
    if "profile_id" in candidate and candidate["profile_id"] != PROFILE_ID:
        raise ValidationError(f"profile_id must be {PROFILE_ID}")

    updated = dict(existing)
    updated["profile_id"] = PROFILE_ID
    for field in ["learner_alias", "grade_level", "current_term", "exam_region"]:
        value = optional_string(candidate, field)
        if value is not None:
            updated[field] = value

    for field in ["subjects", "goals", "weak_subjects"]:
        value = optional_string_list(candidate, field)
        if value is not None:
            updated[field] = value

    preferences = dict(updated.get("learning_preferences", {}))
    candidate_preferences = candidate.get("learning_preferences")
    if candidate_preferences is not None:
        require_object(candidate_preferences, "learning_preferences")
        explanation_style = optional_string(candidate_preferences, "explanation_style")
        if explanation_style is not None:
            preferences["explanation_style"] = explanation_style
        difficulty = optional_string(candidate_preferences, "difficulty_preference")
        if difficulty is not None:
            preferences["difficulty_preference"] = difficulty
        video = optional_bool(candidate_preferences, "video_recommendations")
        if video is not None:
            preferences["video_recommendations"] = video
    updated["learning_preferences"] = preferences
    updated["updated_at"] = now
    validate_learning_profile(updated)
    return updated


def upsert_profile(data_dir: Path, candidate_path: Path, now: str) -> dict[str, Any]:
    candidate = require_object(load_json(candidate_path), "profile candidate")
    existing = load_existing_profile(data_dir)
    profile = merge_candidate(existing, candidate, now)
    destination = profile_path(data_dir)
    atomic_write_json(destination, profile)
    return {
        "profile_id": profile["profile_id"],
        "profile_ref": PROFILE_REF,
        "updated_at": profile["updated_at"],
        "subjects": profile["subjects"],
    }


def show_profile(data_dir: Path) -> dict[str, Any]:
    path = profile_path(data_dir)
    if not path.exists():
        return {"exists": False, "profile_ref": PROFILE_REF}
    profile = require_object(load_json(path), "LearningProfile")
    validate_learning_profile(profile)
    return {"exists": True, "profile_ref": PROFILE_REF, "profile": profile}


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage Peter Zhou local LearningProfile.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    prompt = subparsers.add_parser("interview-prompt", help="print the first-use interview prompt")
    prompt.add_argument("--json", action="store_true")

    upsert = subparsers.add_parser("upsert", help="create or update the local LearningProfile")
    upsert.add_argument("--data-dir", required=True, type=Path)
    upsert.add_argument("--candidate", required=True, type=Path)
    upsert.add_argument("--now", required=True)
    upsert.add_argument("--json", action="store_true")

    show = subparsers.add_parser("show", help="show the current local LearningProfile")
    show.add_argument("--data-dir", required=True, type=Path)
    show.add_argument("--json", action="store_true")

    args = parser.parse_args()

    try:
        if args.command == "interview-prompt":
            summary = INTERVIEW_PROMPT
        elif args.command == "upsert":
            summary = upsert_profile(args.data_dir, args.candidate, args.now)
        elif args.command == "show":
            summary = show_profile(args.data_dir)
        else:
            raise ValidationError(f"unsupported command: {args.command}")
    except ValidationError as exc:
        print(f"learning-profile: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
