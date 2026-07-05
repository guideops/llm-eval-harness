from pathlib import Path

import pytest

from harness.config import load_suite
from harness.hf_import import build_hf_suite_from_rows, tasks_from_rows, write_hf_suite


ROWS = [
    {"id": "a-1", "question": "What is 2+2?", "answer": "4", "choices": ["3", "4"]},
    {"id": "a-2", "question": "What is 5+7?", "answer": "12", "choices": ["11", "12"]},
]


def test_tasks_from_rows_uses_template_and_stable_ids() -> None:
    tasks = tasks_from_rows(
        ROWS,
        dataset="org/math-bench",
        question_field="question",
        answer_field="answer",
        id_field="id",
        scorer="numeric",
        prompt_template="Question: {question}\nChoices:\n{choices}",
    )

    assert [task.id for task in tasks] == ["hf_org_math_bench_a_1", "hf_org_math_bench_a_2"]
    assert tasks[0].scorer == "numeric"
    assert tasks[0].gold == "4"
    assert "Choices:\n3\n4" in tasks[0].prompt


def test_tasks_from_rows_missing_field_errors() -> None:
    with pytest.raises(KeyError, match="missing answer field"):
        tasks_from_rows(
            [{"question": "q"}],
            dataset="d",
            question_field="question",
            answer_field="answer",
        )


def test_build_hf_suite_from_rows_round_trips(tmp_path: Path) -> None:
    suite = build_hf_suite_from_rows(
        ROWS,
        name="hf-math",
        dataset="org/math-bench",
        models=["gpt-4o-openrouter"],
        question_field="question",
        answer_field="answer",
        id_field="id",
        scorer="numeric",
        max_tokens=32,
    )
    path = tmp_path / "hf_math.yaml"
    from harness.suite_builder import write_suite

    write_suite(path, suite)
    loaded = load_suite(path)

    assert loaded.name == "hf-math"
    assert loaded.models == ["gpt-4o-openrouter"]
    assert len(loaded.tasks) == 2
    assert loaded.tasks[0].max_tokens == 32


def test_write_hf_suite_uses_lazy_loader(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("harness.hf_import.load_hf_rows", lambda **kwargs: ROWS[:1])
    output = tmp_path / "suite.yaml"

    path = write_hf_suite(
        output=output,
        name="hf-one",
        dataset="org/math-bench",
        split="test",
        config=None,
        models=["gpt-4o-openrouter"],
        question_field="question",
        answer_field="answer",
        force=False,
    )

    loaded = load_suite(path)
    assert path == output
    assert len(loaded.tasks) == 1
