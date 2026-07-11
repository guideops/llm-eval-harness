from __future__ import annotations

import asyncio
import base64
import time
from pathlib import Path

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
            "messages": [
                *[{"role": turn["role"], "content": turn["content"]} for turn in task.history],
                {"role": "user", "content": _message_content(task)},
            ],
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
    if not task.prompt_cache and not task.image_paths:
        return task.prompt
    blocks: list[dict[str, object]] = [_image_block(path) for path in task.image_paths]
    text_block: dict[str, object] = {"type": "text", "text": task.prompt}
    if task.prompt_cache:
        text_block["cache_control"] = {"type": "ephemeral"}
    blocks.append(text_block)
    return blocks


def _image_block(path: str) -> dict[str, object]:
    data = base64.standard_b64encode(Path(path).read_bytes()).decode("ascii")
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": _media_type(path),
            "data": data,
        },
    }


def _media_type(path: str) -> str:
    suffix = Path(path).suffix.lower()
    return {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}.get(suffix, "image/png")
