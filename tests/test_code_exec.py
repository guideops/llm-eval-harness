from harness.scoring.code_exec import extract_python, score_code


def test_extract_python_fence() -> None:
    text = "```python\ndef f():\n    return 1\n```"
    assert "def f" in extract_python(text)


def test_score_code_passes_assertions() -> None:
    result = score_code("def add_numbers(a, b):\n    return a + b", ["assert add_numbers(2, 3) == 5"])
    assert result.passed


def test_score_code_fails_assertions() -> None:
    result = score_code("def add_numbers(a, b):\n    return 0", ["assert add_numbers(2, 3) == 5"])
    assert not result.passed


def test_score_code_timeout_is_scored_failure() -> None:
    result = score_code("while True:\n    pass", ["assert True"], timeout_s=0.2)
    assert not result.passed
    assert "timeout" in result.details["error"]
