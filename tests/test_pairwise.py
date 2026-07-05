import json
from pathlib import Path

from harness.jobs import expected_pairwise_comparisons, pairwise_progress
from harness.pairwise import judge_showcase_run_sync, load_pairwise, pairwise_csv_path, pairwise_leaderboard
from harness.runner import run_suite


def test_mock_pairwise_showcase_judging_writes_sidecars(tmp_path: Path) -> None:
    import asyncio

    suite = tmp_path / "pairwise-suite.yaml"
    suite.write_text(
        """
name: pairwise-smoke
repeats: 1
models:
  - gpt-4o-openrouter
  - north-mini-code-free-openrouter
tasks:
  - id: mini_app
    track: showcase
    prompt: Build a single-file HTML counter app.
    scorer: constraints
    constraints:
      contains:
        - <html
""",
        encoding="utf-8",
    )
    run_id = asyncio.run(run_suite(suite, mock=True, run_id="pairwise-run", runs_root=tmp_path))
    assert expected_pairwise_comparisons(run_id, tmp_path) == 1

    path = judge_showcase_run_sync(run_id, suite, runs_root=tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    progress = pairwise_progress(run_id, 1, tmp_path)

    assert path.exists()
    assert pairwise_csv_path(run_id, tmp_path).exists()
    assert progress["completed"] == 1
    assert progress["fraction"] == 1.0
    assert data["judge_model"] == "claude-opus-4-8-native"
    assert len(data["comparisons"]) == 1
    assert len(data["comparisons"][0]["judgments"]) == 2
    assert data["comparisons"][0]["status"] == "tie_or_conflict"
    assert data["comparisons"][0]["winner"] == "tie"
    leaderboard = load_pairwise(run_id, tmp_path)["leaderboard"]
    assert leaderboard
    assert all("elo_rating" in item for item in leaderboard)


def test_pairwise_leaderboard_includes_elo_for_wins_ties_and_errors() -> None:
    leaderboard = pairwise_leaderboard(
        [
            {
                "comparison_id": "01",
                "model_a": "alpha",
                "model_b": "beta",
                "winner": "alpha",
                "status": "resolved",
            },
            {
                "comparison_id": "02",
                "model_a": "alpha",
                "model_b": "gamma",
                "winner": "tie",
                "status": "tie_or_conflict",
            },
            {
                "comparison_id": "03",
                "model_a": "beta",
                "model_b": "gamma",
                "winner": "tie",
                "status": "error",
            },
        ]
    )
    by_model = {item["model_name"]: item for item in leaderboard}

    assert by_model["alpha"]["elo_rating"] > 1000
    assert by_model["beta"]["elo_rating"] < 1000
    assert by_model["gamma"]["elo_rating"] < by_model["alpha"]["elo_rating"]
    assert by_model["beta"]["comparisons"] == 2
    assert by_model["beta"]["elo_delta"] == by_model["beta"]["elo_rating"] - 1000


def test_mock_pairwise_accepts_multiple_judge_models(tmp_path: Path) -> None:
    import asyncio

    suite = tmp_path / "multi-judge-suite.yaml"
    suite.write_text(
        """
name: multi-judge-smoke
repeats: 1
models:
  - gpt-4o-openrouter
  - north-mini-code-free-openrouter
tasks:
  - id: mini_app
    track: showcase
    prompt: Build a single-file HTML counter app.
    scorer: constraints
    constraints:
      contains:
        - <html
""",
        encoding="utf-8",
    )
    run_id = asyncio.run(run_suite(suite, mock=True, run_id="multi-judge-run", runs_root=tmp_path))

    path = judge_showcase_run_sync(
        run_id,
        suite,
        runs_root=tmp_path,
        judge_model_names=["claude-opus-4-8-native", "claude-sonnet-5-native"],
    )
    data = json.loads(path.read_text(encoding="utf-8"))
    comparison = data["comparisons"][0]

    assert data["judge_models"] == ["claude-opus-4-8-native", "claude-sonnet-5-native"]
    assert comparison["judge_models"] == ["claude-opus-4-8-native", "claude-sonnet-5-native"]
    assert len(comparison["judgments"]) == 4
    assert {item["judge_model"] for item in comparison["judgments"]} == {
        "claude-opus-4-8-native",
        "claude-sonnet-5-native",
    }
