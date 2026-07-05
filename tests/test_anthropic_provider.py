from harness.config import TaskSpec
from harness.providers.anthropic_native import _message_content


def test_message_content_plain_prompt_without_cache() -> None:
    task = TaskSpec(id="t", track="reasoning", prompt="hello")

    assert _message_content(task) == "hello"


def test_message_content_adds_ephemeral_cache_control() -> None:
    task = TaskSpec(id="t", track="reasoning", prompt="hello", prompt_cache=True)

    assert _message_content(task) == [
        {
            "type": "text",
            "text": "hello",
            "cache_control": {"type": "ephemeral"},
        }
    ]
