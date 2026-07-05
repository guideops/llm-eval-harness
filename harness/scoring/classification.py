from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def classification_pairs(rows: list[dict[str, Any]]) -> dict[str, list[tuple[str, str]]]:
    """Per-model (expected, predicted) pairs read from raw completion score details."""
    pairs: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for row in rows:
        raw_path = row.get("raw_path")
        if not raw_path or not Path(raw_path).exists():
            continue
        raw = json.loads(Path(raw_path).read_text(encoding="utf-8"))
        details = (raw.get("raw") or {}).get("score_details") or {}
        if "predicted" not in details or "expected" not in details:
            continue
        expected = str(details["expected"])
        predicted = str(details["predicted"]) if details["predicted"] is not None else "__none__"
        pairs[row["model_name"]].append((expected, predicted))
    return dict(pairs)


def classification_report(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """Per-class precision/recall/F1 plus a confusion matrix from (expected, predicted) pairs."""
    labels = sorted({expected for expected, _ in pairs} | {predicted for _, predicted in pairs})
    confusion: dict[str, Counter[str]] = {label: Counter() for label in labels}
    for expected, predicted in pairs:
        confusion[expected][predicted] += 1
    per_class = []
    f1_values = []
    for label in labels:
        tp = confusion[label][label]
        fn = sum(confusion[label].values()) - tp
        fp = sum(confusion[other][label] for other in labels if other != label)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        support = tp + fn
        if support:
            f1_values.append(f1)
        per_class.append(
            {
                "label": label,
                "precision": precision,
                "recall": recall,
                "f1": f1,
                "support": support,
            }
        )
    correct = sum(1 for expected, predicted in pairs if expected == predicted)
    return {
        "labels": labels,
        "per_class": per_class,
        "confusion": {label: dict(confusion[label]) for label in labels},
        "accuracy": correct / len(pairs) if pairs else 0.0,
        "macro_f1": sum(f1_values) / len(f1_values) if f1_values else 0.0,
        "total": len(pairs),
    }


def classification_summary(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per-model classification report, or empty dict when the run has no classification rows."""
    return {model: classification_report(pairs) for model, pairs in classification_pairs(rows).items()}
