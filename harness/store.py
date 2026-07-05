from __future__ import annotations

import csv
import json
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

from harness.providers.base import Completion
from harness.scoring.programmatic import ScoreResult


SCHEMA = """
create table if not exists results (
  row_id text primary key,
  run_id text not null,
  suite text not null,
  task_id text not null,
  track text not null,
  model_name text not null,
  model_id text not null,
  provider text not null,
  repeat integer not null,
  effort text,
  score real not null,
  passed integer not null,
  text text not null,
  input_tokens integer,
  output_tokens integer,
  reasoning_tokens integer,
  cached_tokens integer,
  cost_usd real,
  ttft_s real,
  ttfa_s real,
  total_s real,
  tokens_per_sec real,
  refused integer,
  stop_reason text,
  failure_mode text,
  judge_cost_usd real,
  task_fingerprint text,
  error text,
  raw_path text,
  artifact_path text
);
"""

MIGRATION_COLUMNS = {
    "stop_reason": "text",
    "failure_mode": "text",
    "judge_cost_usd": "real",
    "task_fingerprint": "text",
}


class RunStore:
    def __init__(self, run_id: str, root: Path = Path("runs")) -> None:
        self.run_id = run_id
        self.root = root / run_id
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "raw").mkdir(exist_ok=True)
        (self.root / "artifacts").mkdir(exist_ok=True)
        self.db_path = self.root / "results.sqlite"
        self.conn = sqlite3.connect(self.db_path)
        self.conn.execute(SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        existing = {row[1] for row in self.conn.execute("pragma table_info(results)").fetchall()}
        for column, column_type in MIGRATION_COLUMNS.items():
            if column not in existing:
                self.conn.execute(f"alter table results add column {column} {column_type}")

    @classmethod
    def open_existing(cls, run_id: str, root: Path = Path("runs")) -> "RunStore":
        return cls(run_id, root)

    def has_row(self, row_id: str) -> bool:
        row = self.conn.execute("select 1 from results where row_id = ?", (row_id,)).fetchone()
        return row is not None

    def save(
        self,
        row_id: str,
        suite: str,
        task_id: str,
        track: str,
        model_name: str,
        model_id: str,
        provider: str,
        repeat: int,
        effort: str | None,
        completion: Completion,
        score: ScoreResult,
        artifact_path: str | None = None,
        failure_mode: str | None = None,
        judge_cost_usd: float = 0.0,
        task_fingerprint: str | None = None,
    ) -> None:
        raw_path = self.root / "raw" / f"{row_id}.json"
        raw_path.write_text(json.dumps(completion.to_dict(), indent=2, default=str), encoding="utf-8")
        columns = {
            "row_id": row_id,
            "run_id": self.run_id,
            "suite": suite,
            "task_id": task_id,
            "track": track,
            "model_name": model_name,
            "model_id": model_id,
            "provider": provider,
            "repeat": repeat,
            "effort": effort,
            "score": score.score,
            "passed": int(score.passed),
            "text": completion.text,
            "input_tokens": completion.input_tokens,
            "output_tokens": completion.output_tokens,
            "reasoning_tokens": completion.reasoning_tokens,
            "cached_tokens": completion.cached_tokens,
            "cost_usd": completion.cost_usd,
            "ttft_s": completion.ttft_s,
            "ttfa_s": completion.ttfa_s,
            "total_s": completion.total_s,
            "tokens_per_sec": completion.tokens_per_sec,
            "refused": int(completion.refused),
            "stop_reason": completion.stop_reason,
            "failure_mode": failure_mode,
            "judge_cost_usd": judge_cost_usd,
            "task_fingerprint": task_fingerprint,
            "error": completion.error,
            "raw_path": str(raw_path),
            "artifact_path": artifact_path,
        }
        names = ", ".join(f'"{name}"' for name in columns)
        placeholders = ", ".join("?" for _ in columns)
        self.conn.execute(
            f"insert or replace into results ({names}) values ({placeholders})",
            tuple(columns.values()),
        )
        self.conn.commit()

    def rows(self) -> list[dict[str, Any]]:
        cur = self.conn.execute("select * from results order by track, task_id, model_name, repeat")
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    def update_score(
        self,
        row_id: str,
        score: ScoreResult,
        artifact_path: str | None = None,
        failure_mode: str | None = None,
        judge_cost_usd: float | None = None,
    ) -> None:
        self.conn.execute(
            "update results set score = ?, passed = ?, artifact_path = coalesce(?, artifact_path), "
            "failure_mode = coalesce(?, failure_mode), judge_cost_usd = coalesce(?, judge_cost_usd) "
            "where row_id = ?",
            (score.score, int(score.passed), artifact_path, failure_mode, judge_cost_usd, row_id),
        )
        self.conn.commit()

    def read_completion(self, row: dict[str, Any]) -> Completion:
        raw_path = row.get("raw_path")
        if raw_path and Path(raw_path).exists():
            data = json.loads(Path(raw_path).read_text(encoding="utf-8"))
            return Completion(**data)
        return Completion(
            text=row.get("text") or "",
            input_tokens=int(row.get("input_tokens") or 0),
            output_tokens=int(row.get("output_tokens") or 0),
            reasoning_tokens=int(row.get("reasoning_tokens") or 0),
            cached_tokens=int(row.get("cached_tokens") or 0),
            cost_usd=float(row.get("cost_usd") or 0.0),
            ttft_s=row.get("ttft_s"),
            ttfa_s=row.get("ttfa_s"),
            total_s=float(row.get("total_s") or 0.0),
            tokens_per_sec=float(row.get("tokens_per_sec") or 0.0),
            refused=bool(row.get("refused")),
            stop_reason=row.get("stop_reason"),
            error=row.get("error"),
        )

    def export_json(self) -> Path:
        path = self.root / "results.json"
        path.write_text(json.dumps(self.rows(), indent=2, default=str), encoding="utf-8")
        return path

    def export_csv(self) -> Path:
        rows = self.rows()
        path = self.root / "results.csv"
        if rows:
            with path.open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
        else:
            path.write_text("", encoding="utf-8")
        return path

    def export_all(self) -> None:
        self.export_csv()
        self.export_json()
        self._index_history()

    def _index_history(self) -> None:
        # Populate the cross-run longitudinal index. Never let indexing failures
        # break a run's exports.
        try:
            from harness.longitudinal import index_run

            index_run(self.run_id, self.root.parent)
        except Exception:
            pass

    def bundle(self) -> Path:
        self.export_all()
        bundle_path = self.root.with_suffix(".zip")
        with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(self.root.rglob("*")):
                if path.is_file():
                    zf.write(path, path.relative_to(self.root.parent))
        return bundle_path
