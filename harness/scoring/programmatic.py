from __future__ import annotations

import json
import math
import re
import string
from dataclasses import dataclass, field
from typing import Any

from jsonschema import Draft202012Validator


@dataclass
class ScoreResult:
    score: float
    passed: bool
    details: dict[str, Any] = field(default_factory=dict)


def normalize_text(text: str) -> str:
    lowered = text.strip().lower()
    table = str.maketrans("", "", string.punctuation)
    return " ".join(lowered.translate(table).split())


def exact_match(text: str, gold: Any, normalized: bool = True) -> ScoreResult:
    expected = "" if gold is None else str(gold)
    left = normalize_text(text) if normalized else text.strip()
    right = normalize_text(expected) if normalized else expected.strip()
    passed = left == right
    return ScoreResult(float(passed), passed, {"expected": expected, "actual": text.strip()})


def numeric_match(text: str, gold: Any, tolerance: float = 1e-6) -> ScoreResult:
    expected = float(gold)
    candidates = re.findall(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
    actual = float(candidates[-1]) if candidates else math.nan
    passed = math.isfinite(actual) and abs(actual - expected) <= tolerance
    return ScoreResult(float(passed), passed, {"expected": expected, "actual": actual})


def regex_match(text: str, pattern: str) -> ScoreResult:
    passed = re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE) is not None
    return ScoreResult(float(passed), passed, {"pattern": pattern})


def json_schema_match(text: str, schema: dict[str, Any]) -> ScoreResult:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return ScoreResult(0.0, False, {"error": str(exc)})
    errors = [e.message for e in Draft202012Validator(schema).iter_errors(parsed)]
    passed = not errors
    return ScoreResult(float(passed), passed, {"errors": errors, "parsed": parsed})


def constraint_match(text: str, constraints: dict[str, Any]) -> ScoreResult:
    failures: list[str] = []
    for needle in constraints.get("contains", []):
        if needle not in text:
            failures.append(f"missing:{needle}")
    for needle in constraints.get("not_contains", []):
        if needle in text:
            failures.append(f"present:{needle}")
    if "max_chars" in constraints and len(text) > int(constraints["max_chars"]):
        failures.append("max_chars")
    if "min_chars" in constraints and len(text) < int(constraints["min_chars"]):
        failures.append("min_chars")
    passed = not failures
    return ScoreResult(float(passed), passed, {"failures": failures})


def score_text(text: str, scorer: str, gold: Any = None, **kwargs: Any) -> ScoreResult:
    if scorer == "exact":
        return exact_match(text, gold)
    if scorer == "numeric":
        return numeric_match(text, gold, float(kwargs.get("tolerance", 1e-6)))
    if scorer == "regex":
        return regex_match(text, str(gold))
    if scorer == "json_schema":
        return json_schema_match(text, kwargs["schema"])
    if scorer == "constraints":
        return constraint_match(text, kwargs.get("constraints", {}))
    raise ValueError(f"unknown scorer: {scorer}")
