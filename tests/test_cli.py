from pathlib import Path

from typer.testing import CliRunner

from harness.cli import app
from harness.providers.base import Completion
from harness.scoring.programmatic import ScoreResult
from harness.store import RunStore


def test_list_runs_empty(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["list-runs"])
    assert result.exit_code == 0
    assert result.output == ""


def test_models_list_provider_json() -> None:
    result = CliRunner().invoke(app, ["models-list", "--provider", "anthropic_native", "--json"])

    assert result.exit_code == 0
    assert '"name": "claude-sonnet-5-native"' in result.output
    assert '"provider": "anthropic_native"' in result.output


def test_models_list_all_includes_disabled_template() -> None:
    result = CliRunner().invoke(app, ["models-list", "--all", "--provider", "ollama"])

    assert result.exit_code == 0
    assert "llama3.1-8b-ollama" in result.output
    assert "disabled" in result.output


def test_suite_create_writes_loadable_yaml(tmp_path: Path) -> None:
    output = tmp_path / "generated.yaml"

    result = CliRunner().invoke(
        app,
        [
            "suite-create",
            "--name",
            "generated",
            "--track",
            "coding",
            "--model",
            "gpt-4o-openrouter",
            "--output",
            str(output),
        ],
    )

    assert result.exit_code == 0
    assert result.output.strip() == str(output)
    assert output.exists()


def test_suite_import_hf_writes_yaml_with_mocked_loader(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "harness.hf_import.load_hf_rows",
        lambda **kwargs: [{"id": "row-1", "question": "What is 2+2?", "answer": "4"}],
    )
    output = tmp_path / "hf-suite.yaml"

    result = CliRunner().invoke(
        app,
        [
            "suite-import-hf",
            "--dataset",
            "org/math",
            "--name",
            "hf-suite",
            "--output",
            str(output),
            "--id-field",
            "id",
            "--model",
            "gpt-4o-openrouter",
            "--scorer",
            "numeric",
            "--max-tokens",
            "32",
        ],
    )

    assert result.exit_code == 0
    assert result.output.strip() == str(output)
    text = output.read_text(encoding="utf-8")
    assert "name: hf-suite" in text
    assert "scorer: numeric" in text


def test_suite_clone_writes_copy(tmp_path: Path) -> None:
    output = tmp_path / "smoke-copy.yaml"
    result = CliRunner().invoke(
        app,
        [
            "suite-clone",
            "--source",
            "suites/smoke.yaml",
            "--output",
            str(output),
            "--name",
            "smoke-copy",
        ],
    )

    assert result.exit_code == 0
    assert output.exists()
    assert "name: smoke-copy" in output.read_text(encoding="utf-8")
    assert "expected_rows: 12" in result.output


def test_tasks_list_filter() -> None:
    result = CliRunner().invoke(app, ["tasks-list", "--track", "reasoning", "--json"])

    assert result.exit_code == 0
    assert '"id": "arithmetic_42"' in result.output
    assert '"track": "reasoning"' in result.output


def test_suite_inspect_smoke() -> None:
    result = CliRunner().invoke(app, ["suite-inspect", "--suite", "suites/smoke.yaml"])

    assert result.exit_code == 0
    assert "name: smoke" in result.output
    assert "expected_rows: 12" in result.output


def test_suite_models_dry_run(tmp_path: Path) -> None:
    suite_path = tmp_path / "suite.yaml"
    suite_path.write_text(
        "name: s\n"
        "models:\n"
        "- gpt-4o-openrouter\n"
        "tasks:\n"
        "- id: t\n"
        "  track: reasoning\n"
        "  prompt: p\n",
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        [
            "suite-models",
            "--suite",
            str(suite_path),
            "--add",
            "claude-sonnet-5-native",
            "--remove",
            "gpt-4o-openrouter",
        ],
    )

    assert result.exit_code == 0
    assert "written: False" in result.output
    assert "new_models: claude-sonnet-5-native" in result.output
    assert "gpt-4o-openrouter" in suite_path.read_text(encoding="utf-8")


def test_suite_models_writes_output(tmp_path: Path) -> None:
    suite_path = tmp_path / "suite.yaml"
    output = tmp_path / "updated.yaml"
    suite_path.write_text(
        "name: s\n"
        "models:\n"
        "- gpt-4o-openrouter\n"
        "tasks:\n"
        "- id: t\n"
        "  track: reasoning\n"
        "  prompt: p\n",
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        [
            "suite-models",
            "--suite",
            str(suite_path),
            "--add",
            "claude-sonnet-5-native",
            "--output",
            str(output),
        ],
    )

    assert result.exit_code == 0
    assert output.exists()
    assert "claude-sonnet-5-native" in output.read_text(encoding="utf-8")


def test_real_smoke_preflight_mock() -> None:
    result = CliRunner().invoke(app, ["real-smoke", "--mock"])

    assert result.exit_code == 0
    assert "preflight_only: True" in result.output
    assert "expected_rows: 4" in result.output


def test_preflight_effort_sweep_cli() -> None:
    result = CliRunner().invoke(
        app,
        [
            "preflight",
            "--suite",
            "suites/smoke.yaml",
            "--mock",
            "--model",
            "claude-sonnet-5-native",
            "--effort",
            "low",
            "--effort",
            "high",
        ],
    )

    assert result.exit_code == 0
    assert "expected_rows: 6" in result.output
    assert "efforts: low, high" in result.output
    assert "claude-sonnet-5-native-effort-low" in result.output


def test_preflight_prompt_cache_cli() -> None:
    result = CliRunner().invoke(
        app,
        [
            "preflight",
            "--suite",
            "suites/smoke.yaml",
            "--mock",
            "--model",
            "claude-sonnet-5-native",
            "--prompt-cache",
        ],
    )

    assert result.exit_code == 0
    assert "prompt_cache: True" in result.output


def test_compare_runs_brief_cli(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    for run_id, score in [("base", 0.0), ("candidate", 1.0)]:
        store = RunStore(run_id)
        store.save(
            row_id=f"{run_id}-row",
            suite="s",
            task_id="task",
            track="reasoning",
            model_name="model",
            model_id="model-id",
            provider="mock",
            repeat=1,
            effort=None,
            completion=Completion(text=str(score)),
            score=ScoreResult(score, score >= 0.5),
        )

    result = CliRunner().invoke(app, ["compare-runs", "--base", "base", "--candidate", "candidate", "--brief"])

    assert result.exit_code == 0
    assert "base__candidate.json" in result.output
    assert "base__candidate.csv" in result.output
    assert "base__candidate.md" in result.output
    assert (tmp_path / "runs" / "candidate" / "comparisons" / "base__candidate.md").exists()


def test_real_smoke_run_mock(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app,
        [
            "real-smoke",
            "--mock",
            "--run",
            "--run-id",
            "real-smoke-test",
            "--runs-root",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 0
    assert "run_id: real-smoke-test" in result.output
    assert (tmp_path / "real-smoke-test" / "results.sqlite").exists()
