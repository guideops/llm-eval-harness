from pathlib import Path

import pytest

from harness.config import load_suite
from harness.suite_builder import (
    available_tracks,
    build_suite,
    clone_suite,
    suite_summary,
    task_catalog,
    update_suite_models,
    write_suite,
)


def test_build_suite_from_default_task_modules() -> None:
    suite = build_suite(
        name="generated",
        tracks=["coding", "reasoning"],
        models=["gpt-4o-openrouter"],
        repeats=2,
        max_cost_usd=0.25,
    )

    assert suite.name == "generated"
    assert suite.repeats == 2
    assert suite.max_cost_usd == 0.25
    assert suite.models == ["gpt-4o-openrouter"]
    assert {task.track for task in suite.tasks} == {"coding", "reasoning"}
    assert len(suite.tasks) == 2


def test_write_suite_round_trips_through_config_loader(tmp_path: Path) -> None:
    suite = build_suite(
        name="generated",
        tracks=["coding", "instruction"],
        models=["gpt-4o-openrouter"],
    )
    path = write_suite(tmp_path / "generated.yaml", suite)

    loaded = load_suite(path)

    assert loaded.name == "generated"
    assert [task.track for task in loaded.tasks] == ["coding", "instruction"]
    assert loaded.models == ["gpt-4o-openrouter"]


def test_write_suite_refuses_existing_file_without_force(tmp_path: Path) -> None:
    suite = build_suite(name="generated", tracks=["showcase"], models=["gpt-4o-openrouter"])
    path = write_suite(tmp_path / "generated.yaml", suite)

    with pytest.raises(FileExistsError):
        write_suite(path, suite)


def test_unknown_track_errors() -> None:
    with pytest.raises(ValueError, match="unknown tracks"):
        build_suite(name="generated", tracks=["coding", "missing"], models=[])


def test_available_tracks_lists_supported_task_modules() -> None:
    assert set(available_tracks()) == {"coding", "reasoning", "instruction", "longcontext", "showcase"}


def test_task_catalog_can_filter_by_track() -> None:
    rows = task_catalog(["coding"])

    assert len(rows) == 1
    assert rows[0]["id"] == "add_numbers"
    assert rows[0]["track"] == "coding"
    assert rows[0]["tests"] == 2


def test_suite_summary_reports_expected_rows() -> None:
    summary = suite_summary(Path("suites/smoke.yaml"))

    assert summary["name"] == "smoke"
    assert summary["expected_rows"] == 12
    assert summary["tracks"] == {"coding": 1, "reasoning": 1, "showcase": 1}


def test_update_suite_models_dry_run_does_not_write(tmp_path: Path) -> None:
    suite = build_suite(name="generated", tracks=["coding"], models=["a", "b"])
    path = write_suite(tmp_path / "generated.yaml", suite)
    before = path.read_text(encoding="utf-8")

    result = update_suite_models(path, add=["c"], remove=["a"])

    assert result["written"] is False
    assert result["old_models"] == ["a", "b"]
    assert result["new_models"] == ["b", "c"]
    assert path.read_text(encoding="utf-8") == before


def test_update_suite_models_writes_output(tmp_path: Path) -> None:
    suite = build_suite(name="generated", tracks=["coding"], models=["a"])
    source = write_suite(tmp_path / "generated.yaml", suite)
    output = tmp_path / "updated.yaml"

    result = update_suite_models(source, add=["b"], output=output)
    loaded = load_suite(output)

    assert result["written"] is True
    assert loaded.models == ["a", "b"]


def test_clone_suite_can_rename_and_refuses_overwrite(tmp_path: Path) -> None:
    source = write_suite(tmp_path / "source.yaml", build_suite("source", ["coding"], ["a"]))
    output = tmp_path / "copy.yaml"

    result = clone_suite(source, output, name="copy")
    loaded = load_suite(output)

    assert result["name"] == "copy"
    assert loaded.name == "copy"
    assert loaded.models == ["a"]
    with pytest.raises(FileExistsError):
        clone_suite(source, output)
