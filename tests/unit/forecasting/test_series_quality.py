"""Series preparation (window, missing months, partial month) and data-quality flags."""

import numpy as np
import pytest

from smartshop.forecasting import quality as q
from smartshop.forecasting.series import month_add, month_range, prepare_series


def months(start, values):
    return {month_add(start, i): v for i, v in enumerate(values)}


def codes(series, min_tested=6):
    return [f.code for f in q.check(series, min_tested)]


def test_month_helpers():
    assert month_add("2026-11", 3) == "2027-02" and month_add("2026-01", -1) == "2025-12"
    assert month_range("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]


def test_empty_history():
    s = prepare_series({}, "2026-10")
    assert s.n == 0 and codes(s) == ["NO_DATA"]


def test_current_and_future_months_are_not_used():
    s = prepare_series({"2026-09": 5, "2026-10": 99, "2026-11": 1}, "2026-10")
    assert s.months == ["2026-09"] and s.partial_or_future_months_ignored == ["2026-10", "2026-11"]
    assert "CURRENT_MONTH_EXCLUDED" in codes(s)


def test_window_keeps_latest_12_complete_months():
    s = prepare_series(months("2025-01", list(range(1, 21))), "2026-10")   # Jan 2025 .. Aug 2026, as of Oct
    assert s.months[0] == "2025-10" and s.months[-1] == "2026-09" and s.n == 12
    assert s.older_months_ignored == 9 and s.values[-1] == 0                # Sep 2026 missing -> 0
    assert "OLDER_HISTORY_IGNORED" in codes(s)


def test_missing_months_assumed_zero_and_listed():
    s = prepare_series({"2026-05": 10, "2026-07": 12, "2026-08": 9}, "2026-10")
    assert s.months == ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09"]
    assert s.values.tolist() == [10, 0, 12, 9, 0]
    assert s.assumed_zero_months == ["2026-06", "2026-09"]
    assert s.origins == ["RECORDED", "ASSUMED_ZERO", "RECORDED", "RECORDED", "ASSUMED_ZERO"]
    assert "ASSUMED_ZERO_MONTHS" in codes(s)


def test_exclude_policy_uses_latest_unbroken_run():
    s = prepare_series({"2026-03": 4, "2026-05": 10, "2026-06": 11, "2026-07": 12}, "2026-10", missing_policy="EXCLUDE")
    assert s.months == ["2026-05", "2026-06", "2026-07"] and s.excluded_gap_months == ["2026-04"]


def test_negative_values_clipped_and_flagged():
    s = prepare_series({"2026-08": -3, "2026-09": 5}, "2026-10")
    assert s.values.tolist() == [0, 5] and s.clipped_months == ["2026-08"]
    assert "NEGATIVE_CLIPPED" in codes(s)


def test_invalid_settings():
    with pytest.raises(ValueError):
        prepare_series({}, "2026-10", max_history=13)
    with pytest.raises(ValueError):
        prepare_series({}, "2026-10", missing_policy="GUESS")


def test_insufficient_history_flag():
    assert "INSUFFICIENT_HISTORY" in codes(prepare_series(months("2026-05", [3, 4, 5]), "2026-10"))


def test_all_zero_flag_stops_other_checks():
    s = prepare_series(months("2025-10", [0] * 12), "2026-10")
    assert codes(s) == ["ALL_ZERO"]


def test_intermittent_and_no_recent_sales():
    s = prepare_series(months("2025-10", [0, 5, 0, 0, 7, 0, 0, 4, 0, 0, 0, 0]), "2026-10")
    c = codes(s)
    assert "INTERMITTENT" in c and "NO_RECENT_SALES" in c


def test_outlier_flagged_but_kept():
    vals = [50, 52, 48, 51, 49, 200, 50, 53, 47, 52, 50, 51]
    s = prepare_series(months("2025-10", vals), "2026-10")
    [flag] = [f for f in q.check(s, 6) if f.code == "OUTLIERS"]
    assert "2026-03 (200)" in flag.message and "not removed" in flag.message
    assert 200 in s.values.tolist()


def test_modified_z_handles_zero_spread():
    assert q.modified_z_scores(np.array([5, 5, 5, 5.0])).tolist() == [0, 0, 0, 0]


def test_high_variability():
    s = prepare_series(months("2025-10", [1, 30, 0, 2, 40, 1, 0, 35, 2, 1, 50, 0]), "2026-10")
    assert "HIGH_VARIABILITY" in codes(s)


def test_clean_steady_series_has_no_warnings():
    s = prepare_series(months("2025-10", [50, 52, 48, 51, 49, 53, 50, 52, 47, 51, 50, 52]), "2026-10")
    assert [f for f in q.check(s, 6) if f.severity == q.WARNING] == []


def test_no_pattern_flags_on_tiny_histories():
    """Found in the browser check: '50% intermittent' on 2 months (one assumed zero) is meaningless."""
    s = prepare_series({"2026-08": 6}, "2026-10")                 # Aug 6, Sep assumed 0
    assert codes(s) == ["INSUFFICIENT_HISTORY", "ASSUMED_ZERO_MONTHS"]
