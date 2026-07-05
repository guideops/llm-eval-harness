from pathlib import Path

from typer.testing import CliRunner

from harness.cli import app
from harness.review import export_review_csv, export_review_html, load_human_labels, merge_review_csv_text, review_rows, review_summary
from harness.runner import run_suite


def test_review_export_and_merge_labels(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(Path("suites/smoke.yaml"), mock=True, run_id="review-run", runs_root=tmp_path)
    )

    review_path = export_review_csv(run_id, tmp_path)
    assert review_path.exists()
    rows = review_rows(run_id, tmp_path)
    assert len(rows) == 12

    row_id = rows[0]["row_id"]
    labels_path = merge_review_csv_text(
        run_id,
        f"row_id,human_score,human_pick,notes\n{row_id},0.5,x,manual spot check\n",
        tmp_path,
    )

    labels = load_human_labels(run_id, tmp_path)
    assert labels_path.exists()
    assert labels[row_id]["human_score"] == 0.5
    assert labels[row_id]["human_pick"] is True
    assert labels[row_id]["notes"] == "manual spot check"

    refreshed = {row["row_id"]: row for row in review_rows(run_id, tmp_path)}
    assert refreshed[row_id]["human_score"] == 0.5
    assert refreshed[row_id]["human_pick"] is True

    summary = review_summary(run_id, tmp_path)
    assert summary["total_labels"] == 1
    assert summary["scored_rows"] == 1
    assert summary["picked_rows"] == 1
    assert summary["models"][0]["human_avg_score"] == 0.5
    assert summary["models"][0]["notes"] == 1
    assert summary["picks"][0]["notes"] == "manual spot check"


def test_review_html_export(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="review-html",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )

    path = export_review_html(run_id, tmp_path)
    text = path.read_text(encoding="utf-8")

    assert path.name == "review.html"
    assert "Human Review Sheet" in text
    assert "gpt-4o-openrouter" in text
    assert "artifacts/" in text


def test_review_export_cli_html(tmp_path: Path, monkeypatch) -> None:
    import asyncio

    monkeypatch.chdir(tmp_path)
    run_id = asyncio.run(
        run_suite(
            Path(__file__).resolve().parents[1] / "suites" / "smoke.yaml",
            mock=True,
            run_id="review-cli-html",
            runs_root=Path("runs"),
            model_names=["gpt-4o-openrouter"],
        )
    )

    result = CliRunner().invoke(app, ["review-export", "--run", run_id, "--html"])

    assert result.exit_code == 0
    assert Path(result.output.strip()) == Path("runs") / run_id / "review.html"
    assert (tmp_path / "runs" / run_id / "review.html").exists()
