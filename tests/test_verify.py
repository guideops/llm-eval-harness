from pathlib import Path

from typer.testing import CliRunner

from harness.cli import app
from harness.verify import verify_v1


def test_verify_v1_zero_spend_path(tmp_path: Path) -> None:
    result = verify_v1(
        suite_path=Path("suites/smoke.yaml"),
        run_id="verify-test",
        runs_root=tmp_path,
        run_tests=False,
    )

    assert result["ok"] is True
    assert (tmp_path / "verify-test" / "report.html").exists()
    assert (tmp_path / "verify-test" / "brief.md").exists()
    assert (tmp_path / "verify-test" / "transcripts.md").exists()
    assert (tmp_path / "verify-test" / "transcripts.html").exists()
    assert {step["name"] for step in result["steps"]} >= {
        "mock_preflight",
        "mock_run",
        "static_report",
        "transcripts_markdown",
        "transcripts_html",
    }


def test_verify_v1_cli_json(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app,
        [
            "verify-v1",
            "--suite",
            "suites/smoke.yaml",
            "--run-id",
            "verify-cli",
            "--runs-root",
            str(tmp_path),
            "--no-pytest",
            "--json",
        ],
    )

    assert result.exit_code == 0
    assert '"ok": true' in result.output
    assert (tmp_path / "verify-cli" / "results.sqlite").exists()
    assert (tmp_path / "verify-cli" / "transcripts.html").exists()
