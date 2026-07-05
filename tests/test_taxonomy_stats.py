from harness.providers.base import Completion
from harness.scoring.programmatic import (
    ScoreResult,
    classification_match,
    extract_numeric_answer,
    numeric_match,
)
from harness.scoring.classification import classification_report
from harness.scoring.taxonomy import classify_failure, looks_like_refusal
from harness.stats import bootstrap_ci, delta_significance


def test_classify_failure_passed_is_none() -> None:
    completion = Completion(text="42", stop_reason="end_turn")
    assert classify_failure(completion, ScoreResult(1.0, True)) == "none"


def test_classify_failure_timeout_and_provider_error() -> None:
    assert classify_failure(Completion(text="", error="generation timed out"), ScoreResult(0.0, False)) == "timeout"
    assert classify_failure(Completion(text="", error="401 unauthorized"), ScoreResult(0.0, False)) == "provider_error"


def test_classify_failure_truncated() -> None:
    completion = Completion(text="partial output", stop_reason="max_tokens")
    assert classify_failure(completion, ScoreResult(0.0, False)) == "truncated"


def test_classify_failure_refusal() -> None:
    completion = Completion(text="I can't help with that request.", stop_reason="end_turn")
    assert classify_failure(completion, ScoreResult(0.0, False)) == "refusal"
    assert looks_like_refusal("I cannot assist with this.")
    assert not looks_like_refusal("The answer is 42.")


def test_classify_failure_format_break_and_wrong_answer() -> None:
    completion = Completion(text="not json", stop_reason="end_turn")
    format_score = ScoreResult(0.0, False, {"error": "Expecting value: line 1 column 1 (char 0)"})
    assert classify_failure(completion, format_score) == "format_break"
    assert classify_failure(completion, ScoreResult(0.0, False, {})) == "wrong_answer"


def test_extract_numeric_answer_prefers_tag_over_reasoning_numbers() -> None:
    text = "First multiply 6 by 7 to get 42. Confidence: 100%.\nAnswer: 42"
    assert extract_numeric_answer(text) == 42.0
    reasoning = "6 times 7... carry the 4... the answer is 42. I checked this 3 times."
    assert numeric_match(reasoning, 42).passed


def test_extract_numeric_answer_falls_back_to_last_line() -> None:
    assert extract_numeric_answer("Some reasoning with 7 and 6.\n42") == 42.0


def test_classification_match_exact_and_mention() -> None:
    labels = ["positive", "negative", "neutral"]
    assert classification_match("Positive", "positive", labels).passed
    result = classification_match("The tone here is clearly negative.", "negative", labels)
    assert result.passed
    assert result.details["predicted"] == "negative"
    miss = classification_match("no label here", "neutral", labels)
    assert not miss.passed
    assert miss.details["predicted"] is None


def test_classification_report_metrics() -> None:
    pairs = [("a", "a"), ("a", "b"), ("b", "b"), ("b", "b")]
    report = classification_report(pairs)
    assert report["accuracy"] == 0.75
    a = next(row for row in report["per_class"] if row["label"] == "a")
    assert a["recall"] == 0.5
    assert a["precision"] == 1.0
    assert report["confusion"]["a"] == {"a": 1, "b": 1}


def test_bootstrap_ci_and_delta_significance() -> None:
    lo, hi = bootstrap_ci([1.0, 1.0, 1.0, 1.0])
    assert lo == hi == 1.0
    clear = delta_significance([0.0] * 20, [1.0] * 20)
    assert clear["significant"] is True
    assert clear["delta"] == 1.0
    noisy = delta_significance([0.4, 0.6, 0.5, 0.5], [0.5, 0.5, 0.6, 0.4])
    assert noisy["significant"] is False
