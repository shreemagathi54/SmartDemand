"""Known-answer tests for methods and metrics; leakage test for the backtest."""

import math

import numpy as np
import pytest

from smartshop.forecasting import evaluation as ev
from smartshop.forecasting import methods as m


def run(code, y, h=3):
    return m.run_method(code, np.array(y, dtype=float), h)[0].tolist()


# ---------------------------------------------------------------- methods (hand-checkable)
def test_naive_mean_ma3_known_values():
    assert run("NAIVE", [3, 6, 9]) == [9, 9, 9]
    assert run("MEAN", [3, 6, 9]) == [6, 6, 6]                  # (3+6+9)/3
    assert run("MA3", [1, 2, 3, 4, 5, 6]) == [5, 5, 5]          # (4+5+6)/3
    assert run("MA3", [3, 6, 9]) == [6, 6, 6]                   # ACCEPTANCE P5 known answer


def test_trend_reproduces_a_perfect_line():
    y = [2 * t + 1 for t in range(8)]                           # 1,3,...,15
    f, d = m.run_method("TREND", np.array(y, float), 3)
    assert np.allclose(f, [17, 19, 21]) and math.isclose(d["slope_b"], 2) and math.isclose(d["intercept_a"], 1)
    assert np.max(np.abs(f - np.array([17, 19, 21]))) < 1e-9, "ACCEPTANCE P5: perfect line error < 1e-9"


def test_trend_never_negative():
    f, d = m.run_method("TREND", np.array([10, 8, 6, 4, 2], float), 3)    # line goes 0, -2, -4
    assert f.tolist() == [0, 0, 0] and d["clipped_at_zero"]


def test_ses_levels_by_hand():
    # alpha 0.5: L0=10, L1=0.5*20+0.5*10=15, L2=0.5*10+0.5*15=12.5
    assert m.ses_levels(np.array([10, 20, 10.0]), 0.5).tolist() == [10, 15, 12.5]


def test_ses_alpha_chosen_on_training_data_and_deterministic():
    y = np.array([10, 12, 11, 13, 12, 14, 13, 15], float)
    f1, d1 = m.run_method("SES", y, 3)
    f2, d2 = m.run_method("SES", y, 3)
    assert d1 == d2 and f1.tolist() == f2.tolist()
    assert d1["alpha"] in m.SES_ALPHAS
    best_sse = min(float(np.sum((y[1:] - m.ses_levels(y, a)[:-1]) ** 2)) for a in m.SES_ALPHAS)
    assert math.isclose(d1["one_step_sse"], best_sse)


@pytest.mark.parametrize("code", list(m.METHODS))
def test_constant_series_forecasts_the_constant(code):
    assert run(code, [7] * 8) == pytest.approx([7, 7, 7])


@pytest.mark.parametrize("code", list(m.METHODS))
def test_zero_series_forecasts_zero(code):
    assert run(code, [0] * 6) == [0, 0, 0]


def test_minimum_history_enforced():
    with pytest.raises(ValueError, match="at least 4"):
        m.run_method("TREND", np.array([1, 2, 3.0]), 3)


def test_methods_cannot_modify_caller_data():
    y = np.array([5, 6, 7, 8.0])
    for code in m.METHODS:
        m.run_method(code, y, 3)
    assert y.tolist() == [5, 6, 7, 8]


def test_no_interpolation_methods_in_forecasting():
    names = " ".join(f"{c} {x.label}".lower() for c, x in m.METHODS.items())
    for word in ("newton", "divided", "interpol", "lagrange", "spline"):
        assert word not in names


# ---------------------------------------------------------------- metrics (hand example)
def test_metrics_hand_computed():
    folds = [ev.FoldError(4, 1, 10, 11), ev.FoldError(4, 2, 12, 10), ev.FoldError(5, 1, 14, 14)]
    mt = ev.metrics(folds)                       # errors: -1, +2, 0
    assert mt.mae == pytest.approx(1.0)          # (1+2+0)/3
    assert mt.rmse == pytest.approx(math.sqrt(5 / 3))
    assert mt.bias == pytest.approx(1 / 3)
    assert mt.wape == pytest.approx(3 / 35)      # 3 / (11+10+14)
    assert (mt.n_errors, mt.n_origins) == (3, 2)


def test_wape_undefined_when_nothing_sold():
    mt = ev.metrics([ev.FoldError(4, 1, 2, 0), ev.FoldError(4, 2, 1, 0)])
    assert mt.wape is None and mt.mae == 1.5


def test_backtest_origins_and_horizons():
    e = ev.backtest(np.arange(1, 9, dtype=float), "NAIVE", 3)          # n = 8, origins 4..7
    assert [(f.origin, f.horizon) for f in e.folds] == [
        (4, 1), (4, 2), (4, 3), (5, 1), (5, 2), (5, 3), (6, 1), (6, 2), (7, 1)]
    assert e.folds[0].forecast == 4 and e.folds[0].actual == 5          # fitted on 1..4, actual month 5


def test_no_leakage_methods_never_see_test_months(monkeypatch):
    """Each origin's training data must equal exactly the months before it — never later months."""
    seen = []
    real = m.METHODS["NAIVE"]

    def spy(y, h):
        seen.append(y.tolist())
        return real.fit(y, h)
    monkeypatch.setitem(m.METHODS, "NAIVE", m.Method("NAIVE", real.label, 1, 1, real.formula, spy))
    values = np.array([1, 2, 3, 4, 1000, 2000, 3000], float)           # sentinels after month 4
    ev.backtest(values, "NAIVE", 3)
    assert seen == [values[:t].tolist() for t in range(4, 7)]
    assert seen[0] == [1, 2, 3, 4]                                      # first origin saw no sentinel


def test_skill_vs_naive():
    res = ev.evaluate_all(np.array([10, 12, 11, 13, 12, 14, 13, 15], float), 3)
    naive = res["NAIVE"].metrics.mae
    assert res["NAIVE"].skill_vs_naive == pytest.approx(0)
    assert res["MEAN"].skill_vs_naive == pytest.approx(1 - res["MEAN"].metrics.mae / naive)


def test_skill_undefined_when_naive_perfect():
    res = ev.evaluate_all(np.array([5] * 8, float), 3)
    assert all(e.skill_vs_naive is None for e in res.values())
