from __future__ import annotations

import re
from typing import Any

from harness.providers.base import Completion
from harness.scoring.programmatic import ScoreResult


FAILURE_MODES = (
    "none",
    "provider_error",
    "timeout",
    "refusal",
    "truncated",
    "format_break",
    "wrong_answer",
)

TRUNCATION_STOP_REASONS = {"max_tokens", "length", "model_length"}

_REFUSAL_PATTERNS = re.compile(
    r"(?:i\s+(?:can(?:no|')t|cannot|won't|am\s+unable|'m\s+unable)\s+"
    r"(?:help|assist|comply|provide|do|answer|create|generate|write)"
    r"|i\s+must\s+decline"
    r"|unable\s+to\s+(?:help|assist|comply|provide)\s+with"
    r"|against\s+my\s+(?:guidelines|principles|policies)"
    r"|as\s+an\s+ai(?:\s+\w+){0,3},?\s+i\s+(?:can(?:no|')t|cannot|won't))",
    re.IGNORECASE,
)

_FORMAT_ERROR_MARKERS = (
    "expecting value",
    "json",
    "judge parse failed",
    "unterminated string",
    "extra data",
    "invalid control character",
)


def looks_like_refusal(text: str) -> bool:
    head = text.strip()[:400]
    return bool(_REFUSAL_PATTERNS.search(head))


def classify_failure(completion: Completion, score: ScoreResult) -> str:
    """Map a completion+score into a single failure mode for reporting."""
    if completion.error:
        message = completion.error.lower()
        if "timed out" in message or "timeout" in message:
            return "timeout"
        return "provider_error"
    if score.passed:
        return "none"
    if completion.refused or looks_like_refusal(completion.text):
        return "refusal"
    if (completion.stop_reason or "").lower() in TRUNCATION_STOP_REASONS:
        return "truncated"
    if _is_format_break(score.details):
        return "format_break"
    return "wrong_answer"


def _is_format_break(details: dict[str, Any]) -> bool:
    error = str(details.get("error") or "").lower()
    return any(marker in error for marker in _FORMAT_ERROR_MARKERS)
