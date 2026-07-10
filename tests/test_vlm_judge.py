import asyncio
import json
from pathlib import Path

from harness.runner import run_suite
from harness.showcase.vlm_judge import (
    judge_screenshots_run_sync,
    load_vlm_judge,
    vlm_judge_csv_path,
    vlm_leaderboard,
    vlm_rubric_prompt,
)


SUITE_YAML = """
name: vlm-smoke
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
"""


def _mock_run(tmp_path: Path, run_id: str = "vlm-run") -> tuple[str, Path]:
    suite = tmp_path / "vlm-suite.yaml"
    suite.write_text(SUITE_YAML, encoding="utf-8")
    return asyncio.run(run_suite(suite, mock=True, run_id=run_id, runs_root=tmp_path)), suite


def test_mock_vlm_judging_writes_sidecars(tmp_path: Path) -> None:
    run_id, suite = _mock_run(tmp_path)
    path = judge_screenshots_run_sync(run_id, suite, runs_root=tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))

    assert path.exists()
    assert vlm_judge_csv_path(run_id, tmp_path).exists()
    assert data["judge_model"] == "claude-opus-4-8-native"
    assert len(data["judgments"]) == 2
    for item in data["judgments"]:
        assert item["error"] is None
        assert 0.0 <= item["score"] <= 1.0
    leaderboard = data["leaderboard"]
    assert len(leaderboard) == 2
    assert all(item["avg_visual_score"] is not None for item in leaderboard)


def test_vlm_judging_reuses_cached_judgments(tmp_path: Path) -> None:
    run_id, suite = _mock_run(tmp_path)
    judge_screenshots_run_sync(run_id, suite, runs_root=tmp_path)
    first = load_vlm_judge(run_id, tmp_path)
    judge_screenshots_run_sync(run_id, suite, runs_root=tmp_path)
    second = load_vlm_judge(run_id, tmp_path)
    assert first["judgments"] == second["judgments"]


def test_vlm_leaderboard_separates_errors() -> None:
    leaderboard = vlm_leaderboard(
        [
            {"model_name": "alpha", "score": 0.8, "flags": ["unstyled"], "judge_cost_usd": 0.01},
            {"model_name": "alpha", "score": 0.6, "flags": [], "judge_cost_usd": 0.01},
            {"model_name": "beta", "score": None, "error": "render failed", "judge_cost_usd": 0.0},
        ]
    )
    by_name = {item["model_name"]: item for item in leaderboard}
    assert by_name["alpha"]["judged"] == 2
    assert abs(by_name["alpha"]["avg_visual_score"] - 0.7) < 1e-9
    assert by_name["alpha"]["flags"] == {"unstyled": 1}
    assert by_name["beta"]["errors"] == 1
    assert by_name["beta"]["avg_visual_score"] is None
    assert leaderboard[0]["model_name"] == "alpha"


def test_verdict_includes_showcase_lens_after_vlm_judging(tmp_path: Path) -> None:
    from harness.verdict import build_verdict

    run_id, suite = _mock_run(tmp_path)
    before = build_verdict(run_id, tmp_path)
    assert before["showcase"] is None

    judge_screenshots_run_sync(run_id, suite, runs_root=tmp_path)
    verdict = build_verdict(run_id, tmp_path)
    lens = verdict["showcase"]
    assert lens is not None
    assert lens["visual_judge_model"] == "claude-opus-4-8-native"
    assert len(lens["visual"]) == 2
    assert any("Best-looking showcase output" in bullet for bullet in verdict["narrative"])
    verdict_md = (tmp_path / run_id / "verdict.md").read_text(encoding="utf-8")
    assert "Showcase Lens" in verdict_md


def test_launch_vlm_judge_job_completes(tmp_path: Path) -> None:
    import time

    from harness.jobs import launch_vlm_judge, read_job

    run_id, suite = _mock_run(tmp_path)
    job_id = launch_vlm_judge(run_id, suite, runs_root=tmp_path)
    deadline = time.time() + 30
    job = read_job(job_id, tmp_path)
    while job and job["state"] == "running" and time.time() < deadline:
        time.sleep(0.2)
        job = read_job(job_id, tmp_path)
    assert job is not None
    assert job["state"] == "completed", job.get("error")
    assert job["kind"] == "vlm_judge"
    assert load_vlm_judge(run_id, tmp_path) is not None


def test_vlm_rubric_prompt_mentions_flags_and_task() -> None:
    prompt = vlm_rubric_prompt("Build a chart.", None)
    assert "Build a chart." in prompt
    assert "blank_page" in prompt
    assert '"score"' in prompt
