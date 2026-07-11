from __future__ import annotations

import os
import time
from typing import Any

import httpx

from harness.config import ModelSpec, TaskSpec
from harness.providers.base import Completion, Provider


def ollama_base_url() -> str:
    return os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")


async def ollama_status(timeout_s: float = 2.0) -> dict[str, Any]:
    base_url = ollama_base_url()
    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            res = await client.get(f"{base_url}/api/tags")
            res.raise_for_status()
            data = res.json()
    except Exception as exc:
        return {"available": False, "base_url": base_url, "models": [], "error": str(exc)}
    models = [
        {
            "name": item.get("name", ""),
            "size": item.get("size"),
            "modified_at": item.get("modified_at"),
        }
        for item in data.get("models", [])
        if isinstance(item, dict)
    ]
    return {"available": True, "base_url": base_url, "models": models, "error": None}


def ollama_status_sync(timeout_s: float = 2.0) -> dict[str, Any]:
    import asyncio

    return asyncio.run(ollama_status(timeout_s=timeout_s))


class OllamaProvider(Provider):
    async def generate(self, task: TaskSpec, model: ModelSpec) -> Completion:
        t0 = time.perf_counter()
        options: dict[str, Any] = {"num_predict": model.max_tokens}
        if model.temperature is not None:
            options["temperature"] = model.temperature
        if model.seed is not None:
            options["seed"] = model.seed
        # /api/generate is prompt-based; render prior turns as a transcript.
        prompt = task.prompt
        if task.history:
            transcript = "\n".join(f"{turn['role']}: {turn['content']}" for turn in task.history)
            prompt = f"{transcript}\nuser: {task.prompt}\nassistant:"
        payload: dict[str, Any] = {
            "model": model.id,
            "prompt": prompt,
            "stream": False,
            "options": options,
        }
        if task.system:
            payload["system"] = task.system
        try:
            async with httpx.AsyncClient(timeout=None) as client:
                res = await client.post(
                    f"{ollama_base_url()}/api/generate",
                    json=payload,
                    timeout=model.extra.get("timeout_s", 120),
                )
                res.raise_for_status()
                data = res.json()
        except Exception as exc:
            return Completion(text="", total_s=time.perf_counter() - t0, error=str(exc))
        total = time.perf_counter() - t0
        text = data.get("response", "")
        output_tokens = int(data.get("eval_count") or len(text.split()))
        return Completion(
            text=text,
            input_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=output_tokens,
            total_s=total,
            ttft_s=total,
            ttfa_s=total,
            tokens_per_sec=output_tokens / total if output_tokens and total else 0.0,
            stop_reason=data.get("done_reason"),
            raw=data,
        )
