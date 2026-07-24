#!/usr/bin/env python3
"""Audit and build Peter Zhou's packaged knowledge graph assets."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from json_store import atomic_write_json, atomic_write_text


SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
SOURCE_DIR = SKILL_ROOT / "references" / "knowledge-graph-source"
SOURCE_MANIFEST = SOURCE_DIR / "manifest.json"
PACKAGED_GRAPH_DIR = SKILL_ROOT / "references" / "knowledge-graph" / "math-junior-high"
OVERLAY_DIR = SKILL_ROOT / "references" / "knowledge-graph" / "overlays"
MANIFEST_SCHEMA = "knowledge_graph_source_manifest.v1"
GRAPH_SCHEMA = "knowledge_graph.v1"
EXERCISE_POOL_SCHEMA = "knowledge_exercise_pool.v1"
SEED_MANIFEST_SCHEMA = "knowledge_graph_seed_manifest.v1"
TOPIC_OVERLAY_SCHEMA = "knowledge_topic_overlay.v1"
TOPIC_SLICE_SCHEMA = "knowledge_topic_slice.v1"
EXERCISE_VERIFICATION_SCHEMA = "knowledge_exercise_verification_set.v1"
PACKAGED_TOPIC_ORIGIN = "packaged_reviewed"
AGENT_TOPIC_ORIGIN = "agent_generated"
AGENT_TOPIC_STATUS = "agent_verified"
GRAPH_VERSION = "k12-6c629a5-pz-normalizer-v1"
JUNIOR_HIGH_BOOKS = {
    "math_7a_rjb": "七年级上",
    "math_7b_rjb": "七年级下",
    "math_8a_rjb": "八年级上",
    "math_8b_rjb": "八年级下",
    "math_9a_rjb": "九年级上",
    "math_9b_rjb": "九年级下",
}


class KnowledgeGraphError(ValueError):
    """Raised when a packaged knowledge-graph contract is invalid."""


def require_string(record: dict[str, Any], field: str, context: str) -> str:
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise KnowledgeGraphError(f"{context}.{field} must be a non-empty string")
    return value


def load_source_manifest() -> dict[str, Any]:
    if not SOURCE_MANIFEST.exists():
        raise KnowledgeGraphError(f"missing knowledge graph source manifest: {SOURCE_MANIFEST}")
    try:
        manifest = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise KnowledgeGraphError(f"invalid knowledge graph source manifest JSON: {exc}") from exc
    if not isinstance(manifest, dict):
        raise KnowledgeGraphError("knowledge graph source manifest must be an object")
    if manifest.get("schema_version") != MANIFEST_SCHEMA:
        raise KnowledgeGraphError(f"source manifest schema_version must be {MANIFEST_SCHEMA}")
    return manifest


def safe_asset_path(relative: str) -> Path:
    relative_path = Path(relative)
    if relative_path.is_absolute() or ".." in relative_path.parts:
        raise KnowledgeGraphError(f"source asset path must stay inside source directory: {relative}")
    path = (SOURCE_DIR / relative_path).resolve()
    if SOURCE_DIR.resolve() not in path.parents:
        raise KnowledgeGraphError(f"source asset path escapes source directory: {relative}")
    return path


def audit_source_assets() -> dict[str, Any]:
    manifest = load_source_manifest()
    raw_sources = manifest.get("sources")
    raw_assets = manifest.get("assets")
    if not isinstance(raw_sources, list) or not raw_sources:
        raise KnowledgeGraphError("source manifest sources must be a non-empty list")
    if not isinstance(raw_assets, list) or not raw_assets:
        raise KnowledgeGraphError("source manifest assets must be a non-empty list")

    sources: list[dict[str, Any]] = []
    source_names: set[str] = set()
    licenses: set[str] = set()
    for index, source in enumerate(raw_sources):
        if not isinstance(source, dict):
            raise KnowledgeGraphError(f"sources[{index}] must be an object")
        source_name = require_string(source, "source", f"sources[{index}]")
        if source_name in source_names:
            raise KnowledgeGraphError(f"duplicate source: {source_name}")
        source_names.add(source_name)
        require_string(source, "upstream_root", f"sources[{index}]")
        require_string(source, "revision", f"sources[{index}]")
        source_licenses = source.get("licenses")
        if not isinstance(source_licenses, list) or not source_licenses or any(
            not isinstance(item, str) or not item.strip() for item in source_licenses
        ):
            raise KnowledgeGraphError(f"sources[{index}].licenses must be a non-empty string list")
        licenses.update(source_licenses)
        sources.append(source)

    assets: list[dict[str, str]] = []
    asset_paths: list[str] = []
    for index, asset in enumerate(raw_assets):
        if not isinstance(asset, dict):
            raise KnowledgeGraphError(f"assets[{index}] must be an object")
        context = f"assets[{index}]"
        source_name = require_string(asset, "source", context)
        if source_name not in source_names:
            raise KnowledgeGraphError(f"{context}.source references an unknown source")
        relative = require_string(asset, "path", context)
        upstream_path = require_string(asset, "upstream_path", context)
        role = require_string(asset, "role", context)
        copy_mode = require_string(asset, "copy_mode", context)
        expected_hash = require_string(asset, "sha256", context)
        if copy_mode != "verbatim":
            raise KnowledgeGraphError(f"source asset must use copy_mode=verbatim: {relative}")
        if len(expected_hash) != 64 or any(ch not in "0123456789abcdef" for ch in expected_hash):
            raise KnowledgeGraphError(f"source asset sha256 must be lowercase hex: {relative}")
        path = safe_asset_path(relative)
        if not path.is_file():
            raise KnowledgeGraphError(f"missing knowledge graph source asset: {relative}")
        actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual_hash != expected_hash:
            raise KnowledgeGraphError(
                f"knowledge graph source asset hash mismatch: {relative} "
                f"expected={expected_hash} actual={actual_hash}"
            )
        asset_paths.append(relative)
        assets.append(
            {
                "source": source_name,
                "path": relative,
                "upstream_path": upstream_path,
                "role": role,
                "copy_mode": copy_mode,
                "sha256": actual_hash,
            }
        )

    duplicates = sorted(path for path, count in Counter(asset_paths).items() if count > 1)
    if duplicates:
        raise KnowledgeGraphError(f"duplicate source asset paths: {', '.join(duplicates)}")

    return {
        "ok": True,
        "schema_version": MANIFEST_SCHEMA,
        "manifest_path": str(SOURCE_MANIFEST),
        "sources": sources,
        "assets": assets,
        "asset_count": len(assets),
        "licenses": sorted(licenses),
        "passed_checks": [
            "manifest_schema",
            "source_identity",
            "license_declarations",
            "path_containment",
            "verbatim_copy_mode",
            "sha256_integrity",
        ],
    }


def load_json_asset(relative: str) -> dict[str, Any]:
    path = safe_asset_path(relative)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise KnowledgeGraphError(f"invalid source JSON {relative}: {exc}") from exc
    if not isinstance(payload, dict):
        raise KnowledgeGraphError(f"source JSON must be an object: {relative}")
    return payload


def source_book_prefix(source_id: str) -> str | None:
    for prefix in JUNIOR_HIGH_BOOKS:
        if source_id == prefix or source_id.startswith(f"{prefix}_"):
            return prefix
    return None


def canonical_source_id(source_id: str) -> str:
    return f"k12.{source_id}"


def stable_edge_id(source_id: str, relation: str, target_id: str) -> str:
    digest = hashlib.sha256(f"{source_id}|{relation}|{target_id}".encode("utf-8")).hexdigest()[:16]
    return f"k12.edge.{digest}"


def normalized_k12_graph(raw_graph: dict[str, Any]) -> tuple[dict[str, Any], dict[str, list[str]]]:
    raw_nodes = raw_graph.get("nodes")
    raw_edges = raw_graph.get("edges")
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise KnowledgeGraphError("K12 math graph must contain nodes and edges lists")

    kept_raw_nodes: dict[str, dict[str, Any]] = {}
    textbook_refs: dict[str, list[dict[str, str]]] = defaultdict(list)
    for raw in raw_nodes:
        if not isinstance(raw, dict):
            continue
        source_id = str(raw.get("id", ""))
        if source_book_prefix(source_id) and raw.get("label") in {"Concept", "Skill"}:
            kept_raw_nodes[source_id] = raw

    for edge in raw_edges:
        if not isinstance(edge, dict) or edge.get("type") != "appears_in":
            continue
        source_id = str(edge.get("source", ""))
        if source_id not in kept_raw_nodes:
            continue
        target_id = str(edge.get("target", ""))
        target_name = str(edge.get("target_name", ""))
        ref = {"source_id": target_id, "name": target_name}
        if ref not in textbook_refs[source_id]:
            textbook_refs[source_id].append(ref)

    nodes: list[dict[str, Any]] = []
    name_index: dict[str, list[str]] = defaultdict(list)
    for source_id, raw in kept_raw_nodes.items():
        properties = raw.get("properties") if isinstance(raw.get("properties"), dict) else {}
        kind = str(raw["label"]).lower()
        name = str(raw.get("name", "")).strip()
        description = str(properties.get("definition") or properties.get("description") or "").strip()
        book_prefix = source_book_prefix(source_id)
        node_id = canonical_source_id(source_id)
        aliases = properties.get("aliases") if isinstance(properties.get("aliases"), list) else []
        examples = properties.get("examples") if isinstance(properties.get("examples"), list) else []
        nodes.append(
            {
                "node_id": node_id,
                "subject": "math",
                "stage": "junior_high",
                "grade": JUNIOR_HIGH_BOOKS[str(book_prefix)],
                "kind": kind,
                "canonical_name": name,
                "aliases": [str(item) for item in aliases if str(item).strip()],
                "description": description,
                "first_principle": "",
                "formula": str(properties.get("formula") or ""),
                "examples": [str(item) for item in examples if str(item).strip()],
                "mastery_evidence": [],
                "assessment_prompt": "",
                "misconceptions": [],
                "textbook_refs": sorted(
                    textbook_refs.get(source_id, []),
                    key=lambda item: (item["source_id"], item["name"]),
                ),
                "importance": str(properties.get("importance") or ""),
                "provenance": [
                    {
                        "source": "haolpku/K12-Dataset",
                        "source_id": source_id,
                        "revision": "6c629a5",
                        "upstream_path": "K12-KGraph/subject_specific_KG/math.json",
                    }
                ],
                "review_status": "candidate",
            }
        )
        name_index[f"{book_prefix}|{kind}|{name}"].append(node_id)

    relation_map = {
        "prerequisites_for": "prerequisite_of",
        "relates_to": "related_to",
        "is_a": "part_of",
        "leads_to": "enables",
    }
    kept_ids = set(kept_raw_nodes)
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()
    for raw in raw_edges:
        if not isinstance(raw, dict):
            continue
        raw_relation = str(raw.get("type", ""))
        relation = relation_map.get(raw_relation)
        source_id = str(raw.get("source", ""))
        target_id = str(raw.get("target", ""))
        if not relation or source_id not in kept_ids or target_id not in kept_ids:
            continue
        identity = (source_id, relation, target_id)
        if identity in seen_edges:
            continue
        seen_edges.add(identity)
        properties = raw.get("properties") if isinstance(raw.get("properties"), dict) else {}
        evidence = str(properties.get("evidence") or "").strip()
        reason = str(properties.get("relations") or evidence).strip()
        edges.append(
            {
                "edge_id": stable_edge_id(source_id, relation, target_id),
                "source_node_id": canonical_source_id(source_id),
                "target_node_id": canonical_source_id(target_id),
                "relation": relation,
                "strength": "hard" if relation == "prerequisite_of" else None,
                "reason": reason,
                "evidence": evidence,
                "provenance": [
                    {
                        "source": "haolpku/K12-Dataset",
                        "revision": "6c629a5",
                        "upstream_path": "K12-KGraph/subject_specific_KG/math.json",
                    }
                ],
                "review_status": "candidate",
            }
        )

    graph = {
        "schema_version": GRAPH_SCHEMA,
        "graph_id": "junior-high-math-candidate",
        "graph_version": GRAPH_VERSION,
        "subject": "math",
        "stage": "junior_high",
        "source_manifest_ref": "references/knowledge-graph-source/manifest.json",
        "nodes": sorted(nodes, key=lambda item: item["node_id"]),
        "edges": sorted(edges, key=lambda item: item["edge_id"]),
    }
    return graph, name_index


def edge_targets(raw_edge: dict[str, Any]) -> list[str]:
    direct = raw_edge.get("target")
    if isinstance(direct, str) and direct:
        return [direct]
    targets = raw_edge.get("target_name_to_ids")
    if not isinstance(targets, list):
        return []
    return [str(item.get("target")) for item in targets if isinstance(item, dict) and item.get("target")]


def normalized_k12_exercises(
    raw_graph: dict[str, Any],
    raw_afterclass: dict[str, Any],
    name_index: dict[str, list[str]],
) -> dict[str, Any]:
    raw_nodes = raw_graph.get("nodes", [])
    raw_edges = raw_graph.get("edges", [])
    node_ids = {
        str(item.get("id"))
        for item in raw_nodes
        if isinstance(item, dict)
        and source_book_prefix(str(item.get("id", "")))
        and item.get("label") in {"Concept", "Skill"}
    }
    exercise_links: dict[str, set[str]] = defaultdict(set)
    for edge in raw_edges:
        if not isinstance(edge, dict) or edge.get("type") not in {"tests_concept", "tests_skill"}:
            continue
        exercise_id = str(edge.get("source", ""))
        for target_id in edge_targets(edge):
            if target_id in node_ids:
                exercise_links[exercise_id].add(canonical_source_id(target_id))

    exercises: list[dict[str, Any]] = []
    for raw in raw_nodes:
        if not isinstance(raw, dict) or raw.get("label") != "Exercise":
            continue
        source_id = str(raw.get("id", ""))
        book_prefix = source_book_prefix(source_id)
        if not book_prefix:
            continue
        properties = raw.get("properties") if isinstance(raw.get("properties"), dict) else {}
        exercises.append(
            {
                "exercise_id": canonical_source_id(source_id),
                "subject": "math",
                "stage": "junior_high",
                "grade": JUNIOR_HIGH_BOOKS[book_prefix],
                "stem": str(properties.get("stem") or raw.get("name") or "").strip(),
                "answer": str(properties.get("answer") or "").strip(),
                "analysis": str(properties.get("analysis") or "").strip(),
                "difficulty": properties.get("difficulty"),
                "question_type": str(properties.get("type") or ""),
                "linked_node_ids": sorted(exercise_links.get(source_id, set())),
                "source_quality": "k12_graph_candidate",
                "review_status": "unverified",
                "verification": {"status": "pending", "checks": []},
                "provenance": [
                    {
                        "source": "haolpku/K12-Dataset",
                        "source_id": source_id,
                        "revision": "6c629a5",
                        "upstream_path": "K12-KGraph/subject_specific_KG/math.json",
                    }
                ],
            }
        )

    questions = raw_afterclass.get("questions")
    if not isinstance(questions, list):
        raise KnowledgeGraphError("K12 after-class source must contain a questions list")
    book_prefix = str(raw_afterclass.get("book_prefix", ""))
    if book_prefix not in JUNIOR_HIGH_BOOKS:
        raise KnowledgeGraphError("K12 after-class source must identify a supported junior-high book")
    for raw in questions:
        if not isinstance(raw, dict):
            continue
        source_id = str(raw.get("id", "")).strip()
        links = raw.get("links") if isinstance(raw.get("links"), dict) else {}
        linked_node_ids: set[str] = set()
        for kind, field in (("concept", "concept_names"), ("skill", "skill_names")):
            names = links.get(field) if isinstance(links.get(field), list) else []
            for name in names:
                linked_node_ids.update(name_index.get(f"{book_prefix}|{kind}|{str(name)}", []))
        exercises.append(
            {
                "exercise_id": canonical_source_id(source_id),
                "subject": "math",
                "stage": "junior_high",
                "grade": JUNIOR_HIGH_BOOKS[book_prefix],
                "stem": str(raw.get("stem") or "").strip(),
                "answer": str(raw.get("answer") or "").strip(),
                "analysis": str(raw.get("analysis") or "").strip(),
                "difficulty": raw.get("difficulty"),
                "question_type": str(raw.get("type") or ""),
                "linked_node_ids": sorted(linked_node_ids),
                "source_quality": "k12_afterclass_llm_enriched_candidate",
                "review_status": "unverified",
                "verification": {"status": "pending", "checks": []},
                "provenance": [
                    {
                        "source": "haolpku/K12-Dataset",
                        "source_id": source_id,
                        "revision": "6c629a5",
                        "upstream_path": "K12-KGraph/afterclass_exercises/math_8a_rjb.json",
                    }
                ],
            }
        )

    by_id: dict[str, dict[str, Any]] = {}
    for exercise in exercises:
        exercise_id = exercise["exercise_id"]
        if exercise_id in by_id:
            raise KnowledgeGraphError(f"duplicate normalized exercise id: {exercise_id}")
        by_id[exercise_id] = exercise
    return {
        "schema_version": EXERCISE_POOL_SCHEMA,
        "pool_id": "junior-high-math-candidate-exercises",
        "graph_version": GRAPH_VERSION,
        "subject": "math",
        "stage": "junior_high",
        "exercises": [by_id[key] for key in sorted(by_id)],
    }


def stable_json_bytes(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def write_stable_json(path: Path, payload: dict[str, Any]) -> bytes:
    content = stable_json_bytes(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return content


def build_seed(output_dir: Path) -> dict[str, Any]:
    source_audit = audit_source_assets()
    raw_graph = load_json_asset("k12-kgraph/data/subject_specific_KG/math.json")
    raw_afterclass = load_json_asset("k12-kgraph/data/afterclass_exercises/math_8a_rjb.json")
    graph, name_index = normalized_k12_graph(raw_graph)
    exercises = normalized_k12_exercises(raw_graph, raw_afterclass, name_index)

    graph_bytes = write_stable_json(output_dir / "graph.json", graph)
    exercise_bytes = write_stable_json(output_dir / "exercises.json", exercises)
    seed_manifest = {
        "schema_version": SEED_MANIFEST_SCHEMA,
        "graph_version": GRAPH_VERSION,
        "source_manifest_schema": source_audit["schema_version"],
        "source_revisions": {
            source["source"]: source["revision"] for source in source_audit["sources"]
        },
        "counts": {
            "nodes": len(graph["nodes"]),
            "edges": len(graph["edges"]),
            "exercises": len(exercises["exercises"]),
        },
        "files": {
            "graph.json": {
                "bytes": len(graph_bytes),
                "sha256": hashlib.sha256(graph_bytes).hexdigest(),
            },
            "exercises.json": {
                "bytes": len(exercise_bytes),
                "sha256": hashlib.sha256(exercise_bytes).hexdigest(),
            },
        },
    }
    write_stable_json(output_dir / "manifest.json", seed_manifest)
    return {
        "ok": True,
        "schema_version": SEED_MANIFEST_SCHEMA,
        "graph_version": GRAPH_VERSION,
        "output_dir": str(output_dir),
        "counts": seed_manifest["counts"],
        "files": ["graph.json", "exercises.json", "manifest.json"],
    }


def load_json_file(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise KnowledgeGraphError(f"missing {label}: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise KnowledgeGraphError(f"invalid {label} JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise KnowledgeGraphError(f"{label} must be an object")
    return payload


def load_json_list(path: Path, label: str) -> list[Any]:
    if not path.is_file():
        raise KnowledgeGraphError(f"missing {label}: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise KnowledgeGraphError(f"invalid {label} JSON: {exc}") from exc
    if not isinstance(payload, list):
        raise KnowledgeGraphError(f"{label} must be a list")
    return payload


def canonical_content_hash(payload: dict[str, Any]) -> str:
    content = {
        key: value
        for key, value in payload.items()
        if key not in {"content_hash", "superseded_by"}
    }
    encoded = json.dumps(
        content,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def require_topic_key(payload: dict[str, Any]) -> str:
    topic_key = require_string(payload, "topic_key", "topic package")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", topic_key):
        raise KnowledgeGraphError("topic package topic_key must be a lowercase slug")
    return topic_key


def validate_topic_asset_identity(payload: dict[str, Any], *, allow_unarchived_agent: bool = False) -> None:
    require_topic_key(payload)
    origin = payload.get("asset_origin")
    status = payload.get("verification_status")
    if origin == PACKAGED_TOPIC_ORIGIN:
        if status != PACKAGED_TOPIC_ORIGIN:
            raise KnowledgeGraphError(
                "packaged topic verification_status must be packaged_reviewed"
            )
        return
    if origin != AGENT_TOPIC_ORIGIN or status != AGENT_TOPIC_STATUS:
        raise KnowledgeGraphError(
            "topic package must be packaged_reviewed or agent_generated/agent_verified"
        )
    for field in ("generated_by", "generated_at", "base_graph_version"):
        require_string(payload, field, "agent topic package")
    source_refs = payload.get("source_refs")
    if not isinstance(source_refs, list) or not source_refs or any(
        not isinstance(item, str) or not item.strip() for item in source_refs
    ):
        raise KnowledgeGraphError("agent topic package source_refs must be a non-empty string list")
    if payload["base_graph_version"] != GRAPH_VERSION:
        raise KnowledgeGraphError("agent topic package base_graph_version is not current")
    if not allow_unarchived_agent:
        expected_hash = require_string(payload, "content_hash", "agent topic package")
        if expected_hash != canonical_content_hash(payload):
            raise KnowledgeGraphError("agent topic package content_hash mismatch")
        report = payload.get("validation_report")
        if not isinstance(report, dict) or report.get("ok") is not True:
            raise KnowledgeGraphError("agent topic package validation_report must pass")


def resolve_topic_package(topic: str, data_dir: Path | None = None) -> dict[str, Any]:
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", topic):
        raise KnowledgeGraphError("topic must be a lowercase slug")
    packaged_path = OVERLAY_DIR / f"{topic}.json"
    if packaged_path.is_file():
        package = load_json_file(packaged_path, "packaged topic package")
        validate_topic_asset_identity(package)
        return {
            "topic": topic,
            "package_path": str(packaged_path),
            "asset_origin": PACKAGED_TOPIC_ORIGIN,
            "verification_status": package["verification_status"],
            "resolution": "packaged_preferred",
        }
    if data_dir is None:
        raise KnowledgeGraphError(f"topic package not found: {topic}")
    agent_path = data_dir / "knowledge-assets" / "topics" / topic / "package.json"
    package = load_json_file(agent_path, "agent topic package")
    validate_topic_asset_identity(package)
    return {
        "topic": topic,
        "package_path": str(agent_path),
        "asset_origin": AGENT_TOPIC_ORIGIN,
        "verification_status": package["verification_status"],
        "resolution": "agent_archive_fallback",
    }


def topic_package_source_ref(package: dict[str, Any]) -> str:
    topic_key = require_topic_key(package)
    if package.get("asset_origin") == PACKAGED_TOPIC_ORIGIN:
        return f"references/knowledge-graph/overlays/{topic_key}.json"
    return f"knowledge-assets/topics/{topic_key}/package.json"


def validate_seed(seed_dir: Path) -> dict[str, Any]:
    graph = load_json_file(seed_dir / "graph.json", "knowledge graph")
    exercises = load_json_file(seed_dir / "exercises.json", "knowledge exercise pool")
    manifest = load_json_file(seed_dir / "manifest.json", "knowledge graph seed manifest")
    if graph.get("schema_version") != GRAPH_SCHEMA:
        raise KnowledgeGraphError(f"knowledge graph schema_version must be {GRAPH_SCHEMA}")
    if exercises.get("schema_version") != EXERCISE_POOL_SCHEMA:
        raise KnowledgeGraphError(f"knowledge exercise pool schema_version must be {EXERCISE_POOL_SCHEMA}")
    nodes = graph.get("nodes")
    edges = graph.get("edges")
    exercise_items = exercises.get("exercises")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise KnowledgeGraphError("knowledge graph nodes and edges must be lists")
    if not isinstance(exercise_items, list):
        raise KnowledgeGraphError("knowledge exercise pool exercises must be a list")

    node_ids = [str(item.get("node_id", "")) for item in nodes if isinstance(item, dict)]
    if len(node_ids) != len(nodes) or any(not node_id for node_id in node_ids):
        raise KnowledgeGraphError("every knowledge node must have a node_id")
    duplicates = sorted(node_id for node_id, count in Counter(node_ids).items() if count > 1)
    if duplicates:
        raise KnowledgeGraphError(f"duplicate knowledge node ids: {', '.join(duplicates)}")
    node_id_set = set(node_ids)
    hard_prerequisites: dict[str, list[str]] = defaultdict(list)
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            raise KnowledgeGraphError(f"knowledge edge {index} must be an object")
        source_id = str(edge.get("source_node_id", ""))
        target_id = str(edge.get("target_node_id", ""))
        if source_id not in node_id_set or target_id not in node_id_set:
            raise KnowledgeGraphError(
                f"dangling knowledge edge {edge.get('edge_id', index)}: {source_id} -> {target_id}"
            )
        if edge.get("relation") == "prerequisite_of" and edge.get("strength") == "hard":
            hard_prerequisites[source_id].append(target_id)

    visiting: set[str] = set()
    visited: set[str] = set()
    path: list[str] = []

    def visit(node_id: str) -> None:
        if node_id in visited:
            return
        if node_id in visiting:
            start = path.index(node_id)
            cycle = path[start:] + [node_id]
            raise KnowledgeGraphError(f"hard prerequisite cycle: {' -> '.join(cycle)}")
        visiting.add(node_id)
        path.append(node_id)
        for target_id in hard_prerequisites.get(node_id, []):
            visit(target_id)
        path.pop()
        visiting.remove(node_id)
        visited.add(node_id)

    for node_id in sorted(node_id_set):
        visit(node_id)

    exercise_ids: list[str] = []
    for index, exercise in enumerate(exercise_items):
        if not isinstance(exercise, dict):
            raise KnowledgeGraphError(f"knowledge exercise {index} must be an object")
        exercise_id = str(exercise.get("exercise_id", ""))
        if not exercise_id:
            raise KnowledgeGraphError(f"knowledge exercise {index} must have an exercise_id")
        exercise_ids.append(exercise_id)
        linked_node_ids = exercise.get("linked_node_ids")
        if not isinstance(linked_node_ids, list):
            raise KnowledgeGraphError(f"knowledge exercise {exercise_id} linked_node_ids must be a list")
        missing_links = sorted(
            str(node_id) for node_id in linked_node_ids if str(node_id) not in node_id_set
        )
        if missing_links:
            raise KnowledgeGraphError(
                f"knowledge exercise {exercise_id} links to missing knowledge node: "
                + ", ".join(missing_links)
            )
    duplicate_exercise_ids = sorted(
        exercise_id for exercise_id, count in Counter(exercise_ids).items() if count > 1
    )
    if duplicate_exercise_ids:
        raise KnowledgeGraphError(
            f"duplicate knowledge exercise ids: {', '.join(duplicate_exercise_ids)}"
        )

    if manifest.get("schema_version") != SEED_MANIFEST_SCHEMA:
        raise KnowledgeGraphError(
            f"knowledge graph seed manifest schema_version must be {SEED_MANIFEST_SCHEMA}"
        )
    expected_counts = {
        "nodes": len(nodes),
        "edges": len(edges),
        "exercises": len(exercise_items),
    }
    if manifest.get("counts") != expected_counts:
        raise KnowledgeGraphError("knowledge graph seed manifest counts do not match seed files")
    manifest_files = manifest.get("files")
    if not isinstance(manifest_files, dict):
        raise KnowledgeGraphError("knowledge graph seed manifest files must be an object")
    for file_name in ("graph.json", "exercises.json"):
        file_contract = manifest_files.get(file_name)
        if not isinstance(file_contract, dict):
            raise KnowledgeGraphError(f"knowledge graph seed manifest is missing {file_name}")
        content = (seed_dir / file_name).read_bytes()
        actual_sha256 = hashlib.sha256(content).hexdigest()
        if file_contract.get("sha256") != actual_sha256:
            raise KnowledgeGraphError(f"knowledge graph seed {file_name} sha256 mismatch")
        if file_contract.get("bytes") != len(content):
            raise KnowledgeGraphError(f"knowledge graph seed {file_name} byte count mismatch")

    return {
        "ok": True,
        "schema_version": SEED_MANIFEST_SCHEMA,
        "graph_version": graph.get("graph_version", ""),
        "counts": {
            "nodes": len(nodes),
            "edges": len(edges),
            "exercises": len(exercise_items),
        },
        "passed_checks": [
            "schema_versions",
            "node_ids",
            "edge_endpoints",
            "hard_prerequisite_dag",
            "exercise_ids",
            "exercise_node_links",
            "manifest_counts",
            "manifest_hashes",
        ],
    }


def build_topic_slice(
    topic: str,
    mistake_bank_path: Path,
    output: Path,
    data_dir: Path | None = None,
    topic_package_path: Path | None = None,
) -> dict[str, Any]:
    graph = load_json_file(PACKAGED_GRAPH_DIR / "graph.json", "packaged junior-high math graph")
    if topic_package_path is None:
        resolved = resolve_topic_package(topic, data_dir)
        topic_package_path = Path(resolved["package_path"])
    overlay = load_json_file(topic_package_path, f"{topic} topic package")
    validate_topic_asset_identity(
        overlay,
        allow_unarchived_agent=overlay.get("asset_origin") == AGENT_TOPIC_ORIGIN
        and "content_hash" not in overlay,
    )
    if require_topic_key(overlay) != topic:
        raise KnowledgeGraphError("topic package topic_key does not match requested topic")
    if overlay.get("schema_version") != TOPIC_OVERLAY_SCHEMA:
        raise KnowledgeGraphError(f"topic overlay schema_version must be {TOPIC_OVERLAY_SCHEMA}")
    if overlay.get("review_status") != "reviewed":
        raise KnowledgeGraphError("topic overlay must be reviewed before use")

    graph_nodes = {
        str(node.get("node_id")): node
        for node in graph.get("nodes", [])
        if isinstance(node, dict) and node.get("node_id")
    }
    source_node_ids = overlay.get("source_node_ids")
    overlay_nodes = overlay.get("nodes")
    overlay_edges = overlay.get("edges")
    teaching_groups = overlay.get("teaching_groups")
    learning_units = overlay.get("learning_units")
    mappings = overlay.get("wrong_question_mappings")
    if not isinstance(source_node_ids, list) or not isinstance(overlay_nodes, list):
        raise KnowledgeGraphError("topic overlay source_node_ids and nodes must be lists")
    if not isinstance(overlay_edges, list) or not isinstance(mappings, list):
        raise KnowledgeGraphError("topic overlay edges and wrong_question_mappings must be lists")
    if not isinstance(teaching_groups, list) or not teaching_groups:
        raise KnowledgeGraphError("topic overlay teaching_groups must be a non-empty list")
    if not isinstance(learning_units, list) or not learning_units:
        raise KnowledgeGraphError("topic overlay learning_units must be a non-empty list")

    missing_source_nodes = sorted(node_id for node_id in source_node_ids if node_id not in graph_nodes)
    if missing_source_nodes:
        raise KnowledgeGraphError(f"topic overlay references missing source nodes: {', '.join(missing_source_nodes)}")
    selected_nodes: dict[str, dict[str, Any]] = {node_id: graph_nodes[node_id] for node_id in source_node_ids}
    for index, node in enumerate(overlay_nodes):
        if not isinstance(node, dict):
            raise KnowledgeGraphError(f"topic overlay node {index} must be an object")
        node_id = require_string(node, "node_id", f"topic overlay node {index}")
        if node_id in selected_nodes:
            raise KnowledgeGraphError(f"duplicate topic node id: {node_id}")
        if node.get("review_status") != "reviewed":
            raise KnowledgeGraphError(f"topic micro node must be reviewed: {node_id}")
        require_string(node, "first_principle", f"topic overlay node {index}")
        evidence = node.get("mastery_evidence")
        if not isinstance(evidence, list) or not evidence:
            raise KnowledgeGraphError(f"topic micro node mastery_evidence must be non-empty: {node_id}")
        selected_nodes[node_id] = node

    selected_node_ids = set(selected_nodes)
    selected_edges: dict[str, dict[str, Any]] = {}
    for edge in graph.get("edges", []):
        if not isinstance(edge, dict):
            continue
        if edge.get("source_node_id") in selected_node_ids and edge.get("target_node_id") in selected_node_ids:
            selected_edges[str(edge["edge_id"])] = edge
    for index, edge in enumerate(overlay_edges):
        if not isinstance(edge, dict):
            raise KnowledgeGraphError(f"topic overlay edge {index} must be an object")
        edge_id = require_string(edge, "edge_id", f"topic overlay edge {index}")
        source_id = require_string(edge, "source_node_id", f"topic overlay edge {index}")
        target_id = require_string(edge, "target_node_id", f"topic overlay edge {index}")
        if source_id not in selected_node_ids or target_id not in selected_node_ids:
            raise KnowledgeGraphError(f"dangling topic overlay edge {edge_id}: {source_id} -> {target_id}")
        if edge_id in selected_edges:
            raise KnowledgeGraphError(f"duplicate topic edge id: {edge_id}")
        selected_edges[edge_id] = edge

    mistake_bank = load_json_list(mistake_bank_path, "mistake bank")
    available_wrong_ids = {
        str(record.get("wrong_question_id"))
        for record in mistake_bank
        if isinstance(record, dict) and record.get("is_wrong", True) is not False
    }
    required_wrong_ids = {
        str(mapping.get("wrong_question_id")) for mapping in mappings if isinstance(mapping, dict)
    }
    missing_wrong_ids = sorted(required_wrong_ids - available_wrong_ids)
    if missing_wrong_ids:
        raise KnowledgeGraphError(f"topic slice is missing required wrong questions: {', '.join(missing_wrong_ids)}")
    for mapping in mappings:
        wrong_id = require_string(mapping, "wrong_question_id", "wrong question mapping")
        refs = mapping.get("knowledge_refs")
        if not isinstance(refs, list) or not refs:
            raise KnowledgeGraphError(f"wrong question mapping requires knowledge_refs: {wrong_id}")
        for ref in refs:
            if not isinstance(ref, dict):
                raise KnowledgeGraphError(f"wrong question knowledge ref must be an object: {wrong_id}")
            node_id = require_string(ref, "node_id", f"wrong question {wrong_id} ref")
            if node_id not in selected_node_ids:
                raise KnowledgeGraphError(f"wrong question {wrong_id} references missing node: {node_id}")
            if ref.get("role") not in {"primary", "secondary", "prerequisite"}:
                raise KnowledgeGraphError(f"wrong question {wrong_id} has unsupported knowledge role")
            require_string(ref, "rationale", f"wrong question {wrong_id} ref")

    for index, group in enumerate(teaching_groups):
        if not isinstance(group, dict):
            raise KnowledgeGraphError(f"teaching group {index} must be an object")
        require_string(group, "group_id", f"teaching group {index}")
        require_string(group, "title", f"teaching group {index}")
        core_node_id = require_string(group, "core_node_id", f"teaching group {index}")
        member_node_ids = group.get("member_node_ids")
        if core_node_id not in selected_node_ids:
            raise KnowledgeGraphError(f"teaching group core node is missing: {core_node_id}")
        if not isinstance(member_node_ids, list) or not member_node_ids:
            raise KnowledgeGraphError(f"teaching group member_node_ids are required: {group['group_id']}")
        missing_members = sorted(set(member_node_ids) - selected_node_ids)
        if missing_members:
            raise KnowledgeGraphError(
                f"teaching group references missing nodes: {group['group_id']}: {', '.join(missing_members)}"
            )
        require_string(group, "learning_goal", f"teaching group {index}")
        require_string(group, "metaphor", f"teaching group {index}")
        require_string(group, "variant_example", f"teaching group {index}")
        require_string(group, "animation_kind", f"teaching group {index}")
        storyboard = group.get("storyboard")
        if not isinstance(storyboard, list) or not storyboard:
            raise KnowledgeGraphError(f"teaching group storyboard is required: {group['group_id']}")

    teaching_group_ids = {str(group["group_id"]) for group in teaching_groups}
    learning_unit_ids: set[str] = set()
    for index, unit in enumerate(learning_units):
        if not isinstance(unit, dict):
            raise KnowledgeGraphError(f"learning unit {index} must be an object")
        unit_id = require_string(unit, "unit_id", f"learning unit {index}")
        if unit_id in learning_unit_ids:
            raise KnowledgeGraphError(f"duplicate learning unit id: {unit_id}")
        learning_unit_ids.add(unit_id)
        require_string(unit, "title", f"learning unit {index}")
        require_string(unit, "learning_goal", f"learning unit {index}")
        unit_group_ids = unit.get("teaching_group_ids")
        target_node_ids = unit.get("target_node_ids")
        if not isinstance(unit_group_ids, list) or not unit_group_ids:
            raise KnowledgeGraphError(f"learning unit teaching_group_ids are required: {unit_id}")
        if not isinstance(target_node_ids, list) or not target_node_ids:
            raise KnowledgeGraphError(f"learning unit target_node_ids are required: {unit_id}")
        missing_groups = sorted(set(unit_group_ids) - teaching_group_ids)
        if missing_groups:
            raise KnowledgeGraphError(
                f"learning unit references missing teaching groups: {unit_id}: {', '.join(missing_groups)}"
            )
        missing_targets = sorted(set(target_node_ids) - selected_node_ids)
        if missing_targets:
            raise KnowledgeGraphError(
                f"learning unit references missing nodes: {unit_id}: {', '.join(missing_targets)}"
            )

    topic_slice = {
        "schema_version": TOPIC_SLICE_SCHEMA,
        "topic_id": overlay["topic_id"],
        "title": overlay["title"],
        "subject": overlay["subject"],
        "stage": overlay["stage"],
        "graph_version": graph["graph_version"],
        "overlay_review_status": overlay["review_status"],
        "topic_key": overlay["topic_key"],
        "asset_origin": overlay["asset_origin"],
        "verification_status": overlay["verification_status"],
        "source_refs": [
            "references/knowledge-graph/math-junior-high/manifest.json",
            topic_package_source_ref(overlay),
        ],
        "nodes": [selected_nodes[node_id] for node_id in sorted(selected_nodes)],
        "edges": [selected_edges[edge_id] for edge_id in sorted(selected_edges)],
        "teaching_groups": teaching_groups,
        "learning_units": learning_units,
        "wrong_question_mappings": sorted(mappings, key=lambda item: item["wrong_question_id"]),
    }
    write_stable_json(output, topic_slice)
    return {
        "ok": True,
        "schema_version": TOPIC_SLICE_SCHEMA,
        "topic_id": topic_slice["topic_id"],
        "asset_origin": topic_slice["asset_origin"],
        "verification_status": topic_slice["verification_status"],
        "output": str(output),
        "counts": {
            "nodes": len(topic_slice["nodes"]),
            "micro_nodes": len(overlay_nodes),
            "edges": len(topic_slice["edges"]),
            "wrong_questions": len(topic_slice["wrong_question_mappings"]),
        },
    }


def apply_topic_mappings(topic_slice_path: Path, mistake_bank_path: Path) -> dict[str, Any]:
    topic_slice = load_json_file(topic_slice_path, "knowledge topic slice")
    if topic_slice.get("schema_version") != TOPIC_SLICE_SCHEMA:
        raise KnowledgeGraphError(f"knowledge topic slice schema_version must be {TOPIC_SLICE_SCHEMA}")
    mappings = topic_slice.get("wrong_question_mappings")
    if not isinstance(mappings, list) or not mappings:
        raise KnowledgeGraphError("knowledge topic slice must contain wrong_question_mappings")
    records = load_json_list(mistake_bank_path, "mistake bank")
    record_indexes: dict[str, int] = {}
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise KnowledgeGraphError(f"mistake bank record {index} must be an object")
        wrong_id = str(record.get("wrong_question_id", ""))
        if not wrong_id:
            raise KnowledgeGraphError(f"mistake bank record {index} must have wrong_question_id")
        if wrong_id in record_indexes:
            raise KnowledgeGraphError(f"duplicate wrong_question_id in mistake bank: {wrong_id}")
        record_indexes[wrong_id] = index

    updated_ids: list[str] = []
    for mapping in mappings:
        if not isinstance(mapping, dict):
            raise KnowledgeGraphError("wrong question mapping must be an object")
        wrong_id = require_string(mapping, "wrong_question_id", "wrong question mapping")
        if wrong_id not in record_indexes:
            raise KnowledgeGraphError(f"wrong question mapping target not found: {wrong_id}")
        record = records[record_indexes[wrong_id]]
        if record.get("is_wrong", True) is False:
            raise KnowledgeGraphError(f"cannot apply knowledge mapping to excluded wrong question: {wrong_id}")
        refs = mapping.get("knowledge_refs")
        if not isinstance(refs, list) or not refs:
            raise KnowledgeGraphError(f"wrong question mapping requires knowledge_refs: {wrong_id}")
        normalized_refs = []
        for ref in refs:
            if not isinstance(ref, dict):
                raise KnowledgeGraphError(f"knowledge ref must be an object: {wrong_id}")
            normalized_refs.append(
                {
                    "node_id": require_string(ref, "node_id", f"knowledge ref {wrong_id}"),
                    "role": require_string(ref, "role", f"knowledge ref {wrong_id}"),
                    "rationale": require_string(ref, "rationale", f"knowledge ref {wrong_id}"),
                    "topic_id": str(topic_slice["topic_id"]),
                    "graph_version": str(topic_slice["graph_version"]),
                }
            )
        updated = dict(record)
        updated["knowledge_refs"] = normalized_refs
        records[record_indexes[wrong_id]] = updated
        updated_ids.append(wrong_id)

    atomic_write_json(mistake_bank_path, records)
    return {
        "ok": True,
        "schema_version": TOPIC_SLICE_SCHEMA,
        "topic_id": topic_slice["topic_id"],
        "graph_version": topic_slice["graph_version"],
        "mistake_bank": str(mistake_bank_path),
        "updated_wrong_question_ids": sorted(updated_ids),
        "updated_count": len(updated_ids),
    }


def select_subgraph(
    topic_slice_path: Path,
    wrong_question_id: str,
    mode: str,
    output: Path,
) -> dict[str, Any]:
    topic_slice = load_json_file(topic_slice_path, "knowledge topic slice")
    if topic_slice.get("schema_version") != TOPIC_SLICE_SCHEMA:
        raise KnowledgeGraphError(f"knowledge topic slice schema_version must be {TOPIC_SLICE_SCHEMA}")
    nodes = topic_slice.get("nodes")
    edges = topic_slice.get("edges")
    mappings = topic_slice.get("wrong_question_mappings")
    teaching_groups = topic_slice.get("teaching_groups")
    learning_units = topic_slice.get("learning_units")
    if not isinstance(nodes, list) or not isinstance(edges, list) or not isinstance(mappings, list):
        raise KnowledgeGraphError("knowledge topic slice nodes, edges, and mappings must be lists")
    if not isinstance(teaching_groups, list):
        raise KnowledgeGraphError("knowledge topic slice teaching_groups must be a list")
    if not isinstance(learning_units, list):
        raise KnowledgeGraphError("knowledge topic slice learning_units must be a list")
    node_by_id = {
        str(node.get("node_id")): node
        for node in nodes
        if isinstance(node, dict) and node.get("node_id")
    }
    mapping = next(
        (
            item
            for item in mappings
            if isinstance(item, dict) and item.get("wrong_question_id") == wrong_question_id
        ),
        None,
    )
    if mapping is None:
        raise KnowledgeGraphError(f"wrong question is not mapped in topic slice: {wrong_question_id}")
    if mode not in {"explanation", "deep-learning"}:
        raise KnowledgeGraphError(f"unsupported subgraph selection mode: {mode}")

    selection_reasons: dict[str, list[str]] = defaultdict(list)
    if mode == "deep-learning":
        selected_node_ids = set(node_by_id)
        for node_id in selected_node_ids:
            selection_reasons[node_id].append("included in the reviewed system-topic scope")
    else:
        selected_node_ids: set[str] = set()
        for ref in mapping.get("knowledge_refs", []):
            if not isinstance(ref, dict):
                continue
            node_id = str(ref.get("node_id", ""))
            if node_id not in node_by_id:
                raise KnowledgeGraphError(f"mapped wrong question references missing topic node: {node_id}")
            selected_node_ids.add(node_id)
            selection_reasons[node_id].append(
                f"{ref.get('role')} evidence for {wrong_question_id}: {ref.get('rationale', '')}"
            )

        incoming_hard: dict[str, list[str]] = defaultdict(list)
        for edge in edges:
            if not isinstance(edge, dict):
                continue
            if edge.get("relation") == "prerequisite_of" and edge.get("strength") == "hard":
                incoming_hard[str(edge.get("target_node_id", ""))].append(
                    str(edge.get("source_node_id", ""))
                )
        pending = list(selected_node_ids)
        while pending:
            target_id = pending.pop()
            for prerequisite_id in incoming_hard.get(target_id, []):
                if prerequisite_id not in node_by_id:
                    raise KnowledgeGraphError(
                        f"hard prerequisite references missing topic node: {prerequisite_id}"
                    )
                selection_reasons[prerequisite_id].append(f"hard prerequisite for {target_id}")
                if prerequisite_id not in selected_node_ids:
                    selected_node_ids.add(prerequisite_id)
                    pending.append(prerequisite_id)

    selected_edges = [
        edge
        for edge in edges
        if isinstance(edge, dict)
        and edge.get("source_node_id") in selected_node_ids
        and edge.get("target_node_id") in selected_node_ids
    ]
    excluded_nodes = [
        {
            "node_id": node_id,
            "reason": (
                "outside the minimum single-question explanation path"
                if mode == "explanation"
                else "not selected"
            ),
        }
        for node_id in sorted(set(node_by_id) - selected_node_ids)
    ]
    if mode == "deep-learning":
        selected_learning_units = learning_units
    else:
        primary_ids = {
            str(ref.get("node_id", ""))
            for ref in mapping.get("knowledge_refs", [])
            if isinstance(ref, dict) and ref.get("role") == "primary"
        }
        selected_learning_units = [
            unit
            for unit in learning_units
            if isinstance(unit, dict)
            and primary_ids.intersection(unit.get("target_node_ids", []))
        ]
    projected_learning_units = [
        {
            **unit,
            "target_node_ids": [
                node_id for node_id in unit.get("target_node_ids", []) if node_id in selected_node_ids
            ],
        }
        for unit in selected_learning_units
    ]
    selection = {
        "schema_version": "knowledge_subgraph_selection.v1",
        "topic_id": topic_slice["topic_id"],
        "topic_key": topic_slice.get("topic_key", ""),
        "graph_version": topic_slice["graph_version"],
        "asset_origin": topic_slice.get("asset_origin", ""),
        "verification_status": topic_slice.get("verification_status", ""),
        "source_refs": topic_slice.get("source_refs", []),
        "mode": mode,
        "wrong_question_id": wrong_question_id,
        "selected_node_ids": sorted(selected_node_ids),
        "selected_edge_ids": sorted(str(edge.get("edge_id", "")) for edge in selected_edges),
        "selection_reasons": {
            node_id: sorted(set(reasons)) for node_id, reasons in sorted(selection_reasons.items())
        },
        "excluded_nodes": excluded_nodes,
        "teaching_groups": [
            {
                **group,
                "member_node_ids": [
                    node_id for node_id in group.get("member_node_ids", []) if node_id in selected_node_ids
                ],
            }
            for group in teaching_groups
            if isinstance(group, dict)
            and set(group.get("member_node_ids", [])).intersection(selected_node_ids)
        ],
        "learning_units": projected_learning_units,
        "wrong_question_mappings": (
            mappings
            if mode == "deep-learning"
            else [mapping]
        ),
        "nodes": [node_by_id[node_id] for node_id in sorted(selected_node_ids)],
        "edges": sorted(selected_edges, key=lambda edge: str(edge.get("edge_id", ""))),
    }
    write_stable_json(output, selection)
    return {
        "ok": True,
        "schema_version": selection["schema_version"],
        "topic_id": selection["topic_id"],
        "mode": mode,
        "wrong_question_id": wrong_question_id,
        "output": str(output),
        "counts": {
            "selected_nodes": len(selection["selected_node_ids"]),
            "selected_edges": len(selection["selected_edge_ids"]),
            "excluded_nodes": len(excluded_nodes),
        },
    }


def select_practice(selection_path: Path, exercise_pool_path: Path, output: Path) -> dict[str, Any]:
    selection = load_json_file(selection_path, "knowledge subgraph selection")
    exercise_pool = load_json_file(exercise_pool_path, "knowledge exercise pool")
    if selection.get("schema_version") != "knowledge_subgraph_selection.v1":
        raise KnowledgeGraphError("knowledge subgraph selection has an unsupported schema_version")
    if exercise_pool.get("schema_version") != EXERCISE_POOL_SCHEMA:
        raise KnowledgeGraphError("knowledge exercise pool has an unsupported schema_version")
    selected_node_ids = selection.get("selected_node_ids")
    exercises = exercise_pool.get("exercises")
    if not isinstance(selected_node_ids, list) or not selected_node_ids:
        raise KnowledgeGraphError("knowledge subgraph selection must contain selected_node_ids")
    if not isinstance(exercises, list):
        raise KnowledgeGraphError("knowledge exercise pool must contain exercises")
    selected_set = set(selected_node_ids)
    verified = [
        exercise
        for exercise in exercises
        if isinstance(exercise, dict)
        and exercise.get("review_status") == "verified"
        and isinstance(exercise.get("verification"), dict)
        and exercise["verification"].get("status") == "verified"
        and bool(selected_set.intersection(exercise.get("linked_node_ids", [])))
    ]
    if not verified:
        raise KnowledgeGraphError("no verified exercises match the selected knowledge subgraph")

    required_roles = ["prerequisite", "core", "transfer"]
    selected_exercises = []
    for role in required_roles:
        candidates = sorted(
            (item for item in verified if item.get("practice_role") == role),
            key=lambda item: str(item.get("exercise_id", "")),
        )
        if not candidates:
            raise KnowledgeGraphError(f"no verified {role} exercise matches the selected knowledge subgraph")
        selected_exercises.append(candidates[0])

    mappings = selection.get("wrong_question_mappings")
    if not isinstance(mappings, list):
        mappings = []

    def linked_wrong_question_ids(exercise: dict[str, Any]) -> list[str]:
        target_ids = set(str(item) for item in exercise.get("linked_node_ids", []))
        linked = []
        for mapping in mappings:
            if not isinstance(mapping, dict):
                continue
            ref_ids = {
                str(ref.get("node_id", ""))
                for ref in mapping.get("knowledge_refs", [])
                if isinstance(ref, dict)
            }
            wrong_question_id = str(mapping.get("wrong_question_id", ""))
            if wrong_question_id and target_ids.intersection(ref_ids):
                linked.append(wrong_question_id)
        if not linked and not mappings and selection.get("wrong_question_id"):
            linked.append(str(selection["wrong_question_id"]))
        return sorted(set(linked))

    student_tasks = []
    for index, exercise in enumerate(selected_exercises, start=1):
        linked_ids = linked_wrong_question_ids(exercise)
        if not linked_ids:
            raise KnowledgeGraphError(
                f"verified exercise {exercise['exercise_id']} has no linked wrong question"
            )
        student_tasks.append(
            {
                "task_id": f"inline-{index:03d}",
                "practice_role": exercise["practice_role"],
                "question": exercise["stem"],
                "difficulty": exercise.get("difficulty"),
                "question_type": exercise.get("question_type", ""),
                "source_exercise_ref": exercise["exercise_id"],
                "target_node_ids": exercise.get("linked_node_ids", []),
                "linked_wrong_question_ids": linked_ids,
            }
        )
    grading_key = [
        {
            "task_id": f"inline-{index:03d}",
            "expected_answer": exercise.get("answer", ""),
            "solution_notes": exercise.get("analysis", ""),
            "source_exercise_ref": exercise["exercise_id"],
        }
        for index, exercise in enumerate(selected_exercises, start=1)
    ]
    payload = {
        "schema_version": "knowledge_practice_selection.v1",
        "topic_id": selection["topic_id"],
        "graph_version": selection["graph_version"],
        "wrong_question_id": selection["wrong_question_id"],
        "student_tasks": student_tasks,
        "grading_key": grading_key,
    }
    write_stable_json(output, payload)
    return {
        "ok": True,
        "schema_version": payload["schema_version"],
        "output": str(output),
        "selected_exercise_ids": [item["exercise_id"] for item in selected_exercises],
        "task_count": len(student_tasks),
    }


def validate_topic_exercises(
    package: dict[str, Any],
    mistake_bank_path: Path | None = None,
) -> list[dict[str, Any]]:
    exercises = package.get("verified_exercises")
    if not isinstance(exercises, list) or len(exercises) != 3:
        raise KnowledgeGraphError("topic package verified_exercises must contain exactly three exercises")
    package_node_ids = {
        str(node_id) for node_id in package.get("source_node_ids", []) if str(node_id)
    }
    package_node_ids.update(
        str(node.get("node_id"))
        for node in package.get("nodes", [])
        if isinstance(node, dict) and node.get("node_id")
    )
    required_roles = {"prerequisite", "core", "transfer"}
    required_checks = {
        "answer_correct",
        "notation_integrity",
        "context_complete",
        "unique_from_source_mistakes",
        "node_alignment",
    }
    seen_ids: set[str] = set()
    seen_roles: set[str] = set()
    source_questions: set[str] = set()
    if mistake_bank_path is not None:
        source_questions = {
            re.sub(r"\s+", "", str(record.get("original_question", "")))
            for record in load_json_list(mistake_bank_path, "mistake bank")
            if isinstance(record, dict) and record.get("original_question")
        }
    for index, exercise in enumerate(exercises):
        if not isinstance(exercise, dict):
            raise KnowledgeGraphError(f"topic exercise {index} must be an object")
        exercise_id = require_string(exercise, "exercise_id", f"topic exercise {index}")
        if exercise_id in seen_ids:
            raise KnowledgeGraphError(f"duplicate topic exercise id: {exercise_id}")
        seen_ids.add(exercise_id)
        role = require_string(exercise, "practice_role", f"topic exercise {index}")
        if role not in required_roles or role in seen_roles:
            raise KnowledgeGraphError(f"topic exercises must contain one unique role: {role}")
        seen_roles.add(role)
        stem = require_string(exercise, "stem", f"topic exercise {index}")
        require_string(exercise, "answer", f"topic exercise {index}")
        require_string(exercise, "analysis", f"topic exercise {index}")
        require_string(exercise, "verification_note", f"topic exercise {index}")
        linked_node_ids = exercise.get("linked_node_ids")
        if not isinstance(linked_node_ids, list) or not linked_node_ids:
            raise KnowledgeGraphError(f"topic exercise linked_node_ids are required: {exercise_id}")
        missing_nodes = sorted(set(str(item) for item in linked_node_ids) - package_node_ids)
        if missing_nodes:
            raise KnowledgeGraphError(
                f"topic exercise references missing nodes: {exercise_id}: {', '.join(missing_nodes)}"
            )
        checks = exercise.get("checks")
        if not isinstance(checks, dict) or set(checks) != required_checks:
            raise KnowledgeGraphError(f"topic exercise checks are incomplete: {exercise_id}")
        failed = sorted(name for name, passed in checks.items() if passed is not True)
        if failed:
            raise KnowledgeGraphError(
                f"topic exercise verification failed: {exercise_id}: {', '.join(failed)}"
            )
        if source_questions and re.sub(r"\s+", "", stem) in source_questions:
            raise KnowledgeGraphError(f"topic exercise duplicates a source mistake: {exercise_id}")
    if seen_roles != required_roles:
        raise KnowledgeGraphError("topic exercises must cover prerequisite, core, and transfer")
    return exercises


def build_topic_exercise_pool(topic_package_path: Path, output: Path) -> dict[str, Any]:
    package = load_json_file(topic_package_path, "topic package")
    validate_topic_asset_identity(package)
    exercises = validate_topic_exercises(package)
    normalized = []
    for exercise in exercises:
        normalized.append(
            {
                "exercise_id": exercise["exercise_id"],
                "source": package["asset_origin"],
                "stem": exercise["stem"],
                "answer": exercise["answer"],
                "analysis": exercise["analysis"],
                "linked_node_ids": sorted(set(exercise["linked_node_ids"])),
                "question_type": exercise.get("question_type", ""),
                "difficulty": exercise.get("difficulty"),
                "review_status": "verified",
                "practice_role": exercise["practice_role"],
                "verification": {
                    "status": "verified",
                    "checks": exercise["checks"],
                    "asset_origin": package["asset_origin"],
                    "verification_status": package["verification_status"],
                    "note": exercise["verification_note"],
                    "topic_id": package["topic_id"],
                },
            }
        )
    payload = {
        "schema_version": EXERCISE_POOL_SCHEMA,
        "graph_version": package.get("base_graph_version", GRAPH_VERSION),
        "exercises": sorted(normalized, key=lambda item: item["exercise_id"]),
    }
    write_stable_json(output, payload)
    return {
        "ok": True,
        "schema_version": EXERCISE_POOL_SCHEMA,
        "asset_origin": package["asset_origin"],
        "output": str(output),
        "exercise_count": len(normalized),
    }


def prepare_courseware_inputs(
    data_dir: Path,
    subject: str,
    topic: str,
    choice_path: Path | None = None,
    topic_candidate_path: Path | None = None,
) -> dict[str, Any]:
    if not re.fullmatch(r"[a-z]+", subject):
        raise KnowledgeGraphError("subject must be a lowercase slug")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", topic):
        raise KnowledgeGraphError("topic must be a lowercase slug")
    audit = audit_source_assets()
    seed = validate_seed(PACKAGED_GRAPH_DIR)
    mistake_bank_path = data_dir / "mistake-bank" / f"{subject}.json"
    workspace = data_dir / "knowledge-preparations" / subject / topic
    workspace.mkdir(parents=True, exist_ok=True)
    packaged_path = OVERLAY_DIR / f"{topic}.json"
    agent_path = data_dir / "knowledge-assets" / "topics" / topic / "package.json"
    if topic_candidate_path is not None:
        archive_agent_topic(
            data_dir,
            topic_candidate_path,
            mistake_bank_path,
        )
    if not packaged_path.is_file() and not agent_path.is_file():
        candidate_path = workspace / "agent-topic-candidate.json"
        prompt_path = workspace / "bootstrap-topic-package.md"
        atomic_write_text(
            prompt_path,
            f"""# Peter Zhou Knowledge Topic Bootstrap

Create one `knowledge_topic_overlay.v1` candidate for `{subject}/{topic}`.
Use the packaged graph and the listed mistake-bank evidence. The candidate must use
`asset_origin="agent_generated"`, `verification_status="agent_verified"`, one or
more coherent learning units, reviewed graph mappings, provenance fields, and
exactly three verified exercises with prerequisite/core/transfer roles. Do not
claim `packaged_reviewed`.
""",
        )
        resume_argv = [
            "python3",
            "skills/peter-zhou/scripts/knowledge_graph.py",
            "prepare-courseware-inputs",
            "--data-dir",
            str(data_dir),
            "--subject",
            subject,
            "--topic",
            topic,
            "--topic-candidate",
            str(candidate_path),
            "--json",
        ]
        payload = {
            "schema_version": "knowledge_courseware_preparation.v1",
            "status": "bootstrap_required",
            "subject": subject,
            "topic": topic,
            "asset_origin": None,
            "verification_status": None,
            "reused": False,
            "source_contracts": {
                "audit_schema": audit["schema_version"],
                "seed_schema": seed["schema_version"],
                "graph_version": seed["graph_version"],
            },
            "next_action": {
                "kind": "agent_task",
                "required_output_schema": TOPIC_OVERLAY_SCHEMA,
                "instructions_ref": str(prompt_path),
                "input_refs": [
                    str(PACKAGED_GRAPH_DIR / "graph.json"),
                    str(mistake_bank_path),
                ],
                "output_ref": str(candidate_path),
                "resume_argv": resume_argv,
                "resume_command": shlex.join(resume_argv),
            },
        }
        preparation_path = workspace / "preparation.json"
        payload["preparation_ref"] = str(preparation_path)
        write_stable_json(preparation_path, payload)
        return payload
    resolved = resolve_topic_package(topic, data_dir)
    package_path = Path(resolved["package_path"])
    package = load_json_file(package_path, "resolved topic package")
    if package.get("subject") != subject:
        raise KnowledgeGraphError(
            f"topic package subject {package.get('subject')} does not match {subject}"
        )
    topic_slice_path = workspace / "topic-slice.json"
    exercise_pool_path = workspace / "exercise-pool.json"
    preparation_path = workspace / "preparation.json"
    verification_path = (
        None
        if isinstance(package.get("verified_exercises"), list)
        else OVERLAY_DIR / f"{topic}-exercise-verifications.json"
    )
    exercise_source_paths = (
        []
        if verification_path is None
        else [PACKAGED_GRAPH_DIR / "exercises.json", verification_path]
    )
    fingerprint = hashlib.sha256()
    for path in (
        SOURCE_MANIFEST,
        PACKAGED_GRAPH_DIR / "manifest.json",
        package_path,
        mistake_bank_path,
        *exercise_source_paths,
    ):
        if not path.is_file():
            raise KnowledgeGraphError(f"missing courseware preparation input: {path}")
        fingerprint.update(path.read_bytes())
    input_fingerprint = fingerprint.hexdigest()
    reuse_prepared_artifacts = False
    if preparation_path.is_file():
        existing = load_json_file(
            preparation_path, "courseware preparation"
        )
        if (
            existing.get("schema_version")
            == "knowledge_courseware_preparation.v1"
            and existing.get("input_fingerprint") == input_fingerprint
            and Path(str(existing.get("topic_slice_ref", ""))).is_file()
            and Path(str(existing.get("exercise_pool_ref", ""))).is_file()
        ):
            if choice_path is None:
                reused = dict(existing)
                reused["reused"] = True
                return reused
            choice_fingerprint = hashlib.sha256(choice_path.read_bytes()).hexdigest()
            if (
                existing.get("status") == "ready_for_workflow"
                and existing.get("choice_fingerprint") == choice_fingerprint
                and Path(
                    str(existing.get("knowledge_selection_ref", ""))
                ).is_file()
                and Path(
                    str(existing.get("knowledge_practice_ref", ""))
                ).is_file()
            ):
                reused = dict(existing)
                reused["reused"] = True
                return reused
            reuse_prepared_artifacts = True
    if not reuse_prepared_artifacts:
        build_topic_slice(
            topic,
            mistake_bank_path,
            topic_slice_path,
            data_dir=data_dir,
            topic_package_path=package_path,
        )
        if isinstance(package.get("verified_exercises"), list):
            build_topic_exercise_pool(package_path, exercise_pool_path)
        else:
            assert verification_path is not None
            apply_exercise_verifications(
                PACKAGED_GRAPH_DIR / "exercises.json",
                verification_path,
                exercise_pool_path,
            )

    topic_slice = load_json_file(topic_slice_path, "prepared topic slice")
    exercise_pool = load_json_file(exercise_pool_path, "prepared exercise pool")
    records = {
        str(record.get("wrong_question_id")): record
        for record in load_json_list(mistake_bank_path, "mistake bank")
        if isinstance(record, dict) and record.get("wrong_question_id")
    }
    evidence_candidates = []
    for mapping in topic_slice["wrong_question_mappings"]:
        wrong_id = str(mapping["wrong_question_id"])
        record = records.get(wrong_id, {})
        evidence_candidates.append(
            {
                "wrong_question_id": wrong_id,
                "confidence": record.get("confidence"),
                "original_question": record.get("original_question", ""),
                "student_answer": record.get("student_answer", ""),
                "simple_mistake_analysis": record.get(
                    "simple_mistake_analysis", ""
                ),
                "knowledge_refs": mapping["knowledge_refs"],
            }
        )
    choice_ref = workspace / "choice.json"
    resume_argv = [
        "python3",
        "skills/peter-zhou/scripts/knowledge_graph.py",
        "prepare-courseware-inputs",
        "--data-dir",
        str(data_dir),
        "--subject",
        subject,
        "--topic",
        topic,
        "--choice",
        str(choice_ref),
        "--json",
    ]
    payload = {
        "schema_version": "knowledge_courseware_preparation.v1",
        "status": "waiting_for_agent",
        "subject": subject,
        "topic": topic,
        "topic_id": topic_slice["topic_id"],
        "asset_origin": resolved["asset_origin"],
        "verification_status": resolved["verification_status"],
        "resolution": resolved["resolution"],
        "reused": False,
        "input_fingerprint": input_fingerprint,
        "source_contracts": {
            "audit_schema": audit["schema_version"],
            "seed_schema": seed["schema_version"],
            "graph_version": seed["graph_version"],
        },
        "topic_package_ref": str(package_path),
        "topic_slice_ref": str(topic_slice_path),
        "exercise_pool_ref": str(exercise_pool_path),
        "candidate_packet": {
            "learning_units": topic_slice["learning_units"],
            "evidence_candidates": evidence_candidates,
            "exercise_roles": [
                {
                    "exercise_id": item["exercise_id"],
                    "practice_role": item["practice_role"],
                    "linked_node_ids": item["linked_node_ids"],
                    "difficulty": item.get("difficulty"),
                }
                for item in exercise_pool["exercises"]
                if item.get("review_status") == "verified"
                and item.get("practice_role")
            ],
        },
        "next_action": {
            "kind": "agent_task",
            "required_output_schema": "knowledge_courseware_preparation_choice.v1",
            "input_refs": [str(topic_slice_path), str(exercise_pool_path)],
            "output_ref": str(choice_ref),
            "resume_argv": resume_argv,
            "resume_command": shlex.join(resume_argv),
        },
    }
    if choice_path is not None:
        choice = load_json_file(
            choice_path, "knowledge courseware preparation choice"
        )
        if (
            choice.get("schema_version")
            != "knowledge_courseware_preparation_choice.v1"
        ):
            raise KnowledgeGraphError(
                "courseware preparation choice must use "
                "knowledge_courseware_preparation_choice.v1"
            )
        if choice.get("topic_id") != topic_slice["topic_id"]:
            raise KnowledgeGraphError(
                "courseware preparation choice topic_id does not match"
            )
        learning_unit_id = require_string(
            choice, "learning_unit_id", "courseware preparation choice"
        )
        selected_unit = next(
            (
                unit
                for unit in topic_slice["learning_units"]
                if unit.get("unit_id") == learning_unit_id
            ),
            None,
        )
        if selected_unit is None:
            raise KnowledgeGraphError(
                f"unknown learning_unit_id: {learning_unit_id}"
            )
        wrong_question_ids = choice.get("wrong_question_ids")
        if (
            not isinstance(wrong_question_ids, list)
            or not wrong_question_ids
            or any(
                not isinstance(wrong_id, str) or not wrong_id
                for wrong_id in wrong_question_ids
            )
            or len(set(wrong_question_ids)) != len(wrong_question_ids)
        ):
            raise KnowledgeGraphError(
                "courseware preparation choice wrong_question_ids must be "
                "a non-empty unique string list"
            )
        mapping_by_id = {
            str(mapping["wrong_question_id"]): mapping
            for mapping in topic_slice["wrong_question_mappings"]
        }
        unknown_wrong_ids = sorted(set(wrong_question_ids) - set(mapping_by_id))
        if unknown_wrong_ids:
            raise KnowledgeGraphError(
                "courseware preparation choice contains unmapped wrong questions: "
                + ", ".join(unknown_wrong_ids)
            )
        target_node_ids = set(selected_unit["target_node_ids"])
        unrelated_wrong_ids = sorted(
            wrong_id
            for wrong_id in wrong_question_ids
            if not target_node_ids.intersection(
                str(ref.get("node_id", ""))
                for ref in mapping_by_id[wrong_id]["knowledge_refs"]
                if isinstance(ref, dict)
            )
        )
        if unrelated_wrong_ids:
            raise KnowledgeGraphError(
                "selected evidence does not support the learning unit: "
                + ", ".join(unrelated_wrong_ids)
            )

        selection_path = workspace / "selection.json"
        practice_path = workspace / "practice.json"
        select_subgraph(
            topic_slice_path,
            wrong_question_ids[0],
            "deep-learning",
            selection_path,
        )
        selection = load_json_file(selection_path, "knowledge selection")
        selection["learning_units"] = [selected_unit]
        selection["wrong_question_mappings"] = [
            mapping_by_id[wrong_id] for wrong_id in wrong_question_ids
        ]
        selection["selected_learning_unit_id"] = learning_unit_id
        write_stable_json(selection_path, selection)
        select_practice(selection_path, exercise_pool_path, practice_path)

        workflow_argv = [
            "python3",
            "skills/peter-zhou/scripts/workflow.py",
            "start",
            "--data-dir",
            str(data_dir),
            "--kind",
            "knowledge_courseware",
            "--subject",
            subject,
            "--system-topic",
            str(topic_slice["title"]),
        ]
        for wrong_id in wrong_question_ids:
            workflow_argv.extend(["--wrong-question-id", wrong_id])
        workflow_argv.extend(
            [
                "--knowledge-selection",
                str(selection_path),
                "--knowledge-practice",
                str(practice_path),
                "--json",
            ]
        )
        payload.update(
            {
                "status": "ready_for_workflow",
                "choice_fingerprint": hashlib.sha256(
                    choice_path.read_bytes()
                ).hexdigest(),
                "selected_learning_unit_id": learning_unit_id,
                "selected_wrong_question_ids": wrong_question_ids,
                "knowledge_selection_ref": str(selection_path),
                "knowledge_practice_ref": str(practice_path),
                "next_action": {
                    "kind": "workflow_start",
                    "workflow_kind": "knowledge_courseware",
                    "argv": workflow_argv,
                    "command": shlex.join(workflow_argv),
                },
            }
        )
    payload["preparation_ref"] = str(preparation_path)
    write_stable_json(preparation_path, payload)
    return payload


def archive_agent_topic(
    data_dir: Path,
    candidate_path: Path,
    mistake_bank_path: Path,
    refresh: bool = False,
) -> dict[str, Any]:
    candidate = load_json_file(candidate_path, "agent topic candidate")
    validate_topic_asset_identity(candidate, allow_unarchived_agent=True)
    if candidate.get("asset_origin") != AGENT_TOPIC_ORIGIN:
        raise KnowledgeGraphError("archive-agent-topic only accepts agent_generated candidates")
    validate_topic_exercises(candidate, mistake_bank_path)
    topic_key = require_topic_key(candidate)
    with tempfile.TemporaryDirectory() as temp_dir:
        validation_output = Path(temp_dir) / "topic-slice.json"
        report = build_topic_slice(
            topic_key,
            mistake_bank_path,
            validation_output,
            topic_package_path=candidate_path,
        )
    archived = {
        **candidate,
        "validation_report": {
            "ok": True,
            "schema_version": TOPIC_SLICE_SCHEMA,
            "counts": report["counts"],
            "passed_checks": [
                "asset_identity",
                "base_graph_version",
                "source_nodes",
                "edge_endpoints",
                "mistake_mappings",
                "teaching_groups",
                "learning_units",
                "verified_exercises",
            ],
        },
    }
    archived["content_hash"] = canonical_content_hash(archived)
    package_path = data_dir / "knowledge-assets" / "topics" / topic_key / "package.json"
    status = "archived"
    if package_path.exists():
        existing = load_json_file(package_path, "existing agent topic package")
        if existing.get("content_hash") == archived["content_hash"]:
            return {
                "ok": True,
                "status": "reused",
                "topic": topic_key,
                "asset_origin": AGENT_TOPIC_ORIGIN,
                "package_path": str(package_path),
                "content_hash": archived["content_hash"],
            }
        if not refresh:
            raise KnowledgeGraphError(
                "agent topic package already exists with different content; use --refresh"
            )
        status = "refreshed"
    write_stable_json(package_path, archived)
    return {
        "ok": True,
        "status": status,
        "topic": topic_key,
        "asset_origin": AGENT_TOPIC_ORIGIN,
        "package_path": str(package_path),
        "content_hash": archived["content_hash"],
    }


def apply_exercise_verifications(
    exercise_pool_path: Path,
    verification_file_path: Path,
    output: Path,
) -> dict[str, Any]:
    exercise_pool = load_json_file(exercise_pool_path, "knowledge exercise pool")
    verification_set = load_json_file(verification_file_path, "exercise verification set")
    if exercise_pool.get("schema_version") != EXERCISE_POOL_SCHEMA:
        raise KnowledgeGraphError("knowledge exercise pool has an unsupported schema_version")
    if verification_set.get("schema_version") != EXERCISE_VERIFICATION_SCHEMA:
        raise KnowledgeGraphError(
            f"exercise verification set schema_version must be {EXERCISE_VERIFICATION_SCHEMA}"
        )
    exercises = exercise_pool.get("exercises")
    verifications = verification_set.get("verifications")
    if not isinstance(exercises, list) or not isinstance(verifications, list) or not verifications:
        raise KnowledgeGraphError("exercise pool and verification set must contain non-empty lists")
    by_id = {
        str(exercise.get("exercise_id")): exercise
        for exercise in exercises
        if isinstance(exercise, dict) and exercise.get("exercise_id")
    }
    required_checks = {
        "answer_correct",
        "notation_integrity",
        "context_complete",
        "unique_from_source_mistakes",
        "node_alignment",
    }
    promoted_ids: list[str] = []
    for index, verification in enumerate(verifications):
        if not isinstance(verification, dict):
            raise KnowledgeGraphError(f"exercise verification {index} must be an object")
        exercise_id = require_string(verification, "exercise_id", f"exercise verification {index}")
        if exercise_id not in by_id:
            raise KnowledgeGraphError(f"exercise verification target not found: {exercise_id}")
        practice_role = require_string(verification, "practice_role", f"exercise verification {index}")
        if practice_role not in {"prerequisite", "core", "transfer"}:
            raise KnowledgeGraphError(f"unsupported exercise practice_role: {practice_role}")
        checks = verification.get("checks")
        if not isinstance(checks, dict) or set(checks) != required_checks:
            raise KnowledgeGraphError(f"exercise verification checks are incomplete: {exercise_id}")
        failed_checks = sorted(name for name, passed in checks.items() if passed is not True)
        if failed_checks:
            raise KnowledgeGraphError(
                f"exercise cannot be verified because checks failed: {exercise_id}: {', '.join(failed_checks)}"
            )
        target_node_ids = verification.get("target_node_ids")
        if not isinstance(target_node_ids, list) or not target_node_ids or any(
            not isinstance(node_id, str) or not node_id for node_id in target_node_ids
        ):
            raise KnowledgeGraphError(f"exercise verification target_node_ids are required: {exercise_id}")
        verified_answer = require_string(
            verification,
            "verified_answer",
            f"exercise verification {index}",
        )
        verified_analysis = require_string(
            verification,
            "verified_analysis",
            f"exercise verification {index}",
        )
        require_string(verification, "verification_note", f"exercise verification {index}")

        source = by_id[exercise_id]
        promoted = dict(source)
        promoted["upstream_answer"] = source.get("answer", "")
        promoted["upstream_analysis"] = source.get("analysis", "")
        promoted["answer"] = verified_answer
        promoted["analysis"] = verified_analysis
        promoted["linked_node_ids"] = sorted(
            set(source.get("linked_node_ids", [])).union(target_node_ids)
        )
        promoted["practice_role"] = practice_role
        promoted["review_status"] = "verified"
        promoted["verification"] = {
            "status": "verified",
            "checks": checks,
            "reviewed_by": verification_set.get("reviewed_by", ""),
            "reviewed_on": verification_set.get("reviewed_on", ""),
            "note": verification["verification_note"],
            "topic_id": verification_set.get("topic_id", ""),
        }
        by_id[exercise_id] = promoted
        promoted_ids.append(exercise_id)

    verified_pool = dict(exercise_pool)
    verified_pool["exercises"] = [by_id[exercise_id] for exercise_id in sorted(by_id)]
    write_stable_json(output, verified_pool)
    return {
        "ok": True,
        "schema_version": EXERCISE_POOL_SCHEMA,
        "output": str(output),
        "promoted_exercise_ids": sorted(promoted_ids),
        "promoted_count": len(promoted_ids),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    audit = subparsers.add_parser("audit-sources", help="audit packaged knowledge graph source contracts")
    audit.add_argument("--json", action="store_true")
    build = subparsers.add_parser("build-seed", help="build deterministic junior-high math candidate assets")
    build.add_argument("--output-dir", required=True, type=Path)
    build.add_argument("--json", action="store_true")
    validate = subparsers.add_parser("validate-seed", help="validate normalized knowledge graph seed assets")
    validate.add_argument("--seed-dir", required=True, type=Path)
    validate.add_argument("--json", action="store_true")
    topic = subparsers.add_parser("build-topic-slice", help="build a reviewed topic slice from the packaged graph")
    topic.add_argument("--topic", required=True)
    topic.add_argument("--mistake-bank", required=True, type=Path)
    topic.add_argument("--output", required=True, type=Path)
    topic.add_argument("--data-dir", type=Path)
    topic.add_argument("--json", action="store_true")
    archive_topic = subparsers.add_parser(
        "archive-agent-topic",
        help="validate and archive an agent-generated topic package under runtime data",
    )
    archive_topic.add_argument("--data-dir", required=True, type=Path)
    archive_topic.add_argument("--candidate", required=True, type=Path)
    archive_topic.add_argument("--mistake-bank", required=True, type=Path)
    archive_topic.add_argument("--refresh", action="store_true")
    archive_topic.add_argument("--json", action="store_true")
    resolve_topic = subparsers.add_parser(
        "resolve-topic-package",
        help="resolve a packaged topic first, then an agent-generated runtime archive",
    )
    resolve_topic.add_argument("--topic", required=True)
    resolve_topic.add_argument("--data-dir", type=Path)
    resolve_topic.add_argument("--json", action="store_true")
    topic_exercises = subparsers.add_parser(
        "build-topic-exercise-pool",
        help="build a verified three-role exercise pool from a topic package",
    )
    topic_exercises.add_argument("--topic-package", required=True, type=Path)
    topic_exercises.add_argument("--output", required=True, type=Path)
    topic_exercises.add_argument("--json", action="store_true")
    prepare = subparsers.add_parser(
        "prepare-courseware-inputs",
        help="prepare deterministic graph inputs up to the Agent learning-unit choice",
    )
    prepare.add_argument("--data-dir", required=True, type=Path)
    prepare.add_argument("--subject", required=True)
    prepare.add_argument("--topic", required=True)
    prepare.add_argument("--choice", type=Path)
    prepare.add_argument("--topic-candidate", type=Path)
    prepare.add_argument("--json", action="store_true")
    apply_mappings = subparsers.add_parser(
        "apply-topic-mappings",
        help="atomically apply reviewed topic knowledge refs to a mistake bank",
    )
    apply_mappings.add_argument("--topic-slice", required=True, type=Path)
    apply_mappings.add_argument("--mistake-bank", required=True, type=Path)
    apply_mappings.add_argument("--json", action="store_true")
    select = subparsers.add_parser(
        "select-subgraph",
        help="select an explanation or deep-learning subgraph from a reviewed topic slice",
    )
    select.add_argument("--topic-slice", required=True, type=Path)
    select.add_argument("--wrong-question-id", required=True)
    select.add_argument("--mode", required=True, choices=["explanation", "deep-learning"])
    select.add_argument("--output", required=True, type=Path)
    select.add_argument("--json", action="store_true")
    practice = subparsers.add_parser(
        "select-practice",
        help="select verified prerequisite, core, and transfer exercises for a subgraph",
    )
    practice.add_argument("--selection", required=True, type=Path)
    practice.add_argument("--exercise-pool", required=True, type=Path)
    practice.add_argument("--output", required=True, type=Path)
    practice.add_argument("--json", action="store_true")
    verify_exercises = subparsers.add_parser(
        "apply-exercise-verifications",
        help="promote candidate exercises through a reviewed verification set",
    )
    verify_exercises.add_argument("--exercise-pool", required=True, type=Path)
    verify_exercises.add_argument("--verification-file", required=True, type=Path)
    verify_exercises.add_argument("--output", required=True, type=Path)
    verify_exercises.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "audit-sources":
            payload = {"command": args.command, **audit_source_assets()}
        elif args.command == "build-seed":
            payload = {"command": args.command, **build_seed(args.output_dir)}
        elif args.command == "validate-seed":
            payload = {"command": args.command, **validate_seed(args.seed_dir)}
        elif args.command == "build-topic-slice":
            payload = {
                "command": args.command,
                **build_topic_slice(
                    args.topic,
                    args.mistake_bank,
                    args.output,
                    data_dir=args.data_dir,
                ),
            }
        elif args.command == "archive-agent-topic":
            payload = {
                "command": args.command,
                **archive_agent_topic(
                    args.data_dir,
                    args.candidate,
                    args.mistake_bank,
                    args.refresh,
                ),
            }
        elif args.command == "resolve-topic-package":
            payload = {
                "command": args.command,
                **resolve_topic_package(args.topic, args.data_dir),
            }
        elif args.command == "build-topic-exercise-pool":
            payload = {
                "command": args.command,
                **build_topic_exercise_pool(args.topic_package, args.output),
            }
        elif args.command == "prepare-courseware-inputs":
            payload = {
                "command": args.command,
                **prepare_courseware_inputs(
                    args.data_dir,
                    args.subject,
                    args.topic,
                    args.choice,
                    args.topic_candidate,
                ),
            }
        elif args.command == "apply-topic-mappings":
            payload = {
                "command": args.command,
                **apply_topic_mappings(args.topic_slice, args.mistake_bank),
            }
        elif args.command == "select-subgraph":
            payload = {
                "command": args.command,
                **select_subgraph(
                    args.topic_slice,
                    args.wrong_question_id,
                    args.mode,
                    args.output,
                ),
            }
        elif args.command == "select-practice":
            payload = {
                "command": args.command,
                **select_practice(args.selection, args.exercise_pool, args.output),
            }
        elif args.command == "apply-exercise-verifications":
            payload = {
                "command": args.command,
                **apply_exercise_verifications(
                    args.exercise_pool,
                    args.verification_file,
                    args.output,
                ),
            }
        else:
            raise KnowledgeGraphError(f"unsupported command: {args.command}")
    except KnowledgeGraphError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"{args.command}: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
