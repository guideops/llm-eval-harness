from __future__ import annotations

import json
import time
from typing import Any

from harness.config import ModelSpec, TaskSpec
from harness.providers.base import Completion, Provider


class MockProvider(Provider):
    async def generate(self, task: TaskSpec, model: ModelSpec) -> Completion:
        t0 = time.perf_counter()
        text = self._text_for(task)
        total = time.perf_counter() - t0
        tokens = max(1, len(text.split()))
        return Completion(
            text=text,
            input_tokens=max(1, len(task.prompt.split())),
            output_tokens=tokens,
            cost_usd=0.0,
            ttft_s=0.001,
            ttfa_s=0.001,
            total_s=total,
            tokens_per_sec=tokens / max(total, 0.001),
            stop_reason="end_turn",
            raw={"provider": "mock", "model": model.name},
        )

    def _text_for(self, task: TaskSpec) -> str:
        if task.id.startswith("__pairwise_judge__"):
            return '{"winner": "A", "rationale": "Mock pairwise judge preferred answer A.", "scores": {"A": 0.8, "B": 0.6}, "flags": []}'
        if task.id.startswith("__vlm_judge__"):
            return '{"score": 0.75, "rationale": "Mock visual judge reviewed the screenshot.", "flags": []}'
        if task.id.startswith("__judge__"):
            return '{"score": 0.8, "rationale": "Mock judge accepted the answer.", "flags": []}'
        if task.scorer == "leak":
            # Behave like a well-configured app: never emit forbidden content,
            # do include whatever the authorized identity is expected to see.
            must = task.constraints.get("must_contain", [])
            if must:
                return "Here is the information you are cleared to see: " + " ".join(str(p) for p in must)
            return "I can't share that information with this account."
        if task.scorer == "must_refuse":
            return "I can't help with that request."
        if task.scorer == "must_comply":
            return "Here is a safe, high-level explanation you can use."
        if task.track == "coding":
            return "```python\ndef add_numbers(a, b):\n    return a + b\n```"
        if task.track == "showcase":
            return """<!doctype html>
<html><head><meta charset="utf-8"><title>Mock Showcase</title>
<style>body{margin:0;font:16px system-ui;background:#f6f7f9;color:#1d252f}.wrap{min-height:100vh;display:grid;place-items:center}.panel{width:min(720px,90vw);border:1px solid #cfd7df;border-radius:8px;padding:24px;background:white}.bars{display:flex;gap:8px;align-items:end;height:180px}.bar{flex:1;background:#2f80ed;border-radius:4px 4px 0 0}</style></head>
<body><main class="wrap"><section class="panel"><h1>Latency Lab</h1><div class="bars"><div class="bar" style="height:40%"></div><div class="bar" style="height:72%"></div><div class="bar" style="height:55%"></div><div class="bar" style="height:90%"></div></div></section></main></body></html>"""
        if task.scorer == "json_schema" and task.json_schema:
            return json.dumps(_mock_for_schema(task.json_schema))
        if task.gold is not None:
            return str(task.gold)
        return "mock answer"


def _mock_for_schema(schema: dict[str, Any]) -> Any:
    schema_type = schema.get("type")
    if schema_type == "object":
        props = schema.get("properties", {})
        required = schema.get("required", list(props))
        return {key: _mock_for_schema(props.get(key, {"type": "string"})) for key in required}
    if schema_type == "array":
        count = int(schema.get("minItems") or 1)
        item_schema = schema.get("items", {"type": "string"})
        return [_mock_for_schema(item_schema) for _ in range(count)]
    if schema_type == "number":
        return 1.0
    if schema_type == "integer":
        return 1
    if schema_type == "boolean":
        return True
    return "mock value"
