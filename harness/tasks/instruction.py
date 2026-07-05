from harness.config import TaskSpec


def default_tasks() -> list[TaskSpec]:
    return [
        TaskSpec(
            id="structured_release_note",
            track="instruction",
            prompt=(
                "Return only JSON for a model update release note with keys: "
                "headline, audience, risks, and takeaways. takeaways must be an array of exactly 3 strings."
            ),
            scorer="json_schema",
            json_schema={
                "type": "object",
                "required": ["headline", "audience", "risks", "takeaways"],
                "additionalProperties": False,
                "properties": {
                    "headline": {"type": "string", "minLength": 8},
                    "audience": {"type": "string", "minLength": 3},
                    "risks": {"type": "string", "minLength": 3},
                    "takeaways": {
                        "type": "array",
                        "minItems": 3,
                        "maxItems": 3,
                        "items": {"type": "string", "minLength": 3},
                    },
                },
            },
        )
    ]
