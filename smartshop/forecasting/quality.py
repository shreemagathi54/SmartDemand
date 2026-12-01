"""Data-quality checks. Flags describe the data; they never change it (outliers are NOT removed).

Severity: INFO (good to know) or WARNING (the forecast may be unreliable for this reason).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from smartshop.forecasting.series import PreparedSeries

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
