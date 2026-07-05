from pathlib import Path
import zipfile

from typer.testing import CliRunner

from harness.bundle import prepare_bundle
from harness.cli import app
from harness.runner import run_suite


def test_prepare_bundle_includes_review_html(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="bundle-run",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )

    paths = prepare_bundle(run_id, tmp_path)

    assert paths["bundle"].exists()
    assert paths["review_csv"].exists()
    assert paths["review_html"].exists()
    assert paths["transcripts_md"].exists()
    assert paths["transcripts_html"].exists()
    assert paths["failures_md"].exists()
    assert paths["failures_html"].exists()
    assert paths["report"].exists()
    assert paths["brief"].exists()
    with zipfile.ZipFile(paths["bundle"]) as zf:
        names = set(zf.namelist())
    assert f"{run_id}/review.html" in names
    assert f"{run_id}/review.csv" in names
    assert f"{run_id}/transcripts.md" in names
    assert f"{run_id}/transcripts.html" in names
    assert f"{run_id}/failures.md" in names
    assert f"{run_id}/failures.html" in names
    assert f"{run_id}/report.html" in names
    assert f"{run_id}/brief.md" in names


def test_bundle_cli_prepares_companion_files(tmp_path: Path, monkeypatch) -> None:
    import asyncio

    monkeypatch.chdir(tmp_path)
    run_id = asyncio.run(
        run_suite(
            Path(__file__).resolve().parents[1] / "suites" / "smoke.yaml",
            mock=True,
            run_id="bundle-cli",
            runs_root=Path("runs"),
            model_names=["gpt-4o-openrouter"],
        )
    )

    result = CliRunner().invoke(app, ["bundle", "--run", run_id])

    assert result.exit_code == 0
    assert Path(result.output.strip()) == Path("runs") / f"{run_id}.zip"
    assert (tmp_path / "runs" / run_id / "review.html").exists()
    assert (tmp_path / "runs" / run_id / "transcripts.html").exists()
    assert (tmp_path / "runs" / run_id / "failures.html").exists()
