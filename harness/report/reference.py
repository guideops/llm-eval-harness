from __future__ import annotations

import asyncio
import csv
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from harness.config import load_env


AA_BASE_URL = "https://artificialanalysis.ai/api/v2"
AA_FREE_ENDPOINT = "/language/models/free"


def reference_dir(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "reference"


def reference_json_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return reference_dir(run_id, runs_root) / "artificial_analysis.json"


def reference_csv_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return reference_dir(run_id, runs_root) / "artificial_analysis.csv"


async def fetch_artificial_analysis_free(page: int = 1) -> dict[str, Any] | None:
    load_env()
    key = os.getenv("ARTIFICIAL_ANALYSIS_API_KEY")
    if not key:
        return None
    async with httpx.AsyncClient(base_url=AA_BASE_URL, timeout=30) as client:
        res = await client.get(AA_FREE_ENDPOINT, params={"page": page}, headers={"x-api-key": key})
        res.raise_for_status()
        return res.json()


def fetch_and_write_reference(run_id: str, page: int = 1, runs_root: Path = Path("runs")) -> Path | None:
    payload = asyncio.run(fetch_artificial_analysis_free(page=page))
    if payload is None:
        return None
    return write_reference_snapshot(run_id, payload, runs_root=runs_root, page=page)


def write_reference_snapshot(
    run_id: str,
    payload: dict[str, Any],
    runs_root: Path = Path("runs"),
    page: int = 1,
) -> Path:
    root = reference_dir(run_id, runs_root)
    root.mkdir(parents=True, exist_ok=True)
    models = normalize_artificial_analysis(payload)
    snapshot = {
        "source": "artificial_analysis",
        "base_url": AA_BASE_URL,
        "endpoint": AA_FREE_ENDPOINT,
        "page": page,
        "fetched_at_utc": datetime.now(UTC).isoformat(),
        "count": len(models),
        "models": models,
        "raw": payload,
    }
    path = reference_json_path(run_id, runs_root)
    path.write_text(json.dumps(snapshot, indent=2, default=str), encoding="utf-8")
    export_reference_csv(run_id, runs_root, snapshot)
    return path


def load_reference(run_id: str, runs_root: Path = Path("runs")) -> dict[str, Any] | None:
    path = reference_json_path(run_id, runs_root)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def export_reference_csv(
    run_id: str,
    runs_root: Path = Path("runs"),
    snapshot: dict[str, Any] | None = None,
) -> Path:
    snapshot = snapshot or load_reference(run_id, runs_root) or {"models": []}
    path = reference_csv_path(run_id, runs_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "model_name",
        "slug",
        "creator",
        "intelligence_index",
        "output_speed",
        "latency",
        "price_1m_input",
        "price_1m_output",
        "price_1m_blended",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for item in snapshot.get("models", []):
            writer.writerow({field: item.get(field, "") for field in fields})
    return path


def normalize_artificial_analysis(payload: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for item in _items(payload):
        name = _first(item, "name", "model_name", "display_name", "model")
        slug = _first(item, "slug", "id", "model_slug")
        if not name and not slug:
            continue
        out.append(
            {
                "model_name": str(name or slug),
                "slug": str(slug or name),
                "creator": _first(item, "creator", "creator_name", "organization", "provider", "lab"),
                "intelligence_index": _number(
                    _first(
                        item,
                        "intelligence_index",
                        "artificial_analysis_intelligence_index",
                        "aa_intelligence_index",
                        "quality",
                        "score",
                    )
                ),
                "output_speed": _number(_first(item, "output_speed", "tokens_per_second", "output_tokens_per_second")),
                "latency": _number(_first(item, "latency", "time_to_first_token", "ttft")),
                "price_1m_input": _number(_first(item, "price_1m_input", "input_price", "price_input")),
                "price_1m_output": _number(_first(item, "price_1m_output", "output_price", "price_output")),
                "price_1m_blended": _number(_first(item, "price_1m_blended", "blended_price", "price")),
                "raw": item,
            }
        )
    return sorted(out, key=lambda row: (row["intelligence_index"] is None, -(row["intelligence_index"] or 0), row["model_name"]))


def _items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: Any = payload
    for _ in range(4):
        if isinstance(candidates, list):
            break
        if not isinstance(candidates, dict):
            break
        next_value = None
        for key in ("data", "models", "results", "items"):
            if key in candidates:
                next_value = candidates[key]
                break
        if next_value is None:
            break
        candidates = next_value
    if not isinstance(candidates, list):
        return []
    return [item for item in candidates if isinstance(item, dict)]


def _first(item: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = _lookup(item, key)
        if value not in (None, ""):
            return value
    return None


def _lookup(item: dict[str, Any], key: str) -> Any:
    if key in item:
        return item[key]
    for parent in ("metrics", "pricing", "price", "performance", "median", "model"):
        child = item.get(parent)
        if isinstance(child, dict) and key in child:
            return child[key]
    return None


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
