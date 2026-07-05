from pathlib import Path
import json

from harness.config import ModelSpec, TaskSpec
from harness.providers.base import Completion, Provider, run_sync_with_timeout
from harness.runner import generate_with_retries, model_for_request, model_for_task, rescore_run, run_suite
from harness.store import RunStore


def test_mock_run_writes_rows_and_exports(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(Path("suites/smoke.yaml"), mock=True, run_id="test-run", runs_root=tmp_path)
    )
    store = RunStore.open_existing(run_id, tmp_path)
    rows = store.rows()
    assert len(rows) == 12
    assert sum(row["passed"] for row in rows) == 12
    assert (tmp_path / run_id / "results.csv").exists()
    assert (tmp_path / run_id / "results.json").exists()
    metadata = json.loads((tmp_path / run_id / "run.json").read_text(encoding="utf-8"))
    assert metadata["suite"]["name"] == "smoke"
    assert metadata["mock"] is True


def test_rescore_and_bundle_run(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(Path("suites/smoke.yaml"), mock=True, run_id="test-rescore", runs_root=tmp_path)
    )
    count = rescore_run(run_id, Path("suites/smoke.yaml"), runs_root=tmp_path)
    bundle = RunStore.open_existing(run_id, tmp_path).bundle()
    assert count == 12
    assert bundle.exists()
    assert bundle.name == "test-rescore.zip"


def test_run_suite_model_override(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="test-one-model",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )
    rows = RunStore.open_existing(run_id, tmp_path).rows()
    assert len(rows) == 3
    assert {row["model_name"] for row in rows} == {"gpt-4o-openrouter"}


def test_run_suite_effort_sweep_writes_distinct_rows_and_metadata(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="test-effort-sweep",
            runs_root=tmp_path,
            model_names=["claude-sonnet-5-native"],
            effort_values=["low", "high"],
        )
    )
    rows = RunStore.open_existing(run_id, tmp_path).rows()
    metadata = json.loads((tmp_path / run_id / "run.json").read_text(encoding="utf-8"))

    assert len(rows) == 6
    assert {row["model_name"] for row in rows} == {
        "claude-sonnet-5-native-effort-low",
        "claude-sonnet-5-native-effort-high",
    }
    assert {row["effort"] for row in rows} == {"low", "high"}
    assert metadata["effort_values"] == ["low", "high"]
    assert [model["effort"] for model in metadata["models"]] == ["low", "high"]


def test_run_suite_prompt_cache_writes_metadata_and_distinct_rows(tmp_path: Path) -> None:
    import asyncio

    cached_run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="test-prompt-cache",
            runs_root=tmp_path,
            model_names=["claude-sonnet-5-native"],
            prompt_cache=True,
        )
    )
    plain_run_id = asyncio.run(
        run_suite(
            Path("suites/smoke.yaml"),
            mock=True,
            run_id="test-plain-cache-control",
            runs_root=tmp_path,
            model_names=["claude-sonnet-5-native"],
        )
    )
    cached_rows = RunStore.open_existing(cached_run_id, tmp_path).rows()
    plain_rows = RunStore.open_existing(plain_run_id, tmp_path).rows()
    metadata = json.loads((tmp_path / cached_run_id / "run.json").read_text(encoding="utf-8"))

    assert len(cached_rows) == 3
    assert metadata["prompt_cache"] is True
    assert {row["row_id"] for row in cached_rows}.isdisjoint({row["row_id"] for row in plain_rows})


def test_creator_suite_mock_covers_all_tracks(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/creator.yaml"),
            mock=True,
            run_id="test-creator",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )
    rows = RunStore.open_existing(run_id, tmp_path).rows()
    assert len(rows) == 5
    assert {row["track"] for row in rows} == {"coding", "reasoning", "instruction", "longcontext", "showcase"}
    assert sum(row["passed"] for row in rows) == 5


def test_failure_gallery_mock_produces_failure_rows(tmp_path: Path) -> None:
    import asyncio

    run_id = asyncio.run(
        run_suite(
            Path("suites/failure_gallery.yaml"),
            mock=True,
            run_id="test-failure-gallery",
            runs_root=tmp_path,
            model_names=["gpt-4o-openrouter"],
        )
    )
    rows = RunStore.open_existing(run_id, tmp_path).rows()
    assert len(rows) == 5
    assert sum(row["passed"] for row in rows) < len(rows)


def test_generate_with_retries_recovers_after_error() -> None:
    import asyncio

    class FlakyProvider(Provider):
        def __init__(self) -> None:
            self.calls = 0

        async def generate(self, task: TaskSpec, model: ModelSpec) -> Completion:
            self.calls += 1
            if self.calls == 1:
                return Completion(text="", error="temporary")
            return Completion(text="ok")

    provider = FlakyProvider()
    completion = asyncio.run(
        generate_with_retries(
            provider,
            TaskSpec(id="t", track="reasoning", prompt="p"),
            ModelSpec(name="m", provider="mock", id="m"),
            timeout_s=1,
            max_retries=1,
            backoff_s=0,
        )
    )
    assert completion.text == "ok"
    assert completion.raw["attempt_errors"] == ["temporary"]


def test_generate_with_retries_records_timeout_as_error() -> None:
    import asyncio

    class SlowProvider(Provider):
        async def generate(self, task: TaskSpec, model: ModelSpec) -> Completion:
            await asyncio.sleep(0.05)
            return Completion(text="late")

    completion = asyncio.run(
        generate_with_retries(
            SlowProvider(),
            TaskSpec(id="t", track="reasoning", prompt="p"),
            ModelSpec(name="m", provider="mock", id="m"),
            timeout_s=0.01,
            max_retries=0,
            backoff_s=0,
        )
    )
    assert completion.text == ""
    assert completion.error == "generation timed out"


def test_run_sync_with_timeout_raises_promptly() -> None:
    import time

    started = time.perf_counter()

    def slow() -> str:
        time.sleep(0.1)
        return "late"

    try:
        run_sync_with_timeout(slow, 0.01)
    except TimeoutError as exc:
        assert "provider request timed out" in str(exc)
    else:
        raise AssertionError("expected timeout")

    assert time.perf_counter() - started < 0.08


def test_model_for_task_applies_max_token_override() -> None:
    model = ModelSpec(name="m", provider="mock", id="m", max_tokens=1000)
    task = TaskSpec(id="t", track="reasoning", prompt="p", max_tokens=32)

    request_model = model_for_task(model, task)

    assert model.max_tokens == 1000
    assert request_model.max_tokens == 32


def test_model_for_request_adds_timeout_without_overwriting_extra() -> None:
    model = ModelSpec(
        name="m",
        provider="mock",
        id="m",
        max_tokens=1000,
        extra={"request_timeout_s": 7, "other": "value"},
    )
    task = TaskSpec(id="t", track="reasoning", prompt="p", max_tokens=32)

    request_model = model_for_request(model, task, timeout_s=60)

    assert request_model.max_tokens == 32
    assert request_model.extra["request_timeout_s"] == 7
    assert request_model.extra["other"] == "value"
