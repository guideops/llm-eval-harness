from pathlib import Path

from harness.config import ModelSpec, SuiteConfig, TaskSpec
from harness.preflight import estimate_context_usage
from harness.preflight import estimate_known_cost_usd, preflight_suite


def test_preflight_mock_smoke_ok() -> None:
    result = preflight_suite(Path("suites/smoke.yaml"), mock=True, model_names=["gpt-4o-openrouter"])
    assert result["ok"] is True
    assert result["expected_rows"] == 3
    assert result["estimated_known_cost_usd"] == 0.0
    assert result["selected_models"] == ["gpt-4o-openrouter"]


def test_preflight_unknown_model_errors() -> None:
    result = preflight_suite(Path("suites/smoke.yaml"), mock=True, model_names=["missing-model"])
    assert result["ok"] is False
    assert any("Unknown model selection" in error for error in result["errors"])


def test_preflight_effort_sweep_expands_anthropic_models() -> None:
    result = preflight_suite(
        Path("suites/smoke.yaml"),
        mock=True,
        model_names=["claude-sonnet-5-native"],
        effort_values=["low", "high"],
    )

    assert result["ok"] is True
    assert result["expected_rows"] == 6
    assert result["effort_values"] == ["low", "high"]
    assert result["selected_models"] == [
        "claude-sonnet-5-native-effort-low",
        "claude-sonnet-5-native-effort-high",
    ]


def test_preflight_effort_sweep_warns_for_unchanged_non_anthropic_models() -> None:
    result = preflight_suite(
        Path("suites/smoke.yaml"),
        mock=True,
        model_names=["gpt-4o-openrouter"],
        effort_values=["low"],
    )

    assert result["ok"] is True
    assert result["expected_rows"] == 3
    assert any("Effort sweep applies only to Anthropic" in warning for warning in result["warnings"])


def test_preflight_prompt_cache_reports_warnings_for_non_anthropic_models() -> None:
    result = preflight_suite(
        Path("suites/smoke.yaml"),
        mock=True,
        model_names=["gpt-4o-openrouter"],
        prompt_cache=True,
    )

    assert result["ok"] is True
    assert result["prompt_cache"] is True
    assert any("Prompt cache applies only to Anthropic" in warning for warning in result["warnings"])
    assert any("Cost estimate does not subtract" in warning for warning in result["warnings"])


def test_preflight_prompt_cache_mock_anthropic_does_not_warn_ignored() -> None:
    result = preflight_suite(
        Path("suites/smoke.yaml"),
        mock=True,
        model_names=["claude-sonnet-5-native"],
        prompt_cache=True,
    )

    assert result["ok"] is True
    assert not any("Prompt cache applies only to Anthropic" in warning for warning in result["warnings"])


def test_preflight_invalid_effort_errors() -> None:
    result = preflight_suite(
        Path("suites/smoke.yaml"),
        mock=True,
        model_names=["claude-sonnet-5-native"],
        effort_values=["turbo"],
    )

    assert result["ok"] is False
    assert "unknown effort: turbo" in result["errors"]


def test_preflight_real_openrouter_requires_key(monkeypatch) -> None:
    monkeypatch.setattr("harness.preflight.load_env", lambda: None)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    result = preflight_suite(Path("suites/smoke.yaml"), mock=False, model_names=["gpt-4o-openrouter"])
    assert result["ok"] is False
    assert "OPENROUTER_API_KEY is required for OpenRouter models." in result["errors"]


def test_preflight_cost_cap_blocks_known_estimate(monkeypatch) -> None:
    monkeypatch.setattr("harness.preflight.load_env", lambda: None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    result = preflight_suite(
        Path("suites/smoke.yaml"),
        mock=False,
        model_names=["claude-opus-4-8-native"],
        max_cost_usd=0.000001,
    )
    assert result["ok"] is False
    assert result["estimated_known_cost_usd"] > 0.000001
    assert any("exceeds cap" in error for error in result["errors"])


def test_estimate_context_usage_flags_unknown_near_and_over_limit() -> None:
    suite = SuiteConfig(
        name="context-check",
        tasks=[
            TaskSpec(id="short", track="reasoning", prompt="one two three"),
            TaskSpec(id="long", track="longcontext", prompt=" ".join(["word"] * 100)),
        ],
    )
    models = [
        ModelSpec(
            name="tiny",
            provider="mock",
            id="tiny",
            max_tokens=10,
            context_window_tokens=100,
        ),
        ModelSpec(
            name="unknown",
            provider="mock",
            id="unknown",
            max_tokens=10,
        ),
    ]

    result = estimate_context_usage(suite, models)

    assert result["max_estimated_context_tokens"] == 140
    assert result["unknown_context_models"] == ["unknown"]
    assert [item["task_id"] for item in result["over_limit"]] == ["long"]
    assert result["near_limit"] == []


def test_preflight_reports_context_limit_errors(monkeypatch) -> None:
    monkeypatch.setattr("harness.preflight.load_env", lambda: None)
    monkeypatch.setattr(
        "harness.preflight.load_models",
        lambda: [
            ModelSpec(
                name="tiny",
                provider="mock",
                id="tiny",
                max_tokens=10,
                context_window_tokens=10,
            )
        ],
    )
    suite_path = Path("suites/smoke.yaml")

    result = preflight_suite(suite_path, mock=True, model_names=["tiny"])

    assert result["ok"] is False
    assert result["context_over_limit"]
    assert any("context window" in error for error in result["errors"])


def test_task_max_tokens_controls_cost_and_context_estimates() -> None:
    suite = SuiteConfig(
        name="capped",
        tasks=[TaskSpec(id="t", track="reasoning", prompt="short prompt", max_tokens=8)],
    )
    model = ModelSpec(
        name="priced",
        provider="anthropic_native",
        id="priced",
        max_tokens=1000,
        context_window_tokens=100,
        price_input_per_million=1.0,
        price_output_per_million=10.0,
    )

    cost = estimate_known_cost_usd(suite, [model])
    context = estimate_context_usage(suite, [model])

    assert cost["estimated_known_cost_usd"] < 0.0001
    assert context["max_estimated_context_tokens"] == 11
