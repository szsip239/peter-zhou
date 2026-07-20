#!/usr/bin/env python3
"""Shared normalization and HTML rendering for stored school math notation."""

from __future__ import annotations

import html
import re
from typing import Any


def normalize_math_source(value: Any, *, strip_dollars: bool = True) -> str:
    text = str(value or "")
    if strip_dollars:
        text = text.replace("$", "")
    return (
        text.replace("\\left", "")
        .replace("\\right", "")
        .replace("\\times", "×")
        .replace("\\cdot", "·")
        .replace("\\pi", "π")
        .replace("\\neq", "≠")
        .replace("<=", "≤")
        .replace(">=", "≥")
    )


def render_html_math(value: Any, *, stacked_fractions: bool = False) -> str:
    escaped = html.escape(normalize_math_source(value))
    escaped = re.sub(r"\\le(?![A-Za-z])", "≤", escaped)
    escaped = re.sub(r"\\ge(?![A-Za-z])", "≥", escaped)
    escaped = re.sub(r"\\sqrt\{([^{}]+)\}", r"√(\1)", escaped)
    fraction_replacement = (
        r'<span class="math-frac"><span>\1</span><span>\2</span></span>'
        if stacked_fractions
        else r"(\1)/(\2)"
    )
    escaped = re.sub(
        r"\\frac\{([^{}]+)\}\{([^{}]+)\}",
        fraction_replacement,
        escaped,
    )
    result: list[str] = []
    cursor = 0
    while cursor < len(escaped):
        if escaped[cursor] in {"^", "_"} and result:
            marker = escaped[cursor]
            cursor += 1
            if cursor < len(escaped) and escaped[cursor] in {"(", "{"}:
                opener = escaped[cursor]
                closer = ")" if opener == "(" else "}"
                end = escaped.find(closer, cursor + 1)
                if end != -1:
                    tag = "sup" if marker == "^" else "sub"
                    result.append(f"<{tag}>{escaped[cursor + 1:end]}</{tag}>")
                    cursor = end + 1
                    continue
            start = cursor
            delimiters = set(" \r\n+-−=,，。；;、:/()[]{}$\\<")
            while cursor < len(escaped) and escaped[cursor] not in delimiters:
                cursor += 1
            if cursor == start:
                cursor += 1
            tag = "sup" if marker == "^" else "sub"
            result.append(f"<{tag}>{escaped[start:cursor]}</{tag}>")
            continue
        result.append(escaped[cursor])
        cursor += 1
    return "".join(result).replace("\n", "<br>")
