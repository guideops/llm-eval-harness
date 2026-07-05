from __future__ import annotations

from types import SimpleNamespace

from harness.providers.openrouter import _jsonable, _usage_metrics


def test_usage_metrics_from_dict_usage() -> None:
    usage = {
        "prompt_tokens": 12,
        "completion_tokens": 34,
        "cost": 0.00123,
        "completion_tokens_details": {"reasoning_tokens": 5},
        "prompt_tokens_details": {"cached_tokens": 7},
    }

    assert _usage_metrics(usage) == {
        "input_tokens": 12,
        "output_tokens": 34,
        "reasoning_tokens": 5,
        "cached_tokens": 7,
        "cost_usd": 0.00123,
    }


def test_usage_metrics_from_object_usage() -> None:
    usage = SimpleNamespace(
        prompt_tokens=12,
        completion_tokens=34,
        cost=0.00123,
        completion_tokens_details=SimpleNamespace(reasoning_tokens=5),
        prompt_tokens_details=SimpleNamespace(cached_tokens=7),
    )

    assert _usage_metrics(usage)["input_tokens"] == 12
    assert _usage_metrics(usage)["reasoning_tokens"] == 5
    assert _usage_metrics(usage)["cached_tokens"] == 7


def test_jsonable_converts_nested_objects() -> None:
    payload = SimpleNamespace(
        prompt_tokens=12,
        details=SimpleNamespace(reasoning_tokens=5),
        values=[SimpleNamespace(cost=0.1)],
    )

    assert _jsonable(payload) == {
        "prompt_tokens": 12,
        "details": {"reasoning_tokens": 5},
        "values": [{"cost": 0.1}],
    }
