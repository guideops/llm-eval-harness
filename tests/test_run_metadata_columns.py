from pathlib import Path

from harness.report.analytics import compare_runs, run_analytics
from harness.runner import make_run_id, run_suite, task_fingerprint
from harness.config import TaskSpec
from harness.store import RunStore


def test_run_rows_carry_taxonomy_columns(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="taxonomy-run",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )
    rows = RunStore.open_existing(run_id, tmp_path).rows()
    assert rows
    for row in rows:
        assert row["failure_mode"] == "none"
        assert row["stop_reason"] == "end_turn"
        assert row["task_fingerprint"]
        assert row["judge_cost_usd"] == 0.0


def test_make_run_id_unique() -> None:
    assert make_run_id() != make_run_id()


def test_task_fingerprint_changes_with_prompt() -> None:
    a = TaskSpec(id="t", track="reasoning", prompt="What is 6*7?", scorer="numeric", gold=42)
    b = a.model_copy(update={"prompt": "What is 6*8?"})
    assert task_fingerprint(a) != task_fingerprint(b)


def test_compare_runs_reports_deltas_and_fingerprints(tmp_path: Path) -> None:
    import asyncio

    base = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="cmp-base",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )
    candidate = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="cmp-cand",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )
    data = compare_runs(base, candidate, tmp_path)
    assert data["fingerprint_mismatches"] == []
    deltas = data["model_deltas"]
    assert len(deltas) == 1
    assert deltas[0]["model_name"] == "gpt-4o-openrouter"
    assert deltas[0]["significant"] is False


def test_analytics_include_failure_modes_and_judge_cost(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/failure_gallery.yaml"),
            mock=True,
            run_id="modes-run",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )
    data = run_analytics(run_id, tmp_path)
    assert "judge_cost" in data["summary"]
    assert isinstance(data["failure_modes"], list)
    assert data["failure_modes"], "failure gallery should produce non-none failure modes"
    leaderboard = data["models"][0]
    assert "score_ci_low" in leaderboard
    assert "judge_cost_usd" in leaderboard
