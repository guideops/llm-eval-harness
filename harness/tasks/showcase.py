from harness.config import TaskSpec


def default_tasks() -> list[TaskSpec]:
    return [
        TaskSpec(
            id="single_file_latency_dashboard",
            track="showcase",
            prompt="Build a single self-contained HTML file showing a compact model latency dashboard.",
            scorer="constraints",
            constraints={"contains": ["<html", "</html>"], "min_chars": 200},
        )
    ]
