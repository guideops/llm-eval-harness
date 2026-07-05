from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
import queue
import threading
from typing import Any

from harness.config import ModelSpec, TaskSpec


@dataclass
class Completion:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0
    ttft_s: float | None = None
    ttfa_s: float | None = None
    total_s: float = 0.0
    tokens_per_sec: float = 0.0
    refused: bool = False
    stop_reason: str | None = None
    error: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Provider(ABC):
    @abstractmethod
    async def generate(self, task: TaskSpec, model: ModelSpec) -> Completion:
        raise NotImplementedError


def run_sync_with_timeout(func: Any, timeout_s: float) -> Any:
    results: queue.Queue[tuple[bool, Any]] = queue.Queue(maxsize=1)

    def target() -> None:
        try:
            results.put((True, func()))
        except Exception as exc:
            results.put((False, exc))

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout_s)
    if thread.is_alive():
        raise TimeoutError(f"provider request timed out after {timeout_s:.1f}s")
    ok, result = results.get_nowait()
    if ok:
        return result
    raise result
