from __future__ import annotations

import json
from pathlib import Path

from harness.providers.base import Completion
from harness.scoring.programmatic import ScoreResult
from harness.store import RunStore
from harness.longitudinal import (
    index_run,
    load_baselines,
    load_history,
    pin_baseline,
    regression_check,
    render_regression_md,
    timeline,
)


def make_run(
    runs_root: Path,
    run_id: str,
    suite: str,
    created_at: str,
    rows: list[tuple[str, str, int, float, float, str]],
    mock: bool = False,
) -> None:
    """rows: (model, task_id, repeat, score, cost, fingerprint)."""
    store = RunStore(run_id, runs_root)
    for model, task_id, repeat, score, cost, fp in rows:
        completion = Completion(text="x", cost_usd=cost, ttft_s=0.2, total_s=1.0, tokens_per_sec=50.0)
        result = ScoreResult(score, score >= 1.0)
        store.save(
            row_id=f"{run_id}-{model}-{task_id}-{repeat}",
            suite=suite,
            task_id=task_id,
            track="coding",
            model_name=model,
            model_id=f"{model}-id",
            provider="mock",
            repeat=repeat,
            effort=None,
            completion=completion,
            score=result,
            task_fingerprint=fp,
        )
    (runs_root / run_id / "run.json").write_text(
        json.dumps({"run_id": run_id, "created_at_utc": created_at, "suite": {"name": suite}, "mock": mock}),
        encoding="utf-8",
    )
    store.export_all()  # triggers indexing


def _tasks(model: str, score: float, cost: float, n: int, fp: str = "fp") -> list[tuple[str, str, int, float, float, str]]:
    return [(model, f"code_task_{i}", 1, score, cost, f"{fp}_{i}") for i in range(n)]


def test_export_all_indexes_and_excludes_mock(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    make_run(runs_root, "r1", "smoke", "2026-01-01T00:00:00+00:00", _tasks("a", 1.0, 0.001, 3))
    make_run(runs_root, "r_mock", "smoke", "2026-01-02T00:00:00+00:00", _tasks("a", 0.0, 0.001, 3), mock=True)

    history = load_history(runs_root)
    assert {row["run_id"] for row in history} == {"r1"}
    assert all(row["model_name"] == "a" for row in history)
    with_mock = load_history(runs_root, include_mock=True)
    assert {row["run_id"] for row in with_mock} == {"r1", "r_mock"}


def test_index_aggregates_repeats(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    rows = [
        ("a", "code_task_0", 1, 1.0, 0.002, "fp0"),
        ("a", "code_task_0", 2, 0.0, 0.004, "fp0"),
    ]
    make_run(runs_root, "r1", "smoke", "2026-01-01T00:00:00+00:00", rows)
    history = load_history(runs_root)
    assert len(history) == 1
    row = history[0]
    assert row["repeats"] == 2
    assert row["score"] == 0.5
    assert abs(row["cost_usd"] - 0.003) < 1e-9


def test_timeline_orders_and_series(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    make_run(runs_root, "r1", "smoke", "2026-01-01T00:00:00+00:00", _tasks("a", 0.0, 0.001, 4))
    make_run(runs_root, "r2", "smoke", "2026-01-02T00:00:00+00:00", _tasks("a", 1.0, 0.001, 4))
    tl = timeline("smoke", runs_root)
    assert tl["runs"] == ["r1", "r2"]
    series = tl["models"]["a"]
    assert [p["avg_score"] for p in series] == [0.0, 1.0]


def test_regression_detects_significant_drop(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    make_run(runs_root, "base", "smoke", "2026-01-01T00:00:00+00:00", _tasks("a", 1.0, 0.001, 8))
    make_run(runs_root, "cand", "smoke", "2026-01-02T00:00:00+00:00", _tasks("a", 0.0, 0.001, 8))
    result = regression_check("smoke", runs_root)
    assert result["baseline_run_id"] == "base"
    assert result["candidate_run_id"] == "cand"
    assert result["has_regression"] is True
    assert result["regressions"][0]["model_name"] == "a"
    assert result["regressions"][0]["delta"] < 0


def test_regression_stable_when_equal(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    make_run(runs_root, "base", "smoke", "2026-01-01T00:00:00+00:00", _tasks("a", 1.0, 0.001, 6))
    make_run(runs_root, "cand", "smoke", "2026-01-02T00:00:00+00:00", _tasks("a", 1.0, 0.001, 6))
    result = regression_check("smoke", runs_root)
    assert result["has_regression"] is False
    assert result["models"][0]["verdict"] == "stable"


def test_pin_baseline_overrides_previous(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    make_run(runs_root, "old", "smoke", "2026-01-01T00:00:00+00:00", _tasks("a", 1.0, 0.001, 6))
    make_run(runs_root, "mid", "smoke", "2026-01-02T00:00:00+00:00", _tasks("a", 0.0, 0.001, 6))
    make_run(runs_root, "new", "smoke", "2026-01-03T00:00:00+00:00", _tasks("a", 0.0, 0.001, 6))
    pin_baseline("smoke", "old", runs_root)
    assert load_baselines(runs_root)["smoke"] == "old"
    result = regression_check("smoke", runs_root)
    assert result["baseline_run_id"] == "old"
    assert result["candidate_run_id"] == "new"
    assert result["has_regression"] is True


def test_fingerprint_mismatch_skipped(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    base = [("a", "code_task_0", 1, 1.0, 0.001, "fp_original")]
    cand = [("a", "code_task_0", 1, 0.0, 0.001, "fp_edited")]
    make_run(runs_root, "base", "smoke", "2026-01-01T00:00:00+00:00", base)
    make_run(runs_root, "cand", "smoke", "2026-01-02T00:00:00+00:00", cand)
    result = regression_check("smoke", runs_root)
    assert {(m["model_name"], m["task_id"]) for m in result["fingerprint_mismatches"]} == {("a", "code_task_0")}
    assert result["models"] == []


def test_cost_regression_flag(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    make_run(runs_root, "base", "smoke", "2026-01-01T00:00:00+00:00", _tasks("a", 1.0, 0.001, 6))
    make_run(runs_root, "cand", "smoke", "2026-01-02T00:00:00+00:00", _tasks("a", 1.0, 0.005, 6))
    result = regression_check("smoke", runs_root)
    model = result["models"][0]
    assert model["cost_regression"] is True
    assert model["score_regression"] is False
    assert model["verdict"] == "cost regression"


def test_render_regression_md_sections(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    make_run(runs_root, "base", "smoke", "2026-01-01T00:00:00+00:00", _tasks("a", 1.0, 0.001, 8))
    make_run(runs_root, "cand", "smoke", "2026-01-02T00:00:00+00:00", _tasks("a", 0.0, 0.001, 8))
    md = render_regression_md(regression_check("smoke", runs_root))
    assert "# Regression Check: smoke" in md
    assert "REGRESSION" in md
    assert "## Per-Model" in md


def test_index_run_direct(tmp_path: Path) -> None:
    runs_root = tmp_path / "runs"
    make_run(runs_root, "r1", "smoke", "2026-01-01T00:00:00+00:00", _tasks("a", 1.0, 0.001, 3))
    # Re-indexing is idempotent (insert or replace on the primary key).
    count = index_run("r1", runs_root)
    assert count == 3
    assert len(load_history(runs_root)) == 3
