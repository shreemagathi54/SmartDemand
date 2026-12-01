"""Demand forecasting engine: prepare the monthly series, check data quality, test the methods on past months,
choose one and forecast 3 months.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

from common.scl.applied import interpolate_gaps, solve_trend


# ================================================================== forecasting
# Demand forecasting engine (Phase 5). Pure Python + NumPy: no Streamlit, no SQLite.
#
# Numerical methods from common.scl are used in two places: Newton interpolation estimates
# missing months between recorded months (series), and Gauss-Seidel solves the TREND method's
# least-squares equations (methods). Interpolation is never used to forecast.
#
# Modules:
#   series      prepare a monthly series (window, missing months, partial month, clipping)
#   quality     data-quality flags (short history, zeros, outliers, irregularity, staleness)
#   methods     candidate methods (baselines first)
#   evaluation  rolling-origin holdout testing and error metrics
#   engine      method selection, manual override, past-error ranges, explanations
#
# Change ALGORITHM_VERSION whenever a change could alter any forecast; it is stored with every run.

ALGORITHM_VERSION = "1.1.0"


# ================================================================== series
# Turn recorded monthly sales into the series a forecast uses.
#
# Rules:
# * The current month (as_of_month) is incomplete and never used; neither is anything later.
# * The series runs over complete months only and is limited to the latest `max_history` (12).
# * Missing months (no record at all) between the first record and the last complete month:
#     policy "INTERPOLATE" (default) -> a run of at most 3 missing months BETWEEN two recorded months is
#                          estimated by Newton interpolation from the neighbouring months
#                          (common.scl.applied.interpolate_gaps); any other missing month
#                          (e.g. after the last recorded month) is treated as zero sales and listed;
#     policy "ZERO"    -> every missing month is treated as zero sales and listed;
#     policy "EXCLUDE" -> only the latest unbroken run of recorded months is used.
# * Negative values (should be impossible in this database) are clipped to 0 and listed.

MISSING_INTERPOLATE, MISSING_ZERO, MISSING_EXCLUDE = "INTERPOLATE", "ZERO", "EXCLUDE"
MISSING_POLICIES = (MISSING_INTERPOLATE, MISSING_ZERO, MISSING_EXCLUDE)


def month_add(month: str, k: int) -> str:
    y, m = int(month[:4]), int(month[5:7])
    total = y * 12 + (m - 1) + k
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def month_range(first: str, last: str) -> list[str]:
    out, m = [], first
    while m <= last:
        out.append(m)
        m = month_add(m, 1)
    return out


@dataclass(frozen=True)
class PreparedSeries:
    months: list[str]
    values: np.ndarray                         # float, non-negative, one per month in `months`
    origins: list[str]                         # RECORDED / INTERPOLATED / ASSUMED_ZERO / CLIPPED per month
    as_of_month: str
    last_complete_month: str
    assumed_zero_months: list[str] = field(default_factory=list)
    clipped_months: list[str] = field(default_factory=list)
    partial_or_future_months_ignored: list[str] = field(default_factory=list)
    older_months_ignored: int = 0
    excluded_gap_months: list[str] = field(default_factory=list)
    last_recorded_month: str | None = None
    interpolated_months: list[str] = field(default_factory=list)
    interpolations: list[dict[str, Any]] = field(default_factory=list)   # working, for the explanation

    @property
    def n(self) -> int:
        return len(self.months)

    def forecast_months(self, horizon: int) -> list[str]:
        return [month_add(self.as_of_month, k) for k in range(horizon)]


def prepare_series(observations: dict[str, float], as_of_month: str, max_history: int = 12,
                   missing_policy: str = MISSING_INTERPOLATE) -> PreparedSeries:
    if missing_policy not in MISSING_POLICIES:
        raise ValueError(f"missing_policy must be one of {', '.join(MISSING_POLICIES)}")
    if not 1 <= max_history <= 12:
        raise ValueError("max_history must be between 1 and 12 months")
    last_complete = month_add(as_of_month, -1)
    ignored = sorted(m for m in observations if m > last_complete)
    usable = {m: float(q) for m, q in observations.items() if m <= last_complete}
    if not usable:
        return PreparedSeries([], np.array([], dtype=float), [], as_of_month, last_complete,
                              partial_or_future_months_ignored=ignored)

    first, last_recorded = min(usable), max(usable)
    if missing_policy in (MISSING_ZERO, MISSING_INTERPOLATE):
        span = month_range(first, last_complete)
        gap_excluded: list[str] = []
    else:
        span = month_range(first, last_recorded)
        # keep only the most recent unbroken run of recorded months
        start = len(span) - 1
        while start > 0 and span[start - 1] in usable:
            start -= 1
        gap_excluded = [m for m in span[:start] if m not in usable]
        span = span[start:]
    older = max(0, len(span) - max_history)
    window = span[older:]
    estimates = {}
    if missing_policy == MISSING_INTERPOLATE:
        # neighbours just outside the window may be used: the whole recorded span is the table
        found = interpolate_gaps([max(0.0, usable[m]) if m in usable else None for m in span])
        estimates = {span[i]: e for i, e in found.items() if span[i] in window}

    values, origins, assumed, clipped, interpolated, working = [], [], [], [], [], []
    for m in window:
        if m in estimates:
            e = estimates[m]
            values.append(e.value); origins.append("INTERPOLATED"); interpolated.append(m)
            working.append({"month": m, "estimate": e.value, "raw_estimate": e.raw_value, "method": e.method,
                            "points": [{"month": span[int(x)], "quantity": y} for x, y in zip(e.x, e.y)],
                            "position": e.month_index, "positions": e.x,
                            "table_columns": e.table_columns, "table": e.table})
        elif m not in usable:
            values.append(0.0); origins.append("ASSUMED_ZERO"); assumed.append(m)
        elif usable[m] < 0:
            values.append(0.0); origins.append("CLIPPED"); clipped.append(m)
        else:
            values.append(usable[m]); origins.append("RECORDED")
    return PreparedSeries(window, np.array(values, dtype=float), origins, as_of_month, last_complete,
                          assumed, clipped, ignored, older, gap_excluded, last_recorded, interpolated, working)


# ================================================================== quality
# Data-quality checks. Flags describe the data; they never change it (outliers are NOT removed).
#
# Severity: INFO (good to know) or WARNING (the forecast may be unreliable for this reason).

INFO, WARNING = "INFO", "WARNING"
OUTLIER_Z = 3.5          # modified z-score threshold (Iglewicz & Hoaglin)
MANY_ZEROS_SHARE = 0.5   # at least half the months with no sales -> intermittent demand
HIGH_CV = 1.0            # standard deviation larger than the mean -> very irregular
STALE_MONTHS = 3         # no sales in the last 3 complete months
MIN_PATTERN_MONTHS = 4   # fewer months cannot show a pattern (zeros share, outliers, spread)


@dataclass(frozen=True)
class Flag:
    code: str
    severity: str
    message: str


def modified_z_scores(values: np.ndarray) -> np.ndarray:
    """0.6745 * (x - median) / MAD. Robust: one huge month does not hide itself by inflating the spread."""
    median = np.median(values)
    mad = np.median(np.abs(values - median))
    if mad == 0:
        return np.zeros_like(values)
    return 0.6745 * (values - median) / mad


def check(series: PreparedSeries, min_tested_months: int) -> list[Flag]:
    flags: list[Flag] = []
    v, n = series.values, series.n
    if n == 0:
        return [Flag("NO_DATA", WARNING, "No complete month of sales is recorded, so no forecast can be made.")]
    if n < min_tested_months:
        flags.append(Flag("INSUFFICIENT_HISTORY", WARNING,
                          f"Only {n} month(s) of history; at least {min_tested_months} are needed to test accuracy "
                          "on past months. The forecast is a simple average and is untested."))
    if series.assumed_zero_months:
        flags.append(Flag("ASSUMED_ZERO_MONTHS", WARNING,
                          f"No sales were recorded for {', '.join(series.assumed_zero_months)}; these months are "
                          "treated as zero sales. If sales were simply not entered, enter them and re-run."))
    if series.interpolated_months:
        est = ", ".join(f"{w['month']} ≈ {w['estimate']:.1f}" for w in series.interpolations)
        flags.append(Flag("INTERPOLATED_MONTHS", WARNING,
                          f"No sales were recorded for {', '.join(series.interpolated_months)}; estimated from the "
                          f"neighbouring months by Newton interpolation ({est}). If the item really sold nothing, "
                          "enter 0 for those months; if sales were not entered, enter them and re-run."))
    if series.excluded_gap_months:
        flags.append(Flag("GAP_EXCLUDED", INFO, f"Months before a gap were left out: missing "
                          f"{', '.join(series.excluded_gap_months)}."))
    if series.clipped_months:
        flags.append(Flag("NEGATIVE_CLIPPED", WARNING,
                          f"Negative quantities in {', '.join(series.clipped_months)} were treated as 0."))
    if series.partial_or_future_months_ignored:
        flags.append(Flag("CURRENT_MONTH_EXCLUDED", INFO,
                          f"{', '.join(series.partial_or_future_months_ignored)} not used: the month is not complete."))
    if series.older_months_ignored:
        flags.append(Flag("OLDER_HISTORY_IGNORED", INFO,
                          f"{series.older_months_ignored} older month(s) ignored; only the latest {n} are used."))
    if np.all(v == 0):
        flags.append(Flag("ALL_ZERO", WARNING, "Every month in the history has zero sales; the forecast is zero "
                          "and no accuracy or range can be stated."))
        return flags
    zero_share = float(np.mean(v == 0))
    if n >= MIN_PATTERN_MONTHS and zero_share >= MANY_ZEROS_SHARE:
        flags.append(Flag("INTERMITTENT", WARNING,
                          f"{zero_share:.0%} of months have no sales (intermittent demand). Averages spread a few "
                          "large sales over many months, so month-by-month forecasts are rough."))
    tail = v[-STALE_MONTHS:]
    if n >= STALE_MONTHS and np.all(tail == 0):
        flags.append(Flag("NO_RECENT_SALES", WARNING,
                          f"No sales in the last {STALE_MONTHS} complete months; demand may have stopped."))
    if n >= MIN_PATTERN_MONTHS:
        z = modified_z_scores(v)
        outliers = [f"{m} ({v[i]:g})" for i, m in enumerate(series.months) if abs(z[i]) > OUTLIER_Z]
        if outliers:
            flags.append(Flag("OUTLIERS", WARNING,
                              f"Unusual month(s): {', '.join(outliers)}. They are kept (not removed) because they "
                              "may be real, e.g. school reopening; check whether they will repeat."))
        mean = float(np.mean(v))
        cv = float(np.std(v, ddof=1)) / mean if mean > 0 else 0.0
        if cv > HIGH_CV:
            flags.append(Flag("HIGH_VARIABILITY", WARNING,
                              f"Sales vary a lot from month to month (std/mean = {cv:.2f}); expect large errors."))
    return flags


# ================================================================== methods
# Candidate forecasting methods, simplest first.
#
# Every method: fit on a training series y (oldest -> newest) and return `horizon` forecasts plus
# details for explanations. Methods see ONLY the data passed in; forecasts are never negative.
#
# | code   | idea                                                    | needs |
# |--------|---------------------------------------------------------|-------|
# | NAIVE  | next months = last month                                | 1     |
# | MEAN   | next months = average of all months                     | 1     |
# | MA3    | next months = average of the last 3 months              | 3     |
# | SES    | weighted average, recent months weigh more (alpha)      | 3     |
# | TREND  | straight line through the months (least squares,        | 4     |
# |        | normal equations solved by Gauss-Seidel)                |       |
#
# Not included on purpose: seasonal models (12 months show each calendar month once), Holt's
# trend smoothing (two tuned parameters on <= 12 points over-fits), and interpolation as a forecaster
# (Newton / divided differences pass exactly through past points and extrapolate badly; they are
# used only to estimate missing months BETWEEN recorded months, see the series section).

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
    """Least squares y = a + b*x with x = 0..n-1; forecast x = n..n+h-1, never below 0.

    a and b solve the normal equations (XᵀX)[a, b]ᵀ = Xᵀy by the Gauss-Seidel method
    (common.scl); XᵀX is symmetric positive-definite, so the iteration always converges."""
    n = len(y)
    a, b, iterations = solve_trend(y)
    raw = a + b * np.arange(n, n + horizon, dtype=float)
    return np.maximum(raw, 0.0), {"intercept_a": a, "slope_b": b, "clipped_at_zero": bool(np.any(raw < 0)),
                                  "solver": "GAUSS_SEIDEL", "solver_iterations": iterations}


METHODS: dict[str, Method] = {m.code: m for m in (
    Method("NAIVE", "Last month repeated", 1, 1, "F = y[n]", naive),
    Method("MEAN", "Average of all months", 2, 1, "F = (y1 + … + yn) / n", mean),
    Method("MA3", "3-month moving average", 3, 3, "F = (y[n-2] + y[n-1] + y[n]) / 3", moving_average_3),
    Method("SES", "Simple exponential smoothing", 4, 3, "L_t = α·y_t + (1−α)·L_(t−1);  F = L_n", ses),
    Method("TREND", "Straight-line trend", 5, 4, "y ≈ a + b·t (least squares, Gauss-Seidel);  F(n+k) = a + b·(n+k−1)", linear_trend),
)}


def run_method(code: str, y: np.ndarray, horizon: int) -> tuple[np.ndarray, dict[str, Any]]:
    method = METHODS[code]
    if len(y) < method.min_history:
        raise ValueError(f"{method.label} needs at least {method.min_history} months; {len(y)} given")
    return method.fit(np.array(y, dtype=float, copy=True), horizon)   # a copy: methods cannot alter input


# ================================================================== evaluation
# Rolling-origin holdout evaluation ("backtesting") and error metrics.
#
# For each origin t = MIN_TRAIN … n-1: fit on months 1..t ONLY, forecast the next 1–3 months,
# compare with what was actually sold. No month used for testing is ever used for fitting at that
# origin, so there is no leakage. All methods are tested on exactly the same origins (fair comparison).
#
# Metrics (error e = forecast − actual):
#   MAE   mean |e|                 average miss in units — the main score (lower is better)
#   RMSE  sqrt(mean e²)            like MAE but large misses count more
#   Bias  mean e                   > 0 tends to over-forecast, < 0 tends to under-forecast
#   WAPE  Σ|e| / Σ actual          miss as a share of units sold; undefined (None) if nothing was sold
#   Skill 1 − MAE / MAE(NAIVE)     > 0 beats "last month repeated"; undefined if NAIVE made no error
# MAPE is not used: it divides by each month's actual sales, which are often 0 in a small shop.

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


# ================================================================== engine
# Forecast one variant: prepare -> check quality -> test methods -> select -> forecast -> range.
#
# Selection rules:
#  1. n == 0                    -> no forecast (status NO_DATA).
#  2. n <  min_tested_months    -> untested rule-based forecast: MA3 if n >= 3, else MEAN (status UNTESTED).
#  3. otherwise                 -> every method is backtested on the same origins (status TESTED);
#                                  lowest MAE wins; methods within `tie_tolerance` (5 %) of the best MAE
#                                  count as equally good and the SIMPLEST of them is chosen — except
#                                  that a method whose errors were almost all in one direction
#                                  (|bias| >= 75 % of MAE: it lags systematically) is not preferred
#                                  on simplicity grounds over the best scorer.
#  4. manual choice             -> used if the method has enough history; its scores are still shown,
#                                  plus a note when the automatic rule would have picked another method.
# Past-error range: only for TESTED forecasts with >= min_errors_for_range backtest errors and
# not all-zero history: forecast + [10th, 90th] percentile of past errors (actual − forecast), never
# below 0, always containing the forecast. It describes past errors; it is not a guarantee.

NO_DATA, UNTESTED, TESTED = "NO_DATA", "UNTESTED", "TESTED"
AUTO, RULE, MANUAL = "AUTO", "RULE", "MANUAL"
ONE_SIDED_BIAS = 0.75


@dataclass(frozen=True)
class Settings:
    horizon: int = 3
    max_history: int = 12
    missing_policy: str = MISSING_INTERPOLATE
    min_tested_months: int = 6            # MIN_TRAIN (4) + at least 2 origins
    tie_tolerance: float = 0.05
    range_lower_pct: float = 10.0
    range_upper_pct: float = 90.0
    min_errors_for_range: int = 8

    def __post_init__(self) -> None:
        if not 1 <= self.horizon <= 3:
            raise ValueError("horizon must be 1–3 months")
        if self.min_tested_months < MIN_TRAIN + 2:
            raise ValueError(f"min_tested_months must be at least {MIN_TRAIN + 2}")
        if not 0 <= self.tie_tolerance < 0.5:
            raise ValueError("tie_tolerance must be between 0 and 0.5")

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "algorithm_version": ALGORITHM_VERSION, "min_train": MIN_TRAIN}


@dataclass(frozen=True)
class MonthForecast:
    month: str
    quantity: float
    range_low: float | None
    range_high: float | None


@dataclass
class VariantForecast:
    status: str
    series: PreparedSeries
    flags: list[Flag]
    method: str | None = None
    selection_mode: str | None = None
    reason: str = ""
    forecasts: list[MonthForecast] = field(default_factory=list)
    evaluations: dict[str, Evaluation] = field(default_factory=dict)
    method_details: dict[str, Any] = field(default_factory=dict)
    range_note: str = ""

    @property
    def explanation(self) -> str:
        if self.status == NO_DATA:
            return "No forecast: no complete month of sales recorded."
        m = METHODS[self.method]
        parts = [f"{m.label} ({m.code}). {self.reason}"]
        chosen = self.evaluations.get(self.method)
        if chosen and chosen.metrics:
            mt = chosen.metrics
            parts.append(f"In {mt.n_errors} past tests it missed by {mt.mae:.1f} units on average (MAE).")
        parts.append(self.range_note)
        warnings = [f.message for f in self.flags if f.severity == WARNING]
        if warnings:
            parts.append("Caution: " + " ".join(warnings))
        return " ".join(p for p in parts if p)


def _select_auto(evals: dict[str, Evaluation], tolerance: float) -> tuple[str, str]:
    scored = {c: e.metrics.mae for c, e in evals.items() if e.metrics}
    best_code = min(scored, key=lambda c: (scored[c], METHODS[c].complexity))
    best = scored[best_code]
    near = [c for c, mae in scored.items() if mae <= best * (1 + tolerance) + 1e-12]
    one_sided = [c for c in near if c != best_code and scored[c] > 0
                 and abs(evals[c].metrics.bias) >= ONE_SIDED_BIAS * scored[c]]
    chosen = min((c for c in near if c not in one_sided), key=lambda c: METHODS[c].complexity)
    ranking = ", ".join(f"{c} {scored[c]:.2f}" for c in sorted(scored, key=lambda c: (scored[c], METHODS[c].complexity)))
    if chosen == best_code:
        reason = f"Lowest average past error (MAE): {ranking}."
    else:
        reason = (f"Chosen because it is the simplest method within {tolerance:.0%} of the lowest MAE "
                  f"({best_code} {best:.2f}); such small differences are within noise. MAE: {ranking}.")
    if one_sided:
        reason += (" Not preferred despite similar MAE because past errors were almost all in one direction "
                   f"(systematic lag): {', '.join(one_sided)}.")
    return chosen, reason


def _past_error_range(ev: Evaluation, point: np.ndarray, s: Settings) -> tuple[list[tuple[float, float]] | None, str]:
    residuals = np.array([f.actual - f.forecast for f in ev.folds])
    if len(residuals) < s.min_errors_for_range:
        return None, (f"No range shown: only {len(residuals)} past errors (need {s.min_errors_for_range}) "
                      "to describe the typical miss.")
    lo, hi = np.percentile(residuals, [s.range_lower_pct, s.range_upper_pct])
    bounds = []
    for f in point:
        low, high = max(0.0, f + lo), max(0.0, f + hi)
        bounds.append((min(low, f), max(high, f)))
    share = s.range_upper_pct - s.range_lower_pct
    return bounds, (f"Range = forecast adjusted by the middle {share:.0f}% of this method's {len(residuals)} past "
                    f"errors ({lo:+.1f} to {hi:+.1f} units). It shows how wrong similar forecasts were before; "
                    "it is not a guarantee or a statistical confidence level.")


def forecast_series(series: PreparedSeries, settings: Settings = Settings(),
                    manual_method: str | None = None, manual_reason: str = "") -> VariantForecast:
    flags = check(series, settings.min_tested_months)
    vf = VariantForecast(NO_DATA, series, flags)
    n = series.n
    if n == 0:
        if manual_method:
            raise ValueError("A method cannot be chosen manually: there is no history to forecast from.")
        return vf
    if manual_method is not None and manual_method not in METHODS:
        raise ValueError(f"Unknown method '{manual_method}'. Choose one of: {', '.join(METHODS)}")
    all_zero = bool(np.all(series.values == 0))

    if n >= settings.min_tested_months:
        vf.status = TESTED
        vf.evaluations = evaluate_all(series.values, settings.horizon)
        auto_code, auto_reason = _select_auto(vf.evaluations, settings.tie_tolerance)
    else:
        vf.status = UNTESTED
        auto_code = "MA3" if n >= 3 else "MEAN"
        auto_reason = (f"Only {n} month(s) of history, too few to test methods on past months; "
                       f"rule: {'3-month moving average' if auto_code == 'MA3' else 'average of the available months'}.")

    if manual_method:
        method = METHODS[manual_method]
        if n < method.min_history:
            raise ValueError(f"{method.label} needs at least {method.min_history} months of history; "
                             f"this item has {n}.")
        vf.method, vf.selection_mode = manual_method, MANUAL
        vf.reason = f"Chosen manually{': ' + manual_reason.strip() if manual_reason.strip() else ''}."
        if manual_method != auto_code:
            ev_m, ev_a = vf.evaluations.get(manual_method), vf.evaluations.get(auto_code)
            if ev_m and ev_a and ev_m.metrics and ev_a.metrics:
                vf.reason += (f" Note: the automatic rule would choose {auto_code} "
                              f"(MAE {ev_a.metrics.mae:.2f} vs {ev_m.metrics.mae:.2f}).")
            else:
                vf.reason += f" Note: the automatic rule would choose {auto_code}."
    else:
        vf.method, vf.selection_mode, vf.reason = auto_code, (AUTO if vf.status == TESTED else RULE), auto_reason

    point, vf.method_details = run_method(vf.method, series.values, settings.horizon)
    if series.interpolations:
        vf.method_details["interpolated_months"] = series.interpolations
    months = series.forecast_months(settings.horizon)
    bounds = None
    if vf.status == TESTED and not all_zero:
        bounds, vf.range_note = _past_error_range(vf.evaluations[vf.method], point, settings)
    elif all_zero:
        vf.range_note = "No range shown: every past month was zero, so past errors say nothing about future risk."
    else:
        vf.range_note = "No range shown: the forecast is untested, so its typical error is unknown."
    vf.forecasts = [MonthForecast(m, round(float(f), 4), *(map(lambda x: round(float(x), 4), bounds[i]) if bounds else (None, None)))
                    for i, (m, f) in enumerate(zip(months, point))]
    return vf


def forecast_from_observations(observations: dict[str, float], as_of_month: str, settings: Settings = Settings(),
                               manual_method: str | None = None, manual_reason: str = "") -> VariantForecast:
    series = prepare_series(observations, as_of_month, settings.max_history, settings.missing_policy)
    return forecast_series(series, settings, manual_method, manual_reason)
