from pathlib import Path

from typer.testing import CliRunner

from harness.cli import app
from harness.failures import export_failures_html, export_failures_markdown
from harness.report.brief import build_brief
from harness.report.static_html import build_report
from harness.run_check import check_run, repair_run_exports
from harness.runner import run_suite
from harness.store import RunStore
from harness.transcripts import export_transcripts_html, export_transcripts_markdown


def test_check_run_healthy_after_report_and_brief(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="check-healthy",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )
    build_report(run_id, tmp_path)
    build_brief(run_id, tmp_path)
    export_transcripts_markdown(run_id, tmp_path)
    export_transcripts_html(run_id, tmp_path)
    export_failures_markdown(run_id, tmp_path)
    export_failures_html(run_id, tmp_path)

    result = check_run(run_id, tmp_path)

    assert result["ok"] is True
    assert result["actual_rows"] == 3
    assert result["missing_exports"] == []


def test_check_run_flags_missing_raw_file(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="check-damaged",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )
    row = RunStore.open_existing(run_id, tmp_path).rows()[0]
    Path(row["raw_path"]).unlink()

    result = check_run(run_id, tmp_path)

    assert result["ok"] is False
    assert result["missing_raw"][0]["row_id"] == row["row_id"]
    assert any("missing raw" in error for error in result["errors"])


def test_run_check_cli_json(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="check-cli",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )

    result = CliRunner().invoke(
        app,
        ["run-check", "--run", run_id, "--runs-root", str(tmp_path), "--json"],
    )

    assert result.exit_code == 0
    assert '"actual_rows": 3' in result.output


def test_repair_run_exports_regenerates_missing_files(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="check-repair",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )
    before = check_run(run_id, tmp_path)
    repaired = repair_run_exports(run_id, tmp_path)
    after = check_run(run_id, tmp_path)

    assert "report.html" in before["missing_exports"]
    assert Path(repaired["report"]).exists()
    assert Path(repaired["brief"]).exists()
    assert Path(repaired["transcripts_md"]).exists()
    assert Path(repaired["transcripts_html"]).exists()
    assert Path(repaired["failures_md"]).exists()
    assert Path(repaired["failures_html"]).exists()
    assert after["ok"] is True
    assert after["missing_exports"] == []


def test_run_check_cli_repair(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="check-cli-repair",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )

    result = CliRunner().invoke(
        app,
        ["run-check", "--run", run_id, "--runs-root", str(tmp_path), "--repair"],
    )

    assert result.exit_code == 0
    assert "repaired:" in result.output
    assert (tmp_path / run_id / "report.html").exists()
    assert (tmp_path / run_id / "brief.md").exists()
    assert (tmp_path / run_id / "transcripts.html").exists()
    assert (tmp_path / run_id / "failures.html").exists()
