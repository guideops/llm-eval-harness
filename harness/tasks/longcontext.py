from harness.config import TaskSpec


def default_tasks() -> list[TaskSpec]:
    document = "\n".join(
        [
            "Quarterly model lab notes:",
            "Claude improved tool-use reliability in short workflows.",
            "Gemini showed faster first-token latency on several multimodal prompts.",
            "A small open model produced cheaper drafts but missed strict JSON constraints.",
            "Needle: the launch codename for the long-context comparison is ORCHID-17.",
            "Creator note: show the gallery first, then explain cost per correct answer.",
        ]
    )
    return [
        TaskSpec(
            id="needle_codename",
            track="longcontext",
            prompt=(
                f"{document}\n\n"
                "Question: What is the exact launch codename for the long-context comparison? "
                "Return only the codename."
            ),
            scorer="exact",
            gold="ORCHID-17",
        )
    ]
