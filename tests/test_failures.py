from pathlib import Path

from typer.testing import CliRunner

from harness.cli import app
from harness.failures import export_failures_html, export_failures_markdown
from harness.runner import run_suite


def test_export_failures_markdown_and_html(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/failure_gallery.yaml"),
            mock=True,
            run_id="failures-run",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )

    md = export_failures_markdown(run_id, tmp_path)
    html = export_failures_html(run_id, tmp_path)

    assert md.exists()
    assert html.exists()
    assert "Failure Gallery" in md.read_text(encoding="utf-8")
    assert "gpt-4o-openrouter" in html.read_text(encoding="utf-8")


def test_failures_export_cli_html(tmp_path: Path, monkeypatch) -> None:
    import asyncio

    monkeypatch.chdir(tmp_path)
    run_id = asyncio.run(
        run_suite(
            Path(__file__).resolve().parents[1] / "suites" / "failure_gallery.yaml",
            mock=True,
            run_id="failures-cli",
            runs_root=Path("runs"),
            model_names=["gpt-4o-openrouter"],
        )
    )

    result = CliRunner().invoke(app, ["failures-export", "--run", run_id, "--html"])

    assert result.exit_code == 0
    assert Path(result.output.strip()) == Path("runs") / run_id / "failures.html"
    assert (tmp_path / "runs" / run_id / "failures.html").exists()
