"""Exact, repeatable scoring. No model judges another model here."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from modelassay.schemas import Check

_FENCE = re.compile(r"\A```[a-zA-Z]*[^\S\n]*\n(.*?)\n?```\Z", re.DOTALL)


@dataclass(frozen=True)
class Verdict:
    passed: bool
    reason: str


def _normal(text: str) -> str:
    return " ".join(text.split()).casefold()


def _describe(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 80 else text[:77] + "..."


def first_difference(expected: Any, actual: Any, path: str = "") -> str | None:
    """Return a plain description of the first mismatch, or None when the values agree."""
    where = path or "the reply"
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return f"{where} should be an object, got {_describe(actual)}"
        for key in expected:
            if key not in actual:
                return f"{path}{'.' if path else ''}{key} is missing"
        for key in actual:
            if key not in expected:
                return f"{path}{'.' if path else ''}{key} was not asked for"
        for key, value in expected.items():
            found = first_difference(value, actual[key], f"{path}{'.' if path else ''}{key}")
            if found:
                return found
        return None
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return f"{where} should be {_describe(expected)}, got {_describe(actual)}"
        for index, value in enumerate(expected):
            found = first_difference(value, actual[index], f"{path}[{index}]")
            if found:
                return found
        return None
    if isinstance(expected, str) and isinstance(actual, str):
        same = _normal(expected) == _normal(actual)
    elif isinstance(expected, bool) or isinstance(actual, bool) or expected is None:
        same = expected is actual
    elif isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        same = abs(expected - actual) < 1e-9
    else:
        same = False
    return None if same else f"{where} should be {_describe(expected)}, got {_describe(actual)}"


def score(check: Check, reply: str) -> Verdict:
    """Score one reply. Letter case and extra spaces are ignored; everything else must match."""
    text = reply.strip()
    if not text:
        return Verdict(False, "The reply was empty")
    if check.type == "exact":
        answer = _normal(text.strip("\"'`*").rstrip("."))
        if answer in {_normal(option) for option in check.accepted}:
            return Verdict(True, "Matches an accepted answer")
        return Verdict(False, f"Expected {_describe(check.accepted[0])}, got {_describe(text)}")
    fenced = _FENCE.match(text)
    try:
        value = json.loads(fenced.group(1) if fenced else text)
    except (ValueError, RecursionError):
        return Verdict(False, "The reply is not a single valid JSON value")
    difference = first_difference(check.expected, value)
    return (
        Verdict(False, difference[0].upper() + difference[1:]) if difference else Verdict(True, "Every field matches")
    )
