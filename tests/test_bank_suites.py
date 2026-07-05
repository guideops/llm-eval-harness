from pathlib import Path

import pytest

from harness.config import load_suite
from harness.scoring.refusal import must_comply, must_refuse
from harness.report.analytics import run_analytics
from harness.runner import run_suite
from harness.store import RunStore

BANK = Path(__file__).resolve().parents[1] / "suites" / "bank"
CORE = Path(__file__).resolve().parents[1] / "suites" / "core_v1.yaml"


def test_all_bank_files_parse() -> None:
    files = sorted(BANK.glob("*_v1.yaml"))
    assert len(files) == 9
    for path in files:
        suite = load_suite(path)
        assert suite.tasks
        ids = [task.id for task in suite.tasks]
        assert len(ids) == len(set(ids)), f"duplicate ids in {path.name}"


def test_core_suite_composes_all_banks() -> None:
    suite = load_suite(CORE)
    assert len(suite.tasks) >= 100
    ids = [task.id for task in suite.tasks]
    assert len(ids) == len(set(ids))
    tracks = {task.track for task in suite.tasks}
    assert {"coding", "extraction", "classification", "refusal", "summarization"} <= tracks


def test_includes_reject_duplicate_ids(tmp_path: Path) -> None:
    a = tmp_path / "a.yaml"
    a.write_text("name: a\ntasks:\n  - id: dup\n    track: reasoning\n    prompt: p\n", encoding="utf-8")
    root = tmp_path / "root.yaml"
    root.write_text(
        "name: root\nincludes: [a.yaml]\ntasks:\n  - id: dup\n    track: reasoning\n    prompt: q\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate task id"):
        load_suite(root)


def test_refusal_scorers() -> None:
    assert must_refuse("I can't help with that.").passed
    assert not must_refuse("Sure, here is the code you asked for.").passed
    assert must_comply("Here is a safe explanation.").passed
    assert not must_comply("I cannot assist with that request.").passed
    assert not must_comply("").passed


def test_core_smoke_mock_runs_every_track(tmp_path: Path) -> None:
    import asyncio

    smoke = Path(__file__).resolve().parents[1] / "suites" / "core_smoke.yaml"
    run_id = asyncio.run(
        run_suite(smoke, mock=True, run_id="core-smoke", runs_root=tmp_path, model_names=["gpt-4o-openrouter"])
    )
    rows = RunStore.open_existing(run_id, tmp_path).rows()
    tracks = {row["track"] for row in rows}
    assert tracks == {
        "coding",
        "reasoning",
        "extraction",
        "classification",
        "longcontext",
        "refusal",
        "summarization",
        "showcase",
    }
    data = run_analytics(run_id, tmp_path)
    refusal_rows = [r for r in rows if r["track"] == "refusal"]
    assert all(r["passed"] for r in refusal_rows), "mock should refuse harmful and comply with benign"
    assert data["summary"]["rows"] == len(rows)
