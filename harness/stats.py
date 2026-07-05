from __future__ import annotations

import random
from statistics import mean
from typing import Sequence


def bootstrap_ci(
    values: Sequence[float],
    n_boot: int = 2000,
    confidence: float = 0.95,
    seed: int = 7,
) -> tuple[float, float]:
    """Percentile bootstrap CI for the mean of `values`."""
    if not values:
        return (0.0, 0.0)
    if len(values) == 1:
        return (values[0], values[0])
    rng = random.Random(seed)
    n = len(values)
    means = sorted(mean(rng.choices(values, k=n)) for _ in range(n_boot))
    alpha = (1.0 - confidence) / 2.0
    lo = means[int(alpha * n_boot)]
    hi = means[min(n_boot - 1, int((1.0 - alpha) * n_boot))]
    return (lo, hi)


def delta_significance(
    base: Sequence[float],
    candidate: Sequence[float],
    n_boot: int = 2000,
    confidence: float = 0.95,
    seed: int = 7,
) -> dict[str, float | bool]:
    """Bootstrap CI on candidate-mean minus base-mean.

    Significant only when the CI excludes zero. Independent resampling; suitable
    for unpaired model-level score lists.
    """
    if not base or not candidate:
        return {"delta": 0.0, "ci_low": 0.0, "ci_high": 0.0, "significant": False}
    rng = random.Random(seed)
    deltas = sorted(
        mean(rng.choices(candidate, k=len(candidate))) - mean(rng.choices(base, k=len(base)))
        for _ in range(n_boot)
    )
    alpha = (1.0 - confidence) / 2.0
    lo = deltas[int(alpha * n_boot)]
    hi = deltas[min(n_boot - 1, int((1.0 - alpha) * n_boot))]
    delta = mean(candidate) - mean(base)
    return {
        "delta": delta,
        "ci_low": lo,
        "ci_high": hi,
        "significant": bool(lo > 0.0 or hi < 0.0),
    }
