"""Method selection, short histories, manual override, past-error ranges, reproducibility."""

import numpy as np
import pytest

from smartshop.forecasting import engine as eng
from smartshop.forecasting.series import month_add

AS_OF = "2026-10"


def obs(values, last="2026-09"):
    start = month_add(last, -(len(values) - 1))
    return {month_add(start, i): v for i, v in enumerate(values)}


def fc(values, **kw):
    return eng.forecast_from_observations(obs(values), AS_OF, **kw)


# ---------------------------------------------------------------- empty / short histories
def test_no_data():
    vf = eng.forecast_from_observations({}, AS_OF)
    assert vf.status == eng.NO_DATA and vf.forecasts == [] and vf.method is None
    assert "no complete month" in vf.explanation


@pytest.mark.parametrize("values, method", [([4], "MEAN"), ([4, 6], "MEAN"), ([3, 6, 9], "MA3"),
                                            ([3, 6, 9, 12, 15], "MA3")])
def test_short_history_uses_documented_rule_untested(values, method):
    vf = fc(values)
    assert (vf.status, vf.method, vf.selection_mode) == (eng.UNTESTED, method, eng.RULE)
    assert vf.evaluations == {} and all(f.range_low is None for f in vf.forecasts)
    assert "untested" in vf.range_note and "too few to test" in vf.reason


def test_six_months_is_enough_to_test():
    vf = fc([10, 11, 12, 11, 10, 12])
    assert vf.status == eng.TESTED and set(vf.evaluations) == {"NAIVE", "MEAN", "MA3", "SES", "TREND"}
    assert all(e.metrics.n_errors == 3 for e in vf.evaluations.values())     # origins 4,5 -> 2+1 errors


def test_forecast_months_are_current_plus_next_two():
    assert [f.month for f in fc([5] * 8).forecasts] == ["2026-10", "2026-11", "2026-12"]


# ---------------------------------------------------------------- selection
def test_constant_series_ties_resolve_to_simplest():
    vf = fc([20] * 12)
    assert vf.method == "NAIVE" and all(e.metrics.mae == 0 for e in vf.evaluations.values())
    assert [f.quantity for f in vf.forecasts] == [20, 20, 20]


def test_perfect_trend_selects_trend():
    vf = fc([10 + 3 * t for t in range(12)])
    assert vf.method == "TREND" and vf.evaluations["TREND"].metrics.mae == pytest.approx(0, abs=1e-9)
    assert [f.quantity for f in vf.forecasts] == pytest.approx([46, 49, 52])


def test_lowest_mae_wins_when_clearly_better():
    vf = fc([30, 10, 30, 10, 30, 10, 30, 10, 30, 10, 30, 10])     # alternating: averaging beats "last month"
    assert vf.method in ("MEAN", "MA3", "SES") and vf.method != "NAIVE"
    best = min(e.metrics.mae for e in vf.evaluations.values())
    assert vf.evaluations[vf.method].metrics.mae <= best * 1.05 + 1e-9


def test_near_tie_prefers_simpler_method(monkeypatch):
    evals = {
        "NAIVE": _ev("NAIVE", 10.4, bias=1.0), "MEAN": _ev("MEAN", 12.0, bias=0.5),
        "MA3": _ev("MA3", 10.0, bias=0.3), "SES": _ev("SES", 10.1, bias=0.2), "TREND": _ev("TREND", 11, bias=0.1)}
    code, reason = eng._select_auto(evals, 0.05)
    assert code == "NAIVE" and "simplest method within 5%" in reason      # 10.4 <= 10.0 * 1.05


def test_one_sided_near_tie_is_not_preferred():
    evals = {"NAIVE": _ev("NAIVE", 10.4, bias=-10.0), "MEAN": _ev("MEAN", 12.0, bias=0),
             "MA3": _ev("MA3", 10.0, bias=-2.0), "SES": _ev("SES", 11, bias=0), "TREND": _ev("TREND", 11, bias=0)}
    code, reason = eng._select_auto(evals, 0.05)
    assert code == "MA3" and "systematic lag" in reason and "NAIVE" in reason


def _ev(code, mae, bias):
    from smartshop.forecasting.evaluation import Evaluation, Metrics
    return Evaluation(code, Metrics(mae, mae, bias, None, 20, 8))


# ---------------------------------------------------------------- manual choice
def test_manual_method_used_and_compared_with_automatic():
    vf = fc([10 + 3 * t for t in range(12)], manual_method="MEAN", manual_reason="owner prefers averages")
    assert vf.method == "MEAN" and vf.selection_mode == eng.MANUAL
    assert "owner prefers averages" in vf.reason and "automatic rule would choose TREND" in vf.reason
    assert vf.evaluations["MEAN"].metrics is not None          # scores still reported


def test_manual_method_needs_enough_history():
    with pytest.raises(ValueError, match="needs at least 4"):
        fc([5, 6, 7], manual_method="TREND")


def test_unknown_manual_method():
    with pytest.raises(ValueError, match="Unknown method"):
        fc([5] * 8, manual_method="NEWTON")


def test_manual_method_with_no_data_rejected():
    with pytest.raises(ValueError, match="no history"):
        eng.forecast_from_observations({}, AS_OF, manual_method="NAIVE")


# ---------------------------------------------------------------- ranges
def test_range_only_with_enough_past_errors_and_contains_forecast():
    vf = fc([50, 52, 48, 55, 51, 49, 53, 50, 54, 52, 48, 51])
    assert vf.evaluations[vf.method].metrics.n_errors >= 8
    for f in vf.forecasts:
        assert f.range_low is not None and 0 <= f.range_low <= f.quantity <= f.range_high
    assert "not a guarantee" in vf.range_note and "middle 80%" in vf.range_note


def test_range_matches_percentiles_of_past_errors():
    vf = fc([50, 52, 48, 55, 51, 49, 53, 50, 54, 52, 48, 51])
    res = np.array([f.actual - f.forecast for f in vf.evaluations[vf.method].folds])
    lo, hi = np.percentile(res, [10, 90])
    f0 = vf.forecasts[0]
    # stored values are rounded to 4 decimals, so compare to the nearest 0.001
    assert f0.range_low == pytest.approx(min(max(0, f0.quantity + lo), f0.quantity), abs=1e-3)
    assert f0.range_high == pytest.approx(max(f0.quantity + hi, f0.quantity), abs=1e-3)


def test_no_range_with_few_errors():
    vf = fc([10, 11, 12, 11, 10, 12])                       # tested, but only 3 past errors
    assert all(f.range_low is None for f in vf.forecasts) and "only 3 past errors" in vf.range_note


def test_all_zero_history_gives_zero_and_no_range():
    vf = fc([0] * 12)
    assert [f.quantity for f in vf.forecasts] == [0, 0, 0]
    assert all(f.range_low is None for f in vf.forecasts) and "every past month was zero" in vf.range_note


def test_range_never_negative():
    vf = fc([0, 9, 0, 0, 8, 0, 0, 10, 0, 0, 9, 0])
    assert all(f.range_low is None or f.range_low >= 0 for f in vf.forecasts)


# ---------------------------------------------------------------- reproducibility and explanations
def test_same_input_same_output():
    values = [52, 48, 55, 60, 58, 63, 61, 95, 70, 66, 64, 69]
    a, b = fc(values), fc(values)
    assert a.forecasts == b.forecasts and a.method == b.method and a.reason == b.reason
    assert {c: e.metrics for c, e in a.evaluations.items()} == {c: e.metrics for c, e in b.evaluations.items()}


def test_explanation_mentions_method_error_and_warnings():
    vf = fc([52, 48, 55, 60, 58, 63, 61, 95, 70, 66, 64, 69])
    text = vf.explanation
    assert vf.method in text and "MAE" in text and "Caution" in text and "2026-05 (95)" in text


def test_settings_validation():
    with pytest.raises(ValueError):
        eng.Settings(horizon=4)
    with pytest.raises(ValueError):
        eng.Settings(min_tested_months=5)
    assert eng.Settings().to_dict()["algorithm_version"]
