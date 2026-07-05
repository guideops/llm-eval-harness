from pathlib import Path

from harness.jobs import expected_rows, list_jobs, read_job
from harness.report.analytics import aggregate_by_model, aggregate_by_model_track, failure_rows, list_runs, summary
from harness.report.charts import write_charts


def test_analytics_summary_and_aggregation() -> None:
    rows = [
        {"model_name": "a", "track": "coding", "task_id": "t1", "score": 1.0, "passed": 1, "cost_usd": 0.2, "ttft_s": 0.1, "total_s": 1.0, "tokens_per_sec": 10},
        {"model_name": "a", "track": "reasoning", "task_id": "t2", "score": 0.0, "passed": 0, "cost_usd": 0.3, "ttft_s": 0.3, "total_s": 2.0, "tokens_per_sec": 20},
        {"model_name": "b", "track": "coding", "task_id": "t1", "score": 1.0, "passed": 1, "cost_usd": 0.1, "ttft_s": 0.2, "total_s": 1.5, "tokens_per_sec": 30},
    ]
    assert summary(rows)["tasks"] == 2
    agg = aggregate_by_model(rows)
    assert agg[0]["model_name"] == "b"
    assert agg[1]["pass_rate"] == 0.5
    assert agg[1]["cost_per_correct"] == 0.5
    assert agg[1]["score_stdev"] == 0.5
    failures = failure_rows(rows)
    assert len(failures) == 1
    assert failures[0]["model_name"] == "a"
    capabilities = aggregate_by_model_track(rows)
    assert capabilities[0]["track"] == "coding"
    assert capabilities[0]["avg_score"] == 1.0


def test_write_charts_includes_capability_radar_when_enough_tracks(tmp_path: Path) -> None:
    rows = []
    for model in ["a", "b"]:
        for index, track in enumerate(["coding", "reasoning", "showcase"]):
            rows.append(
                {
                    "model_name": model,
                    "track": track,
                    "task_id": f"{track}_task",
                    "score": 1.0 if model == "a" else index / 3,
                    "passed": 1,
                    "cost_usd": 0.1,
                    "ttft_s": 0.1,
                    "total_s": 1.0,
                    "tokens_per_sec": 10,
                }
            )

    charts = write_charts(rows, tmp_path)

    assert "capability_radar" in charts
    assert Path(charts["capability_radar"]).exists()


def test_list_runs_and_jobs_empty(tmp_path: Path) -> None:
    assert list_runs(tmp_path) == []
    assert list_jobs(tmp_path) == []
    assert read_job("missing", tmp_path) is None


def test_expected_rows_for_mock_smoke() -> None:
    assert expected_rows(Path("suites/smoke.yaml"), mock=True) == 12
    assert expected_rows(Path("suites/smoke.yaml"), mock=True, model_names=["gpt-4o-openrouter"]) == 3
