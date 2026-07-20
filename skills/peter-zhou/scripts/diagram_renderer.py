#!/usr/bin/env python3
"""Render simple K12 geometry diagram specs to SVG with Python stdlib only."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape


Point = tuple[float, float]


def attr_value(value: Any) -> str:
    return escape(str(value), {'"': "&quot;"})


def tag(name: str, attrs: dict[str, Any], content: str | None = None) -> str:
    rendered_attrs = " ".join(
        f'{key.replace("_", "-")}="{attr_value(value)}"'
        for key, value in attrs.items()
        if value is not None
    )
    if content is None:
        return f"<{name} {rendered_attrs}/>"
    return f"<{name} {rendered_attrs}>{content}</{name}>"


def resolve_point(spec: dict[str, Any], value: Any) -> Point:
    if isinstance(value, str):
        point = spec["points"][value]
        return float(point["x"]), float(point["y"])
    if isinstance(value, dict):
        return float(value["x"]), float(value["y"])
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return float(value[0]), float(value[1])
    raise ValueError(f"invalid point reference: {value!r}")


def base_line_attrs(item: dict[str, Any]) -> dict[str, Any]:
    attrs: dict[str, Any] = {
        "stroke": item.get("stroke", "#111111"),
        "stroke_width": item.get("stroke_width", 2),
        "stroke_linecap": "round",
        "fill": "none",
    }
    if item.get("dashed"):
        attrs["stroke_dasharray"] = item.get("dasharray", "7 6")
    return attrs


def render_line(spec: dict[str, Any], item: dict[str, Any]) -> str:
    x1, y1 = resolve_point(spec, item["from"])
    x2, y2 = resolve_point(spec, item["to"])
    attrs = {"x1": x1, "y1": y1, "x2": x2, "y2": y2, **base_line_attrs(item)}
    return tag("line", attrs)


def render_polyline(spec: dict[str, Any], item: dict[str, Any]) -> str:
    points = " ".join(f"{x:g},{y:g}" for x, y in (resolve_point(spec, p) for p in item["points"]))
    attrs = {"points": points, **base_line_attrs(item)}
    return tag("polyline", attrs)


def render_text(spec: dict[str, Any], item: dict[str, Any]) -> str:
    x, y = resolve_point(spec, item["at"])
    attrs = {
        "x": x + float(item.get("dx", 0)),
        "y": y + float(item.get("dy", 0)),
        "font_size": item.get("font_size", 20),
        "font_family": item.get("font_family", "Arial, Helvetica, sans-serif"),
        "text_anchor": item.get("anchor", "middle"),
        "dominant_baseline": item.get("baseline", "middle"),
        "fill": item.get("fill", "#111111"),
    }
    return tag("text", attrs, escape(str(item["text"])))


def normalize_delta(delta: float) -> float:
    while delta <= -math.pi:
        delta += math.tau
    while delta > math.pi:
        delta -= math.tau
    return delta


def render_angle_mark(spec: dict[str, Any], item: dict[str, Any]) -> str:
    vertex = resolve_point(spec, item["vertex"])
    p1 = resolve_point(spec, item["from"])
    p2 = resolve_point(spec, item["to"])
    radius = float(item.get("radius", 24))
    a1 = math.atan2(p1[1] - vertex[1], p1[0] - vertex[0])
    delta = normalize_delta(math.atan2(p2[1] - vertex[1], p2[0] - vertex[0]) - a1)
    a2 = a1 + delta
    start = (vertex[0] + radius * math.cos(a1), vertex[1] + radius * math.sin(a1))
    end = (vertex[0] + radius * math.cos(a2), vertex[1] + radius * math.sin(a2))
    sweep = 1 if delta > 0 else 0
    large_arc = 1 if abs(delta) > math.pi else 0
    path_data = f"M {start[0]:g} {start[1]:g} A {radius:g} {radius:g} 0 {large_arc} {sweep} {end[0]:g} {end[1]:g}"
    parts = [
        tag(
            "path",
            {
                "d": path_data,
                "stroke": item.get("stroke", "#111111"),
                "stroke_width": item.get("stroke_width", 2),
                "fill": "none",
                "stroke_linecap": "round",
            },
        )
    ]
    if item.get("label"):
        mid = a1 + delta / 2
        label_radius = float(item.get("label_radius", radius + 15))
        parts.append(
            render_text(
                spec,
                {
                    "text": item["label"],
                    "at": {
                        "x": vertex[0] + label_radius * math.cos(mid),
                        "y": vertex[1] + label_radius * math.sin(mid),
                    },
                    "font_size": item.get("label_font_size", 18),
                },
            )
        )
    return "\n".join(parts)


def render_arrow(spec: dict[str, Any], item: dict[str, Any]) -> str:
    x1, y1 = resolve_point(spec, item["from"])
    x2, y2 = resolve_point(spec, item["to"])
    attrs = {
        "x1": x1,
        "y1": y1,
        "x2": x2,
        "y2": y2,
        **base_line_attrs(item),
        "marker_end": "url(#arrowhead)",
    }
    return tag("line", attrs)


RENDERERS = {
    "line": render_line,
    "polyline": render_polyline,
    "text": render_text,
    "angle": render_angle_mark,
    "arrow": render_arrow,
}


def render_svg(spec: dict[str, Any]) -> str:
    width = int(spec.get("width", 520))
    height = int(spec.get("height", 320))
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        "<defs>",
        '<marker id="arrowhead" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">',
        '<path d="M 0 0 L 8 3 L 0 6 z" fill="#111111"/>',
        "</marker>",
        "</defs>",
        tag("rect", {"x": 0, "y": 0, "width": width, "height": height, "fill": "white"}),
    ]
    if title := spec.get("title"):
        parts.append(tag("title", {}, escape(str(title))))
    for item in spec.get("elements", []):
        kind = item.get("kind")
        if kind not in RENDERERS:
            raise ValueError(f"unsupported diagram element: {kind}")
        parts.append(RENDERERS[kind](spec, item))
    parts.append("</svg>")
    return "\n".join(parts)


POC_SPECS: dict[str, dict[str, Any]] = {
    "math-0001": {
        "title": "math-0001 triangle congruence figure",
        "width": 520,
        "height": 260,
        "points": {
            "B": {"x": 55, "y": 205},
            "F": {"x": 170, "y": 205},
            "C": {"x": 350, "y": 205},
            "E": {"x": 465, "y": 205},
            "A": {"x": 145, "y": 55},
            "D": {"x": 315, "y": 55},
        },
        "elements": [
            {"kind": "line", "from": "B", "to": "E"},
            {"kind": "line", "from": "B", "to": "A"},
            {"kind": "line", "from": "A", "to": "C"},
            {"kind": "line", "from": "F", "to": "D"},
            {"kind": "line", "from": "D", "to": "E"},
            *[
                {"kind": "text", "text": label, "at": label, "dy": 22 if label in {"B", "F", "C", "E"} else -20}
                for label in ["A", "B", "F", "C", "D", "E"]
            ],
        ],
    },
    "math-0003": {
        "title": "math-0003 three congruent triangles angle sum figure",
        "width": 520,
        "height": 320,
        "points": {
            "L": {"x": 70, "y": 255},
            "R": {"x": 450, "y": 255},
            "M1": {"x": 205, "y": 185},
            "M2": {"x": 300, "y": 185},
            "X": {"x": 260, "y": 170},
            "T1": {"x": 150, "y": 45},
            "T2": {"x": 370, "y": 45},
        },
        "elements": [
            {"kind": "line", "from": "L", "to": "R"},
            {"kind": "line", "from": "L", "to": "M1"},
            {"kind": "line", "from": "M1", "to": "T1"},
            {"kind": "line", "from": "T1", "to": "X"},
            {"kind": "line", "from": "X", "to": "T2"},
            {"kind": "line", "from": "T2", "to": "M2"},
            {"kind": "line", "from": "M2", "to": "R"},
            {"kind": "line", "from": "M1", "to": "X"},
            {"kind": "line", "from": "X", "to": "M2"},
            {"kind": "line", "from": "M1", "to": "R"},
            {"kind": "line", "from": "L", "to": "M2"},
            {"kind": "angle", "vertex": "X", "from": "T1", "to": "M1", "radius": 30, "label": "1"},
            {"kind": "angle", "vertex": "M2", "from": "X", "to": "R", "radius": 26, "label": "2"},
            {"kind": "angle", "vertex": "L", "from": "M1", "to": "M2", "radius": 34, "label": "3"},
        ],
    },
    "math-0006": {
        "title": "math-0006 rectangle moving points figure",
        "width": 560,
        "height": 310,
        "points": {
            "A": {"x": 80, "y": 60},
            "B": {"x": 80, "y": 235},
            "C": {"x": 500, "y": 235},
            "D": {"x": 500, "y": 60},
            "P": {"x": 255, "y": 235},
            "Q": {"x": 500, "y": 160},
        },
        "elements": [
            {"kind": "polyline", "points": ["A", "D", "C", "B", "A"]},
            {"kind": "line", "from": "A", "to": "P"},
            {"kind": "line", "from": "P", "to": "Q"},
            {"kind": "arrow", "from": {"x": 120, "y": 250}, "to": {"x": 220, "y": 250}},
            {"kind": "arrow", "from": {"x": 515, "y": 220}, "to": {"x": 515, "y": 175}},
            {"kind": "text", "text": "AD=12 cm", "at": {"x": 290, "y": 37}, "font_size": 18},
            {"kind": "text", "text": "AB=8 cm", "at": {"x": 55, "y": 145}, "font_size": 18},
            {"kind": "text", "text": "P: B→C, 2 cm/s", "at": {"x": 255, "y": 282}, "font_size": 18},
            {"kind": "text", "text": "Q: C→D, v cm/s", "at": {"x": 395, "y": 140}, "font_size": 18},
            *[
                {"kind": "text", "text": label, "at": label, "dx": dx, "dy": dy}
                for label, dx, dy in [
                    ("A", -22, -16),
                    ("B", -22, 18),
                    ("C", 20, 18),
                    ("D", 20, -16),
                    ("P", 0, 22),
                    ("Q", 20, 0),
                ]
            ],
        ],
    },
}


def render_poc(output_dir: Path) -> dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}
    for diagram_id, spec in POC_SPECS.items():
        path = output_dir / f"{diagram_id}.svg"
        path.write_text(render_svg(spec), encoding="utf-8")
        written[diagram_id] = str(path)
    (output_dir / "diagram-specs.json").write_text(
        json.dumps(POC_SPECS, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return written


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    render_one = subparsers.add_parser("render")
    render_one.add_argument("--spec", required=True, type=Path)
    render_one.add_argument("--output", required=True, type=Path)
    render_poc_parser = subparsers.add_parser("render-poc")
    render_poc_parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()

    if args.command == "render":
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(render_svg(spec), encoding="utf-8")
        print(json.dumps({"output": str(args.output)}, ensure_ascii=False))
        return 0
    if args.command == "render-poc":
        print(json.dumps({"outputs": render_poc(args.output_dir)}, ensure_ascii=False))
        return 0
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
