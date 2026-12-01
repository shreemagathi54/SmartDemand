"""Rolling-origin holdout evaluation ("backtesting") and error metrics.

For each origin t = MIN_TRAIN … n-1: fit on months 1..t ONLY, forecast the next 1–3 months,
compare with what was actually sold. No month used for testing is ever used for fitting at that
origin, so there is no leakage. All methods are tested on exactly the same origins (fair comparison).

Metrics (error e = forecast − actual):
  MAE   mean |e|                 average miss in units — the main score (lower is better)
  RMSE  sqrt(mean e²)            like MAE but large misses count more
  Bias  mean e                   > 0 tends to over-forecast, < 0 tends to under-forecast
  WAPE  Σ|e| / Σ actual          miss as a share of units sold; undefined (None) if nothing was sold
  Skill 1 − MAE / MAE(NAIVE)     > 0 beats "last month repeated"; undefined if NAIVE made no error
MAPE is not used: it divides by each month's actual sales, which are often 0 in a small shop.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from smartshop.forecasting.methods import METHODS, run_method

MIN_TRAIN = 4               # every method has enough data at the first origin (TREND needs 4)


@dataclass(frozen=True)
class FoldError:
    origin: int              # number of months used for fitting
    horizon: int             # 1, 2 or 3 months ahead
    forecast: float
    actual: float

    @property
    def error(self) -> float:
        return self.forecast - self.actual


@dataclass(frozen=True)
class Metrics:
    mae: float
    rmse: float
    bias: float
    wape: float | None
    n_errors: int
    n_origins: int


@dataclass(frozen=True)
class Evaluation:
    method: str
    metrics: Metrics | None
    folds: list[FoldError] = field(default_factory=list)
    skill_vs_naive: float | None = None


def metrics(folds: list[FoldError]) -> Metrics:
    if not folds:
        raise ValueError("no forecast errors to summarise")
    e = np.array([f.error for f in folds])
    actual_total = float(np.sum(np.abs([f.actual for f in folds])))
    return Metrics(mae=float(np.mean(np.abs(e))), rmse=float(math.sqrt(np.mean(e ** 2))), bias=float(np.mean(e)),
                   wape=float(np.sum(np.abs(e)) / actual_total) if actual_total > 0 else None,
                   n_errors=len(folds), n_origins=len({f.origin for f in folds}))


def backtest(values: np.ndarray, method: str, horizon: int, min_train: int = MIN_TRAIN) -> Evaluation:
    n = len(values)
    if min_train < METHODS[method].min_history:
        raise ValueError("min_train is smaller than the method's minimum history")
    folds = []
    for t in range(min_train, n):
        forecast, _ = run_method(method, values[:t], horizon)          # training data: months before t only
        actual = values[t:t + horizon]
        folds += [FoldError(t, k + 1, float(forecast[k]), float(actual[k])) for k in range(len(actual))]
    return Evaluation(method, metrics(folds) if folds else None, folds)


def evaluate_all(values: np.ndarray, horizon: int, min_train: int = MIN_TRAIN) -> dict[str, Evaluation]:
    results = {code: backtest(values, code, horizon, min_train) for code in METHODS}
    naive = results["NAIVE"].metrics
    for code, ev in results.items():
        if ev.metrics and naive and naive.mae > 0:
            results[code] = Evaluation(code, ev.metrics, ev.folds, 1 - ev.metrics.mae / naive.mae)
    return results
