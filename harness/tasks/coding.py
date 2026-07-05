from harness.config import TaskSpec


def default_tasks() -> list[TaskSpec]:
    return [
        TaskSpec(
            id="add_numbers",
            track="coding",
            prompt="Write Python code defining add_numbers(a, b). Return only the code.",
            tests=["assert add_numbers(2, 3) == 5", "assert add_numbers(-2, 5) == 3"],
        )
    ]
