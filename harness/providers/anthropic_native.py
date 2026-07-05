from __future__ import annotations

import asyncio
import time

import anthropic

from harness.config import ModelSpec, TaskSpec, load_env
from harness.providers.base import Completion, Provider, run_sync_with_timeout


class AnthropicNativeProvider(Provider):
    async def generate(self, task: TaskSpec, model: ModelSpec) -> Completion:
        timeout_s = float(model.extra.get("request_timeout_s", 45.0))
        return await asyncio.to_thread(
            run_sync_with_timeout,
            lambda: self._generate_sync(task, model),
            timeout_s,
        )

    def _generate_sync(self, task: TaskSpec, model: ModelSpec) -> Completion:
        load_env()
        request_timeout_s = float(model.extra.get("request_timeout_s", 45.0))
        client = anthropic.Anthropic(timeout=request_timeout_s)
        t0 = time.perf_counter()
        ttft = None
        ttfa = None
        parts: list[str] = []
        kwargs = {
            "model": model.id,
            "max_tokens": model.max_tokens,
            "thinking": {"type": "adaptive"},
            "messages": [{"role": "user", "content": _message_content(task)}],
        }
        if task.system:
            kwargs["system"] = task.system
        if model.temperature is not None:
            kwargs["temperature"] = model.temperature
        if model.effort:
            kwargs["output_config"] = {"effort": model.effort}
        try:
            with client.messages.stream(**kwargs) as stream:
                for event in stream:
                    if event.type == "content_block_delta":
                        if ttft is None:
                            ttft = time.perf_counter() - t0
                        if event.delta.type == "text_delta":
                            if ttfa is None:
                                ttfa = time.perf_counter() - t0
                            parts.append(event.delta.text)
                final = stream.get_final_message()
        except Exception as exc:
            return Completion(text="", total_s=time.perf_counter() - t0, error=str(exc))

        total = time.perf_counter() - t0
        usage = final.usage
        input_tokens = int(getattr(usage, "input_tokens", 0) or 0)
        output_tokens = int(getattr(usage, "output_tokens", 0) or 0)
        cached = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        cache_created = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
        cost = (input_tokens / 1_000_000) * model.price_input_per_million
        cost += (output_tokens / 1_000_000) * model.price_output_per_million
        return Completion(
            text="".join(parts),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_tokens=cached,
            cost_usd=cost,
            ttft_s=ttft,
            ttfa_s=ttfa,
            total_s=total,
            tokens_per_sec=output_tokens / total if output_tokens and total else 0.0,
            stop_reason=getattr(final, "stop_reason", None),
            refused=getattr(final, "stop_reason", None) == "refusal",
            raw={
                "usage": usage.model_dump() if hasattr(usage, "model_dump") else str(usage),
                "cache_creation_input_tokens": cache_created,
                "prompt_cache_requested": task.prompt_cache,
            },
        )


def _message_content(task: TaskSpec) -> str | list[dict[str, object]]:
    if not task.prompt_cache:
        return task.prompt
    return [
        {
            "type": "text",
            "text": task.prompt,
            "cache_control": {"type": "ephemeral"},
        }
    ]
