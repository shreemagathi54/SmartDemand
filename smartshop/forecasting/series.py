"""Turn recorded monthly sales into the series a forecast uses.

Rules (DECISION_LOG D-041):
* The current month (as_of_month) is incomplete and never used; neither is anything later.
* The series runs over complete months only and is limited to the latest `max_history` (12).
* Missing months (no record at all) between the first record and the last complete month:
    policy "ZERO"    -> treated as zero sales and listed (default: the shop records every sale);
    policy "EXCLUDE" -> only the latest unbroken run of recorded months is used.
* Negative values (should be impossible in this database) are clipped to 0 and listed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

MISSING_ZERO, MISSING_EXCLUDE = "ZERO", "EXCLUDE"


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
    origins: list[str]                         # RECORDED / ASSUMED_ZERO / CLIPPED per month
    as_of_month: str
    last_complete_month: str
    assumed_zero_months: list[str] = field(default_factory=list)
    clipped_months: list[str] = field(default_factory=list)
    partial_or_future_months_ignored: list[str] = field(default_factory=list)
    older_months_ignored: int = 0
    excluded_gap_months: list[str] = field(default_factory=list)
    last_recorded_month: str | None = None

    @property
    def n(self) -> int:
        return len(self.months)

    def forecast_months(self, horizon: int) -> list[str]:
        return [month_add(self.as_of_month, k) for k in range(horizon)]


def prepare_series(observations: dict[str, float], as_of_month: str, max_history: int = 12,
                   missing_policy: str = MISSING_ZERO) -> PreparedSeries:
    if missing_policy not in (MISSING_ZERO, MISSING_EXCLUDE):
        raise ValueError(f"missing_policy must be {MISSING_ZERO} or {MISSING_EXCLUDE}")
    if not 1 <= max_history <= 12:
        raise ValueError("max_history must be between 1 and 12 months")
    last_complete = month_add(as_of_month, -1)
    ignored = sorted(m for m in observations if m > last_complete)
    usable = {m: float(q) for m, q in observations.items() if m <= last_complete}
    if not usable:
        return PreparedSeries([], np.array([], dtype=float), [], as_of_month, last_complete,
                              partial_or_future_months_ignored=ignored)

    first, last_recorded = min(usable), max(usable)
    if missing_policy == MISSING_ZERO:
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

    values, origins, assumed, clipped = [], [], [], []
    for m in window:
        if m not in usable:
            values.append(0.0); origins.append("ASSUMED_ZERO"); assumed.append(m)
        elif usable[m] < 0:
            values.append(0.0); origins.append("CLIPPED"); clipped.append(m)
        else:
            values.append(usable[m]); origins.append("RECORDED")
    return PreparedSeries(window, np.array(values, dtype=float), origins, as_of_month, last_complete,
                          assumed, clipped, ignored, older, gap_excluded, last_recorded)
