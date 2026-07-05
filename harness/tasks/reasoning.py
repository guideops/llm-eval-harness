from harness.config import TaskSpec


def default_tasks() -> list[TaskSpec]:
    return [
        TaskSpec(
            id="arithmetic_42",
            track="reasoning",
            prompt="What is 6 * 7? Return only the number.",
            scorer="numeric",
            gold=42,
        )
    ]
