from pathlib import Path

from harness.providers.base import Completion
from harness.report.brief import build_brief
from harness.scoring.programmatic import ScoreResult
from harness.store import RunStore


def test_build_brief_writes_video_outline(tmp_path: Path) -> None:
    store = RunStore("brief-run", tmp_path)
    store.save(
        row_id="pass-row",
        suite="s",
        task_id="math",
        track="reasoning",
        model_name="model-a",
        model_id="model-a",
        provider="mock",
        repeat=1,
        effort=None,
        completion=Completion(text="42", cost_usd=0.1, ttft_s=0.1, tokens_per_sec=10),
        score=ScoreResult(1.0, True),
    )
    store.save(
        row_id="fail-row",
        suite="s",
        task_id="strict_json",
        track="instruction",
        model_name="model-a",
        model_id="model-a",
        provider="mock",
        repeat=1,
        effort=None,
        completion=Completion(text="not json", cost_usd=0.1, ttft_s=0.2, tokens_per_sec=5),
        score=ScoreResult(0.0, False),
    )

    path = build_brief("brief-run", tmp_path)
    text = path.read_text(encoding="utf-8")

    assert path.exists()
    assert "LLM Eval Brief: brief-run" in text
    assert "Top model by average score" in text
    assert "strict_json" in text
    assert "Suggested Video Beats" in text
