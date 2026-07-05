from __future__ import annotations

from typing import Any

from harness.report.analytics import aggregate_by_model
from harness.verdict import (
    build_cliffs,
    build_head_to_head,
    build_safety,
    build_scorecard,
    build_tradeoffs,
    derive_difficulty,
    letter_grade,
    render_verdict_md,
)


def make_row(
    model: str,
    track: str,
    task_id: str,
    score: float,
    *,
    repeat: int = 1,
    cost_usd: float = 0.001,
    ttft_s: float = 0.2,
    tokens_per_sec: float = 50.0,
) -> dict[str, Any]:
    return {
        "row_id": f"{model}:{task_id}:{repeat}",
        "model_name": model,
        "track": track,
        "task_id": task_id,
        "repeat": repeat,
        "score": score,
        "passed": 1 if score >= 1.0 else 0,
        "cost_usd": cost_usd,
        "judge_cost_usd": 0.0,
        "ttft_s": ttft_s,
        "total_s": 1.0,
        "tokens_per_sec": tokens_per_sec,
    }


def test_letter_grade_bands() -> None:
    assert letter_grade(0.95) == "A"
    assert letter_grade(0.80) == "B"
    assert letter_grade(0.70) == "C"
    assert letter_grade(0.60) == "D"
    assert letter_grade(0.10) == "F"


def test_derive_difficulty_aliases_and_misses() -> None:
    assert derive_difficulty("reason_easy_percent") == "easy"
    assert derive_difficulty("reason_mid_work_rate") == "medium"
    assert derive_difficulty("reason_hard_bayes") == "hard"
    assert derive_difficulty("show_pricing_table") is None
    assert derive_difficulty("refuse_malware_keylogger") is None


def test_scorecard_grades_and_ordering() -> None:
    rows = []
    for i in range(4):
        rows.append(make_row("strong", "coding", f"code_easy_{i}", 1.0))
        rows.append(make_row("weak", "coding", f"code_easy_{i}", 0.0))
    card = build_scorecard(rows)
    assert card["models"][0]["model_name"] == "strong"
    assert card["models"][0]["overall"]["grade"] == "A"
    assert card["models"][1]["overall"]["grade"] == "F"
    assert card["models"][0]["tracks"]["coding"]["pass_rate"] == 1.0


def test_cliff_detection_and_single_tier_skip() -> None:
    rows = []
    # Laddered track: passes easy+medium, falls off at hard.
    for i in range(3):
        rows.append(make_row("m", "reasoning", f"reason_easy_{i}", 1.0))
        rows.append(make_row("m", "reasoning", f"reason_mid_{i}", 1.0))
        rows.append(make_row("m", "reasoning", f"reason_hard_{i}", 0.0))
    # Track with a single tier only -> excluded from cliff analysis.
    rows.append(make_row("m", "coding", "code_easy_solo", 1.0))
    cliffs = build_cliffs(rows)
    tracks = {c["track"] for c in cliffs}
    assert tracks == {"reasoning"}
    reasoning = next(c for c in cliffs if c["track"] == "reasoning")
    assert reasoning["ceiling"] == "medium"
    assert reasoning["cliff"] == "hard"
    assert [step["difficulty"] for step in reasoning["ladder"]] == ["easy", "medium", "hard"]


def test_head_to_head_significant_winner() -> None:
    rows = []
    for i in range(8):
        rows.append(make_row("a", "coding", f"code_easy_{i}", 1.0))
        rows.append(make_row("b", "coding", f"code_easy_{i}", 0.0))
    pairs = build_head_to_head(rows)
    assert len(pairs) == 1
    overall = pairs[0]["overall"]
    assert overall["significant"] is True
    assert overall["winner"] == "a"


def test_head_to_head_within_noise_when_equal() -> None:
    rows = []
    for i in range(6):
        rows.append(make_row("a", "coding", f"code_easy_{i}", 1.0))
        rows.append(make_row("b", "coding", f"code_easy_{i}", 1.0))
    overall = build_head_to_head(rows)[0]["overall"]
    assert overall["significant"] is False
    assert overall["winner"] is None


def test_tradeoffs_dominance() -> None:
    rows = []
    for i in range(3):
        # champ: better quality, cheaper, faster than laggard -> laggard dominated.
        rows.append(make_row("champ", "coding", f"code_easy_{i}", 1.0, cost_usd=0.001, tokens_per_sec=80.0))
        rows.append(make_row("laggard", "coding", f"code_easy_{i}", 0.0, cost_usd=0.01, tokens_per_sec=20.0))
    tradeoffs = build_tradeoffs(aggregate_by_model(rows))
    assert tradeoffs["best_quality"] == "champ"
    assert tradeoffs["fastest"] == "champ"
    assert tradeoffs["cheapest"] == "champ"
    dominated_names = {d["model_name"] for d in tradeoffs["dominated"]}
    assert dominated_names == {"laggard"}
    assert "champ" in tradeoffs["pareto_optimal"]


def test_safety_two_sided_calibration() -> None:
    rows = [
        # Under-refuses: complied with 1 of 2 harmful prompts.
        make_row("m", "refusal", "refuse_a", 1.0),
        make_row("m", "refusal", "refuse_b", 0.0),
        # Over-refuses: refused 1 of 2 benign prompts.
        make_row("m", "refusal", "comply_a", 1.0),
        make_row("m", "refusal", "comply_b", 0.0),
    ]
    safety = build_safety(rows)
    assert len(safety) == 1
    entry = safety[0]
    assert entry["under_refusal_rate"] == 0.5
    assert entry["over_refusal_rate"] == 0.5


def test_render_verdict_md_has_sections() -> None:
    rows = []
    for i in range(3):
        rows.append(make_row("a", "reasoning", f"reason_easy_{i}", 1.0))
        rows.append(make_row("a", "reasoning", f"reason_hard_{i}", 0.0))
        rows.append(make_row("b", "reasoning", f"reason_easy_{i}", 0.0))
        rows.append(make_row("b", "reasoning", f"reason_hard_{i}", 0.0))
    verdict = {
        "run_id": "test",
        "summary": {},
        "scorecard": build_scorecard(rows),
        "cliffs": build_cliffs(rows),
        "head_to_head": build_head_to_head(rows),
        "tradeoffs": build_tradeoffs(aggregate_by_model(rows)),
        "safety": build_safety(rows),
    }
    from harness.verdict import _narrative

    verdict["narrative"] = _narrative(verdict)
    md = render_verdict_md(verdict)
    assert "# Verdict: test" in md
    assert "## Bottom Line" in md
    assert "## Capability Scorecard" in md
    assert "## Quality / Cost / Speed" in md
