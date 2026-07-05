from pathlib import Path

from harness.report.analytics import compare_runs, write_run_comparison
from harness.report.delta_brief import build_delta_brief, render_delta_brief
from harness.scoring.programmatic import ScoreResult
from harness.providers.base import Completion
from harness.store import RunStore


def _write_row(root: Path, run_id: str, score: float) -> None:
    store = RunStore(run_id, root)
    store.save(
        row_id=f"{run_id}-row",
        suite="s",
        task_id="task",
        track="reasoning",
        model_name="model",
        model_id="model-id",
        provider="mock",
        repeat=1,
        effort=None,
        completion=Completion(text=str(score), cost_usd=0.1),
        score=ScoreResult(score, score >= 0.5),
    )


def test_compare_runs_marks_improvement_and_exports(tmp_path: Path) -> None:
    _write_row(tmp_path, "base", 0.0)
    _write_row(tmp_path, "candidate", 1.0)

    comparison = compare_runs("base", "candidate", tmp_path)
    paths = write_run_comparison("base", "candidate", tmp_path)

    assert comparison["summary_delta"]["avg_score"] == 1.0
    assert comparison["rows"][0]["status"] == "improvement"
    assert comparison["improvements"][0]["delta_score"] == 1.0
    assert paths["json"].exists()
    assert paths["csv"].exists()

    brief = build_delta_brief("base", "candidate", tmp_path)
    text = brief.read_text(encoding="utf-8")
    assert brief.exists()
    assert "# Run Delta Brief: candidate vs base" in text
    assert "Average score: +1.000" in text
    assert "Biggest Improvements" in text


def test_render_delta_brief_handles_flat_comparison() -> None:
    text = render_delta_brief(
        {
            "base_run_id": "base",
            "candidate_run_id": "candidate",
            "summary_delta": {"avg_score": 0.0, "passed": 0, "total_cost": 0.0, "rows": 0},
            "rows": [],
            "improvements": [],
            "regressions": [],
        }
    )

    assert "aggregate quality was flat" in text
    assert "No matched model rows" in text
