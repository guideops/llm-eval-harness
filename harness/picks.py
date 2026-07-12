"""Human blind-comparison picks.

Global append-only event store at `runs/picks.json` — a pick is inherently a
cross-run event (the winner row may come from a different run than its
contenders), so it cannot live inside any single run directory. Each event
stores `{run_id, row_id, model_name}` triples so model identity survives run
deletion. The leaderboard is recomputed on read; no derived state is stored.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PICKS_FILE = "picks.json"


def _picks_path(runs_root: Path) -> Path:
    return runs_root / PICKS_FILE


def _read_events(runs_root: Path) -> list[dict[str, Any]]:
    path = _picks_path(runs_root)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    events = data.get("events") if isinstance(data, dict) else data
    return events if isinstance(events, list) else []


def add_pick(
    task_id: str,
    winner: dict[str, Any],
    contenders: list[dict[str, Any]],
    runs_root: Path = Path("runs"),
) -> dict[str, Any]:
    events = _read_events(runs_root)
    event = {
        "picked_at_utc": datetime.now(timezone.utc).isoformat(),
        "task_id": task_id,
        "winner": winner,
        "contenders": contenders,
    }
    events.append(event)
    runs_root.mkdir(parents=True, exist_ok=True)
    _picks_path(runs_root).write_text(
        json.dumps({"events": events}, indent=2), encoding="utf-8"
    )
    return load_picks(runs_root)


def load_picks(runs_root: Path = Path("runs")) -> dict[str, Any]:
    events = _read_events(runs_root)
    wins: dict[str, int] = {}
    appearances: dict[str, int] = {}
    for event in events:
        winner_name = (event.get("winner") or {}).get("model_name")
        if winner_name:
            wins[winner_name] = wins.get(winner_name, 0) + 1
        for ref in event.get("contenders") or []:
            name = ref.get("model_name")
            if name:
                appearances[name] = appearances.get(name, 0) + 1
    leaderboard = [
        {
            "model_name": name,
            "wins": wins.get(name, 0),
            "appearances": count,
            "win_rate": (wins.get(name, 0) / count) if count else 0.0,
        }
        for name, count in appearances.items()
    ]
    leaderboard.sort(key=lambda item: (-item["win_rate"], -item["wins"], item["model_name"]))
    return {"events": events, "leaderboard": leaderboard}
