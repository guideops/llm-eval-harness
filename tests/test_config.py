from harness.config import ModelSpec, SuiteConfig, TaskSpec, model_rows, selected_models


def test_explicit_model_selection_can_use_disabled_template() -> None:
    suite = SuiteConfig(name="s", tasks=[TaskSpec(id="t", track="reasoning", prompt="p")])
    models = [
        ModelSpec(name="enabled", provider="mock", id="enabled", enabled=True),
        ModelSpec(name="local-template", provider="ollama", id="llama3.1:8b", enabled=False),
    ]

    selected = selected_models(suite, models, mock=False, model_names=["local-template"])

    assert len(selected) == 1
    assert selected[0].name == "local-template"


def test_default_model_selection_skips_disabled_template() -> None:
    suite = SuiteConfig(name="s", tasks=[TaskSpec(id="t", track="reasoning", prompt="p")])
    models = [
        ModelSpec(name="enabled", provider="mock", id="enabled", enabled=True),
        ModelSpec(name="local-template", provider="ollama", id="llama3.1:8b", enabled=False),
    ]

    selected = selected_models(suite, models, mock=False)

    assert [model.name for model in selected] == ["enabled"]


def test_selected_models_expands_anthropic_effort_sweep_only() -> None:
    suite = SuiteConfig(name="s", tasks=[TaskSpec(id="t", track="reasoning", prompt="p")])
    models = [
        ModelSpec(name="claude", provider="anthropic_native", id="claude-sonnet-5", enabled=True),
        ModelSpec(name="open", provider="openrouter", id="open/model", enabled=True),
    ]

    selected = selected_models(suite, models, mock=False, effort_values=["low", "high"])

    assert [model.name for model in selected] == ["claude-effort-low", "claude-effort-high", "open"]
    assert [model.effort for model in selected[:2]] == ["low", "high"]
    assert selected[2].provider == "openrouter"


def test_selected_models_mock_effort_sweep_preserves_effort_labels() -> None:
    suite = SuiteConfig(name="s", tasks=[TaskSpec(id="t", track="reasoning", prompt="p")])
    models = [ModelSpec(name="claude", provider="anthropic_native", id="claude-sonnet-5", enabled=True)]

    selected = selected_models(suite, models, mock=True, effort_values=["low", "high"])

    assert [model.name for model in selected] == ["claude-effort-low", "claude-effort-high"]
    assert [model.provider for model in selected] == ["mock", "mock"]
    assert [model.effort for model in selected] == ["low", "high"]


def test_model_rows_filters_disabled_and_provider() -> None:
    models = [
        ModelSpec(name="enabled", provider="mock", id="enabled", enabled=True),
        ModelSpec(name="local-template", provider="ollama", id="llama3.1:8b", enabled=False),
    ]

    assert [row["name"] for row in model_rows(models)] == ["enabled"]
    assert [row["name"] for row in model_rows(models, include_disabled=True, provider="ollama")] == ["local-template"]
