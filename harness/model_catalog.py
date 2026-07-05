from __future__ import annotations

import asyncio
import csv
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from harness.config import load_env


OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
DEFAULT_OPENROUTER_CATALOG = Path("runs/model_catalog/openrouter_models.json")


async def fetch_openrouter_models() -> dict[str, Any]:
    load_env()
    headers = {}
    key = os.getenv("OPENROUTER_API_KEY")
    if key:
        headers["Authorization"] = f"Bearer {key}"
    async with httpx.AsyncClient(timeout=30) as client:
        res = await client.get(OPENROUTER_MODELS_URL, headers=headers)
        res.raise_for_status()
        return res.json()


def fetch_and_write_openrouter_catalog(output: Path = DEFAULT_OPENROUTER_CATALOG) -> Path:
    payload = asyncio.run(fetch_openrouter_models())
    return write_openrouter_catalog(payload, output)


def write_openrouter_catalog(payload: dict[str, Any], output: Path = DEFAULT_OPENROUTER_CATALOG) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    models = normalize_openrouter_models(payload)
    snapshot = {
        "source": "openrouter",
        "endpoint": OPENROUTER_MODELS_URL,
        "fetched_at_utc": datetime.now(UTC).isoformat(),
        "count": len(models),
        "models": models,
        "raw": payload,
    }
    output.write_text(json.dumps(snapshot, indent=2, default=str), encoding="utf-8")
    export_openrouter_catalog_csv(output.with_suffix(".csv"), snapshot)
    return output


def load_openrouter_catalog(path: Path = DEFAULT_OPENROUTER_CATALOG) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def sync_openrouter_models_from_catalog(
    models_path: Path = Path("harness/models.yaml"),
    catalog_path: Path = DEFAULT_OPENROUTER_CATALOG,
    write: bool = False,
) -> dict[str, Any]:
    snapshot = load_openrouter_catalog(catalog_path)
    if snapshot is None:
        raise FileNotFoundError(f"No OpenRouter catalog at {catalog_path}")
    data = yaml.safe_load(models_path.read_text(encoding="utf-8")) or {}
    models = data.get("models", [])
    if not isinstance(models, list):
        raise ValueError(f"{models_path} must contain a models list")

    catalog = {
        item["id"]: item
        for item in snapshot.get("models", [])
        if isinstance(item, dict) and item.get("id")
    }
    changes: list[dict[str, Any]] = []
    missing: list[dict[str, str]] = []
    matched = 0
    fields = [
        "context_window_tokens",
        "price_input_per_million",
        "price_output_per_million",
    ]

    for model in models:
        if not isinstance(model, dict) or model.get("provider") != "openrouter":
            continue
        catalog_model = catalog.get(str(model.get("id", "")))
        if catalog_model is None:
            missing.append({"name": str(model.get("name", "")), "id": str(model.get("id", ""))})
            continue
        matched += 1
        for field in fields:
            new_value = catalog_model.get(field)
            if new_value is None:
                continue
            old_value = model.get(field)
            if old_value == new_value:
                continue
            changes.append(
                {
                    "name": str(model.get("name", "")),
                    "id": str(model.get("id", "")),
                    "field": field,
                    "old": old_value,
                    "new": new_value,
                }
            )
            if write:
                model[field] = new_value

    if write and changes:
        models_path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=False), encoding="utf-8")

    return {
        "models_path": str(models_path),
        "catalog_path": str(catalog_path),
        "write": write,
        "matched": matched,
        "missing": missing,
        "changes": changes,
    }


def export_openrouter_catalog_csv(path: Path, snapshot: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "id",
        "name",
        "provider",
        "context_window_tokens",
        "price_input_per_million",
        "price_output_per_million",
        "supports_tools",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for model in snapshot.get("models", []):
            writer.writerow({field: model.get(field, "") for field in fields})
    return path


def normalize_openrouter_models(payload: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for item in _items(payload):
        model_id = _first(item, "id", "slug")
        if not model_id:
            continue
        pricing = item.get("pricing") if isinstance(item.get("pricing"), dict) else {}
        top_provider = item.get("top_provider") if isinstance(item.get("top_provider"), dict) else {}
        architecture = item.get("architecture") if isinstance(item.get("architecture"), dict) else {}
        out.append(
            {
                "id": str(model_id),
                "name": str(_first(item, "name", "display_name") or model_id),
                "provider": str(model_id).split("/", 1)[0] if "/" in str(model_id) else "",
                "context_window_tokens": _int(
                    _first(item, "context_length", "context_window", "context_window_tokens")
                    or _first(top_provider, "context_length", "context_window", "context_window_tokens")
                ),
                "price_input_per_million": _price_per_million(_first(pricing, "prompt", "input")),
                "price_output_per_million": _price_per_million(_first(pricing, "completion", "output")),
                "supports_tools": _bool(
                    _first(item, "supports_tools", "tool_use")
                    or _first(top_provider, "supports_tools", "tool_use")
                    or _first(architecture, "supports_tools", "tool_use")
                ),
                "raw": item,
            }
        )
    return sorted(out, key=lambda row: row["id"])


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
        value = item.get(key)
        if value not in (None, ""):
            return value
    return None


def _int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _price_per_million(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number == 0:
        return 0.0
    return number * 1_000_000 if number < 0.01 else number


def _bool(value: Any) -> bool | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return bool(value)
