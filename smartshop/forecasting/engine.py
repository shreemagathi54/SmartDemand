"""Forecast one variant: prepare -> check quality -> test methods -> select -> forecast -> range.

Selection rules (DECISION_LOG D-042):
 1. n == 0                    -> no forecast (status NO_DATA).
 2. n <  min_tested_months    -> untested rule-based forecast: MA3 if n >= 3, else MEAN (status UNTESTED).
 3. otherwise                 -> every method is backtested on the same origins (status TESTED);
                                 lowest MAE wins; methods within `tie_tolerance` (5 %) of the best MAE
                                 count as equally good and the SIMPLEST of them is chosen — except
                                 that a method whose errors were almost all in one direction
                                 (|bias| >= 75 % of MAE: it lags systematically) is not preferred
                                 on simplicity grounds over the best scorer.
 4. manual choice             -> used if the method has enough history; its scores are still shown,
                                 plus a note when the automatic rule would have picked another method.
Past-error range (D-043): only for TESTED forecasts with >= min_errors_for_range backtest errors and
not all-zero history: forecast + [10th, 90th] percentile of past errors (actual − forecast), never
below 0, always containing the forecast. It describes past errors; it is not a guarantee.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

from smartshop.forecasting import ALGORITHM_VERSION
from smartshop.forecasting import quality as q
from smartshop.forecasting.evaluation import MIN_TRAIN, Evaluation, evaluate_all
from smartshop.forecasting.methods import METHODS, run_method
from smartshop.forecasting.series import MISSING_ZERO, PreparedSeries, prepare_series

NO_DATA, UNTESTED, TESTED = "NO_DATA", "UNTESTED", "TESTED"
AUTO, RULE, MANUAL = "AUTO", "RULE", "MANUAL"
ONE_SIDED_BIAS = 0.75


@dataclass(frozen=True)
class Settings:
    horizon: int = 3
    max_history: int = 12
    missing_policy: str = MISSING_ZERO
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
    flags: list[q.Flag]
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
        warnings = [f.message for f in self.flags if f.severity == q.WARNING]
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
    flags = q.check(series, settings.min_tested_months)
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
