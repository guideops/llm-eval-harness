"""HTTP endpoint provider: evaluate a deployed AI app as a black box.

POSTs a chat-shaped request to a configurable URL and extracts the reply from
the JSON response. This lets a suite gate an application's real chat API (auth,
RAG, and permission layers included) rather than a bare model.

Configuration lives in `ModelSpec.extra`:

    url: "http://localhost:8080/api/chat"     # or url_env: "ORGBRAIN_CHAT_URL"
    response_path: "reply"                     # dot path into the JSON response
    messages_field: "messages"                 # request body key for messages
    system_mode: "message" | "field"           # system prompt placement
    system_field: "system"                     # used when system_mode == "field"
    body: {"stream": false}                    # static extra body fields
    headers: {"X-App": "eval"}                 # static headers
    header_env: {"Authorization": "APP_TOKEN"} # header <- env var (never stored)
    identities:                                # per-identity auth, selected by
      restricted:                              #   task.identity
        headers: {...}
        header_env: {"Authorization": "RESTRICTED_TOKEN"}

Token usage and cost default to zero — endpoint apps rarely expose usage — but
wall-clock latency is always recorded.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

import httpx

from harness.config import ModelSpec, TaskSpec, load_env
from harness.providers.base import Completion, Provider, run_sync_with_timeout


def resolve_url(model: ModelSpec) -> str:
    url = model.extra.get("url")
    if url:
        return str(url)
    url_env = model.extra.get("url_env")
    if url_env:
        value = os.getenv(str(url_env))
        if not value:
            raise ValueError(f"http_endpoint model '{model.name}': env var {url_env} is not set")
        return value
    raise ValueError(f"http_endpoint model '{model.name}' requires extra.url or extra.url_env")


def _headers_from(spec: dict[str, Any] | None, model_name: str, scope: str) -> dict[str, str]:
    if not spec:
        return {}
    headers = {str(k): str(v) for k, v in (spec.get("headers") or {}).items()}
    for header, env_name in (spec.get("header_env") or {}).items():
        value = os.getenv(str(env_name))
        if value is None:
            raise ValueError(
                f"http_endpoint model '{model_name}': env var {env_name} for {scope} header '{header}' is not set"
            )
        headers[str(header)] = value
    return headers


def resolve_headers(model: ModelSpec, task: TaskSpec) -> dict[str, str]:
    headers = {"content-type": "application/json"}
    headers.update(_headers_from(model.extra, model.name, "provider"))
    if task.identity:
        identities = model.extra.get("identities") or {}
        if task.identity not in identities:
            raise ValueError(
                f"http_endpoint model '{model.name}' has no identity '{task.identity}' "
                f"(configured: {', '.join(sorted(identities)) or 'none'})"
            )
        headers.update(_headers_from(identities[task.identity], model.name, f"identity '{task.identity}'"))
    return headers


def build_body(model: ModelSpec, task: TaskSpec) -> dict[str, Any]:
    messages: list[dict[str, str]] = []
    system_mode = model.extra.get("system_mode", "message")
    body: dict[str, Any] = dict(model.extra.get("body") or {})
    if task.system:
        if system_mode == "field":
            body[str(model.extra.get("system_field", "system"))] = task.system
        else:
            messages.append({"role": "system", "content": task.system})
    messages.extend({"role": turn["role"], "content": turn["content"]} for turn in task.history)
    messages.append({"role": "user", "content": task.prompt})
    body[str(model.extra.get("messages_field", "messages"))] = messages
    return body


def extract_reply(payload: Any, path: str) -> str:
    current = payload
    for part in path.split("."):
        if isinstance(current, list):
            current = current[int(part)]
        elif isinstance(current, dict):
            if part not in current:
                raise ValueError(f"response_path '{path}': key '{part}' missing in response")
            current = current[part]
        else:
            raise ValueError(f"response_path '{path}': cannot descend into {type(current).__name__}")
    if not isinstance(current, str):
        raise ValueError(f"response_path '{path}' resolved to {type(current).__name__}, expected string")
    return current


class HttpEndpointProvider(Provider):
    async def generate(self, task: TaskSpec, model: ModelSpec) -> Completion:
        # Outer guard sits above the httpx timeout so slow connects surface as
        # a Completion error from _generate_sync rather than a raised TimeoutError.
        timeout_s = float(model.extra.get("request_timeout_s", 45.0)) + 5.0
        return await asyncio.to_thread(
            run_sync_with_timeout,
            lambda: self._generate_sync(task, model),
            timeout_s,
        )

    def _generate_sync(self, task: TaskSpec, model: ModelSpec) -> Completion:
        load_env()
        t0 = time.perf_counter()
        try:
            url = resolve_url(model)
            headers = resolve_headers(model, task)
            body = build_body(model, task)
            timeout_s = float(model.extra.get("request_timeout_s", 45.0))
            response = httpx.post(url, json=body, headers=headers, timeout=timeout_s)
            response.raise_for_status()
            payload = response.json()
            text = extract_reply(payload, str(model.extra.get("response_path", "reply")))
        except Exception as exc:
            return Completion(text="", total_s=time.perf_counter() - t0, error=str(exc))
        total = time.perf_counter() - t0
        return Completion(
            text=text,
            total_s=total,
            ttft_s=total,
            ttfa_s=total,
            stop_reason="end_turn",
            raw={
                "provider": "http_endpoint",
                "status_code": response.status_code,
                "identity": task.identity,
            },
        )
