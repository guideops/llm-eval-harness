from pathlib import Path

from typer.testing import CliRunner

from harness.cli import app
from harness.runner import run_suite
from harness.transcripts import export_transcripts_html, export_transcripts_markdown


def test_export_transcripts_markdown_and_html(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="transcripts-run",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )

    md = export_transcripts_markdown(run_id, tmp_path)
    html = export_transcripts_html(run_id, tmp_path)

    assert md.exists()
    assert html.exists()
    assert "Prompt" in md.read_text(encoding="utf-8")
    assert "Output" in html.read_text(encoding="utf-8")
    assert "gpt-4o-openrouter" in html.read_text(encoding="utf-8")


def test_transcripts_export_cli_html(tmp_path: Path, monkeypatch) -> None:
    import asyncio

    monkeypatch.chdir(tmp_path)
    run_id = asyncio.run(
        run_suite(
            Path(__file__).resolve().parents[1] / "suites" / "smoke.yaml",
            mock=True,
            run_id="transcripts-cli",
            runs_root=Path("runs"),
            model_names=["gpt-4o-openrouter"],
        )
    )

    result = CliRunner().invoke(app, ["transcripts-export", "--run", run_id, "--html"])

    assert result.exit_code == 0
    assert Path(result.output.strip()) == Path("runs") / run_id / "transcripts.html"
    assert (tmp_path / "runs" / run_id / "transcripts.html").exists()
