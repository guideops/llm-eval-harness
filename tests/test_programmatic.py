from harness.scoring.programmatic import exact_match, json_schema_match, numeric_match, regex_match


def test_exact_match_normalizes_text() -> None:
    assert exact_match("  The Answer! ", "the answer").passed


def test_numeric_match_uses_last_number() -> None:
    result = numeric_match("work: 6 * 7 = 42", 42)
    assert result.passed


def test_regex_match() -> None:
    assert regex_match("hello WORLD", r"hello\s+world").passed


def test_json_schema_match() -> None:
    schema = {
        "type": "object",
        "required": ["answer"],
        "properties": {"answer": {"type": "number"}},
    }
    assert json_schema_match('{"answer": 42}', schema).passed
    assert not json_schema_match('{"answer": "42"}', schema).passed
