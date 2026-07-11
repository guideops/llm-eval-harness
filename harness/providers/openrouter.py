from __future__ import annotations

import asyncio
import base64
import os
import time
from pathlib import Path
from typing import Any

from openai import OpenAI

from harness.config import ModelSpec, TaskSpec, load_env
from harness.providers.base import Completion, Provider, run_sync_with_timeout


def _get_attr(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _jsonable(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if isinstance(obj, dict):
        return {key: _jsonable(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_jsonable(item) for item in obj]
    if isinstance(obj, tuple):
        return [_jsonable(item) for item in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    if hasattr(obj, "__dict__"):
        return {key: _jsonable(value) for key, value in vars(obj).items() if not key.startswith("_")}
    return str(obj)


def _user_content(task: TaskSpec) -> str | list[dict[str, Any]]:
    if not task.image_paths:
        return task.prompt
    parts: list[dict[str, Any]] = []
    for path in task.image_paths:
        data = base64.standard_b64encode(Path(path).read_bytes()).decode("ascii")
        media = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}.get(
            Path(path).suffix.lower(), "image/png"
        )
        parts.append({"type": "image_url", "image_url": {"url": f"data:{media};base64,{data}"}})
    parts.append({"type": "text", "text": task.prompt})
    return parts


def _usage_metrics(usage: Any) -> dict[str, Any]:
    completion_details = _get_attr(usage, "completion_tokens_details", {}) or {}
    prompt_details = _get_attr(usage, "prompt_tokens_details", {}) or {}
    return {
        "input_tokens": int(_get_attr(usage, "prompt_tokens", 0) or 0),
        "output_tokens": int(_get_attr(usage, "completion_tokens", 0) or 0),
        "reasoning_tokens": int(_get_attr(completion_details, "reasoning_tokens", 0) or 0),
        "cached_tokens": int(_get_attr(prompt_details, "cached_tokens", 0) or 0),
        "cost_usd": float(_get_attr(usage, "cost", 0.0) or 0.0),
    }


class OpenRouterProvider(Provider):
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
        client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=os.environ["OPENROUTER_API_KEY"],
            timeout=request_timeout_s,
        )
        t0 = time.perf_counter()
        ttft = None
        parts: list[str] = []
        usage = None
        finish_reason = None
        messages: list[dict[str, Any]] = []
        if task.system:
            messages.append({"role": "system", "content": task.system})
        messages.extend({"role": turn["role"], "content": turn["content"]} for turn in task.history)
        messages.append({"role": "user", "content": _user_content(task)})
        request_kwargs: dict[str, Any] = {
            "model": model.id,
            "messages": messages,
            "max_tokens": model.max_tokens,
            "stream": True,
        }
        if model.temperature is not None:
            request_kwargs["temperature"] = model.temperature
        if model.seed is not None:
            request_kwargs["seed"] = model.seed
        try:
            stream = client.chat.completions.create(**request_kwargs)
            for chunk in stream:
                if _get_attr(chunk, "usage"):
                    usage = _get_attr(chunk, "usage")
                choices = _get_attr(chunk, "choices", [])
                if choices:
                    chunk_finish = _get_attr(choices[0], "finish_reason")
                    if chunk_finish:
                        finish_reason = chunk_finish
                    delta = _get_attr(choices[0], "delta")
                    content = _get_attr(delta, "content")
                    if content:
                        if ttft is None:
                            ttft = time.perf_counter() - t0
                        parts.append(content)
        except Exception as exc:
            return Completion(text="", total_s=time.perf_counter() - t0, error=str(exc))

        total = time.perf_counter() - t0
        text = "".join(parts)
        usage_metrics = _usage_metrics(usage)
        output_tokens = usage_metrics["output_tokens"]
        return Completion(
            text=text,
            input_tokens=usage_metrics["input_tokens"],
            output_tokens=output_tokens,
            reasoning_tokens=usage_metrics["reasoning_tokens"],
            cached_tokens=usage_metrics["cached_tokens"],
            cost_usd=usage_metrics["cost_usd"],
            ttft_s=ttft,
            ttfa_s=ttft,
            total_s=total,
            tokens_per_sec=output_tokens / total if output_tokens and total else 0.0,
            stop_reason=finish_reason,
            raw={"usage": _jsonable(usage), "finish_reason": finish_reason},
        )
