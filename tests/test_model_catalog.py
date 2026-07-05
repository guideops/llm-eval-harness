from pathlib import Path

from typer.testing import CliRunner

from harness.cli import app
import yaml

from harness.model_catalog import (
    load_openrouter_catalog,
    normalize_openrouter_models,
    sync_openrouter_models_from_catalog,
    write_openrouter_catalog,
)


def test_normalize_openrouter_models_handles_pricing_and_context() -> None:
    payload = {
        "data": [
            {
                "id": "openai/gpt-example",
                "name": "GPT Example",
                "context_length": 128000,
                "pricing": {"prompt": "0.0000025", "completion": "0.00001"},
                "top_provider": {"supports_tools": True},
            }
        ]
    }

    rows = normalize_openrouter_models(payload)

    assert rows == [
        {
            "id": "openai/gpt-example",
            "name": "GPT Example",
            "provider": "openai",
            "context_window_tokens": 128000,
            "price_input_per_million": 2.5,
            "price_output_per_million": 10.0,
            "supports_tools": True,
            "raw": payload["data"][0],
        }
    ]


def test_write_openrouter_catalog_exports_json_and_csv(tmp_path: Path) -> None:
    payload = {"data": [{"id": "cohere/free", "pricing": {"prompt": "0", "completion": "0"}}]}
    path = write_openrouter_catalog(payload, tmp_path / "openrouter_models.json")
    snapshot = load_openrouter_catalog(path)

    assert path.exists()
    assert path.with_suffix(".csv").exists()
    assert snapshot is not None
    assert snapshot["count"] == 1
    assert snapshot["models"][0]["price_input_per_million"] == 0.0


def test_openrouter_catalog_cli_cached_mode(tmp_path: Path) -> None:
    output = tmp_path / "openrouter_models.json"
    write_openrouter_catalog({"data": [{"id": "openai/gpt-example"}]}, output)

    result = CliRunner().invoke(
        app,
        ["openrouter-catalog", "--cached", "--output", str(output), "--json"],
    )

    assert result.exit_code == 0
    assert '"count": 1' in result.output


def test_sync_openrouter_models_from_catalog_dry_run_and_write(tmp_path: Path) -> None:
    models_path = tmp_path / "models.yaml"
    catalog_path = tmp_path / "openrouter_models.json"
    models_path.write_text(
        yaml.safe_dump(
            {
                "models": [
                    {
                        "name": "gpt-fixture",
                        "provider": "openrouter",
                        "id": "openai/gpt-fixture",
                        "max_tokens": 2048,
                    },
                    {
                        "name": "claude",
                        "provider": "anthropic_native",
                        "id": "claude-sonnet-5",
                    },
                ]
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    write_openrouter_catalog(
        {
            "data": [
                {
                    "id": "openai/gpt-fixture",
                    "context_length": 128000,
                    "pricing": {"prompt": "0.0000025", "completion": "0.00001"},
                }
            ]
        },
        catalog_path,
    )

    dry_run = sync_openrouter_models_from_catalog(models_path, catalog_path, write=False)
    unchanged = yaml.safe_load(models_path.read_text(encoding="utf-8"))
    written = sync_openrouter_models_from_catalog(models_path, catalog_path, write=True)
    changed = yaml.safe_load(models_path.read_text(encoding="utf-8"))

    assert len(dry_run["changes"]) == 3
    assert "context_window_tokens" not in unchanged["models"][0]
    assert len(written["changes"]) == 3
    assert changed["models"][0]["context_window_tokens"] == 128000
    assert changed["models"][0]["price_input_per_million"] == 2.5
    assert changed["models"][0]["price_output_per_million"] == 10.0


def test_openrouter_sync_models_cli_dry_run(tmp_path: Path) -> None:
    models_path = tmp_path / "models.yaml"
    catalog_path = tmp_path / "openrouter_models.json"
    models_path.write_text(
        "models:\n"
        "- name: gpt-fixture\n"
        "  provider: openrouter\n"
        "  id: openai/gpt-fixture\n",
        encoding="utf-8",
    )
    write_openrouter_catalog(
        {"data": [{"id": "openai/gpt-fixture", "context_length": 128000}]},
        catalog_path,
    )

    result = CliRunner().invoke(
        app,
        [
            "openrouter-sync-models",
            "--catalog",
            str(catalog_path),
            "--models",
            str(models_path),
            "--json",
        ],
    )

    assert result.exit_code == 0
    assert '"field": "context_window_tokens"' in result.output
    assert "context_window_tokens" not in models_path.read_text(encoding="utf-8")
