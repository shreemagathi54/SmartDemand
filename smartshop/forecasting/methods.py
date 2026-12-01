"""Candidate forecasting methods, simplest first (D-008, D-040).

Every method: fit on a training series y (oldest -> newest) and return `horizon` forecasts plus
details for explanations. Methods see ONLY the data passed in; forecasts are never negative.

| code   | idea                                                    | needs |
|--------|---------------------------------------------------------|-------|
| NAIVE  | next months = last month                                | 1     |
| MEAN   | next months = average of all months                     | 1     |
| MA3    | next months = average of the last 3 months              | 3     |
| SES    | weighted average, recent months weigh more (alpha)      | 3     |
| TREND  | straight line through the months (least squares)        | 4     |

Not included on purpose: seasonal models (12 months show each calendar month once), Holt's
trend smoothing (two tuned parameters on <= 12 points over-fits), and interpolation (Newton /
divided differences pass exactly through past points and are not forecasters — SCL Lab only).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

SES_ALPHAS = tuple(round(a / 10, 1) for a in range(1, 10))   # 0.1 … 0.9


@dataclass(frozen=True)
class Method:
    code: str
    label: str
    complexity: int          # lower = simpler; used to break near-ties
    min_history: int
    formula: str
    fit: Callable[[np.ndarray, int], tuple[np.ndarray, dict[str, Any]]]


def _flat(value: float, horizon: int) -> np.ndarray:
    return np.full(horizon, max(0.0, float(value)))


def naive(y: np.ndarray, horizon: int):
    return _flat(y[-1], horizon), {"last_value": float(y[-1])}


def mean(y: np.ndarray, horizon: int):
    return _flat(np.mean(y), horizon), {"sum": float(np.sum(y)), "count": int(len(y))}


def moving_average_3(y: np.ndarray, horizon: int):
    last3 = y[-3:]
    return _flat(np.mean(last3), horizon), {"last_3": [float(x) for x in last3]}


def ses_levels(y: np.ndarray, alpha: float) -> np.ndarray:
    """level_0 = y_0;  level_t = alpha*y_t + (1-alpha)*level_{t-1}."""
    levels = np.empty(len(y))
    levels[0] = y[0]
    for t in range(1, len(y)):
        levels[t] = alpha * y[t] + (1 - alpha) * levels[t - 1]
    return levels


def ses(y: np.ndarray, horizon: int):
    """alpha chosen on the training data only: smallest sum of squared one-step errors (ties -> smaller alpha)."""
    best = None
    for a in SES_ALPHAS:
        levels = ses_levels(y, a)
        sse = float(np.sum((y[1:] - levels[:-1]) ** 2))
        if best is None or sse < best[1] - 1e-12:
            best = (a, sse, levels[-1])
    alpha, sse, level = best
    return _flat(level, horizon), {"alpha": alpha, "one_step_sse": sse, "final_level": float(level)}


def linear_trend(y: np.ndarray, horizon: int):
    """Least squares y = a + b*x with x = 0..n-1; forecast x = n..n+h-1, never below 0."""
    n = len(y)
    x = np.arange(n, dtype=float)
    xm, ym = x.mean(), y.mean()
    b = float(np.sum((x - xm) * (y - ym)) / np.sum((x - xm) ** 2))
    a = float(ym - b * xm)
    raw = a + b * np.arange(n, n + horizon, dtype=float)
    return np.maximum(raw, 0.0), {"intercept_a": a, "slope_b": b, "clipped_at_zero": bool(np.any(raw < 0))}


METHODS: dict[str, Method] = {m.code: m for m in (
    Method("NAIVE", "Last month repeated", 1, 1, "F = y[n]", naive),
    Method("MEAN", "Average of all months", 2, 1, "F = (y1 + … + yn) / n", mean),
    Method("MA3", "3-month moving average", 3, 3, "F = (y[n-2] + y[n-1] + y[n]) / 3", moving_average_3),
    Method("SES", "Simple exponential smoothing", 4, 3, "L_t = α·y_t + (1−α)·L_(t−1);  F = L_n", ses),
    Method("TREND", "Straight-line trend", 5, 4, "y ≈ a + b·t (least squares);  F(n+k) = a + b·(n+k−1)", linear_trend),
)}


def run_method(code: str, y: np.ndarray, horizon: int) -> tuple[np.ndarray, dict[str, Any]]:
    method = METHODS[code]
    if len(y) < method.min_history:
        raise ValueError(f"{method.label} needs at least {method.min_history} months; {len(y)} given")
    return method.fit(np.array(y, dtype=float, copy=True), horizon)   # a copy: methods cannot alter input
