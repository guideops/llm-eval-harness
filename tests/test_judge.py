import json
from pathlib import Path

from harness.runner import run_suite
from harness.scoring.judge import parse_judge_json, parse_pairwise_judge_json, score_from_judge_json
from harness.store import RunStore


def test_parse_judge_json_from_wrapped_text() -> None:
    parsed = parse_judge_json('Here: {"score": 0.75, "rationale": "ok", "flags": []}')
    assert parsed["score"] == 0.75


def test_score_from_judge_json_clamps() -> None:
    result = score_from_judge_json('{"score": 2, "rationale": "too high"}')
    assert result.score == 1.0


def test_parse_pairwise_judge_json_normalizes_winner_and_scores() -> None:
    parsed = parse_pairwise_judge_json('{"winner": "answer b", "scores": {"a": -1, "b": 2}}')
    assert parsed["winner"] == "B"
    assert parsed["scores"] == {"A": 0.0, "B": 1.0}


def test_mock_run_can_score_with_judge(tmp_path: Path) -> None:
    import asyncio

    suite = tmp_path / "judge-suite.yaml"
    suite.write_text(
        """
name: judge-smoke
repeats: 1
models:
  - gpt-4o-openrouter
tasks:
  - id: answer_quality
    track: instruction
    prompt: Explain why cache hits matter.
    scorer: judge
    rubric: Award high scores for a clear and concise explanation.
""",
        encoding="utf-8",
    )

    run_id = asyncio.run(run_suite(suite, mock=True, run_id="judge-run", runs_root=tmp_path))
    row = RunStore.open_existing(run_id, tmp_path).rows()[0]
    raw = json.loads(Path(row["raw_path"]).read_text(encoding="utf-8"))

    assert row["score"] == 0.8
    assert row["passed"] == 1
    assert raw["raw"]["score_details"]["judge_model"] == "claude-opus-4-8-native"
    assert raw["raw"]["score_details"]["rationale"] == "Mock judge accepted the answer."
