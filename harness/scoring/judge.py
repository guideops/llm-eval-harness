from __future__ import annotations

import json
from typing import Any

from harness.scoring.programmatic import ScoreResult


def parse_judge_json(text: str) -> dict[str, Any]:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise
        parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("judge output must be a JSON object")
    return parsed


def score_from_judge_json(text: str) -> ScoreResult:
    parsed = parse_judge_json(text)
    score = float(parsed.get("score", 0.0))
    score = max(0.0, min(1.0, score))
    return ScoreResult(score, score >= 0.5, parsed)


def rubric_prompt(prompt: str, answer: str, rubric: str) -> str:
    return (
        "Score the answer against the rubric. Return only JSON with keys "
        '"score" (0 to 1), "rationale", and "flags".\n\n'
        f"PROMPT:\n{prompt}\n\nANSWER:\n{answer}\n\nRUBRIC:\n{rubric}"
    )


def pairwise_prompt(prompt: str, answer_a: str, answer_b: str, rubric: str) -> str:
    return (
        "Compare two anonymized model answers to the same task. Do not infer or mention model "
        "identity. Return only JSON with keys \"winner\" (A, B, or tie), \"rationale\", "
        '"scores" (object with numeric A and B values from 0 to 1), and "flags".\n\n'
        f"TASK:\n{prompt}\n\nRUBRIC:\n{rubric}\n\nANSWER A:\n{answer_a}\n\nANSWER B:\n{answer_b}"
    )


def parse_pairwise_judge_json(text: str) -> dict[str, Any]:
    parsed = parse_judge_json(text)
    winner = str(parsed.get("winner", "")).strip().lower()
    if winner in {"a", "answer_a", "answer a"}:
        parsed["winner"] = "A"
    elif winner in {"b", "answer_b", "answer b"}:
        parsed["winner"] = "B"
    elif winner in {"tie", "draw", "equal", "neither"}:
        parsed["winner"] = "tie"
    else:
        raise ValueError("pairwise judge winner must be A, B, or tie")
    scores = parsed.get("scores") or {}
    if isinstance(scores, dict):
        parsed["scores"] = {
            "A": _clamp_score(scores.get("A", scores.get("a", 0.0))),
            "B": _clamp_score(scores.get("B", scores.get("b", 0.0))),
        }
    else:
        parsed["scores"] = {"A": 0.0, "B": 0.0}
    return parsed


def _clamp_score(value: Any) -> float:
    return max(0.0, min(1.0, float(value or 0.0)))
