"""The numerical methods applied to shop data (smartshop.numerics.applied)."""

import math

import numpy as np
import pytest

from common.scl import applied as ap
from common.scl import linear_iterative as li


# ---------------------------------------------------------------- gap interpolation
def test_single_gap_with_equal_stencil_uses_newton_forward_near_the_start():
    est = ap.interpolate_gaps([10, 12, 14, 16, None, 20, 22, 24, 26, 28, 30, 32])
    e = est[4]
    assert e.method == "NEWTON_FORWARD" and e.x == [1, 3, 5, 7] and e.value == pytest.approx(18)


def test_single_gap_near_the_end_uses_newton_backward():
    e = ap.interpolate_gaps([5, 5, 5, 5, 5, 5, 5, 30, None, 34, 40, 41])[8]
    assert e.method == "NEWTON_BACKWARD" and e.x == [5, 7, 9, 11]


def test_short_stencil_falls_back_to_the_two_neighbours():
    e = ap.interpolate_gaps([10, None, 14, 9])[1]
    assert e.method == "NEWTON_FORWARD" and e.x == [0, 2] and e.value == pytest.approx(12)


def test_uneven_spacing_uses_divided_differences_and_a_cubic_is_exact():
    cube = [float(t ** 3) for t in range(8)]
    values = cube[:3] + [None, None] + cube[5:]
    est = ap.interpolate_gaps(values)
    assert {e.method for e in est.values()} == {"DIVIDED_DIFFERENCE"}
    assert est[3].x == [1, 2, 5, 6] and est[3].value == pytest.approx(27) and est[4].value == pytest.approx(64)


def test_only_gaps_between_recorded_months_and_at_most_three_long():
    est = ap.interpolate_gaps([None, 4, None, 6, None, None, None, None, 9, None])
    assert set(est) == {2}                              # ends are extrapolation; a 4-month gap is too long


def test_estimates_are_never_negative():
    e = ap.interpolate_gaps([0, 100, 0, 0, None, 0, 0, 100])[4]      # (−100 + 0 + 0 − 100) / 16
    assert e.raw_value == pytest.approx(-12.5) and e.value == 0


# ---------------------------------------------------------------- trend by Gauss-Seidel
@pytest.mark.parametrize("n", range(2, 13))
def test_gauss_seidel_trend_matches_the_closed_form(n):
    y = np.random.default_rng(n).uniform(0, 100, n)
    a, b, k = ap.solve_trend(y)
    slope, intercept = np.polyfit(np.arange(n), y, 1)
    assert a == pytest.approx(intercept, abs=1e-8) and b == pytest.approx(slope, abs=1e-8) and k > 1


def test_trend_equations_always_converge():
    """XᵀX is symmetric positive-definite: ρ(T) < 1 for both iterations, and ρ_GS = ρ_J² (2 × 2)."""
    for n in range(2, 13):
        a, _ = ap.trend_normal_equations(np.zeros(n))
        rho_gs = li.spectral_radius(li.iteration_matrix(a, "GAUSS_SEIDEL"))
        rho_j = li.spectral_radius(li.iteration_matrix(a, "JACOBI_LINEAR"))
        assert rho_gs < 0.75 and rho_gs == pytest.approx(rho_j ** 2)


def test_lean_iteration_is_identical_to_the_step_by_step_solver():
    a, b = ap.trend_normal_equations(np.array([5, 7, 9, 8, 12, 14, 13, 17, 19, 18, 22, 24.0]))
    for method in ("GAUSS_SEIDEL", "JACOBI_LINEAR"):
        x, k, status = li.iterate(method, a, b, 1e-12, 2000)
        r = li.solve(method, a.tolist(), b.tolist(), None, 1e-12, 2000)
        assert (x.tolist(), k, status) == (r.value, r.iterations, r.status)


def test_trend_working_cross_checks_and_condition_number():
    w = ap.trend_working(np.array([5, 7, 9, 8, 12, 14, 13, 17, 19, 18, 22, 24.0]))
    assert w.gauss_seidel.ok and w.jacobi.ok
    assert w.gauss_seidel.iterations < w.jacobi.iterations                       # GS about twice as fast
    assert np.allclose(w.gauss_seidel.value, w.jacobi.value, atol=1e-9)
    eig = np.linalg.eigvalsh(np.array(w.matrix))
    assert w.largest.value["eigenvalue"] == pytest.approx(eig[-1], rel=1e-6)    # power method
    assert w.smallest.value["eigenvalue"] == pytest.approx(eig[0], rel=1e-6)    # inverse power, σ = 0
    assert w.condition == pytest.approx(np.linalg.cond(np.array(w.matrix)), rel=1e-5)


# ---------------------------------------------------------------- items that sell together
def test_co_movement_finds_the_shared_pattern_and_the_opposite_item():
    rng = np.random.default_rng(1)
    season = rng.normal(50, 10, 12)
    series = {f"I{k}": (season * (k + 1) + rng.normal(0, 3, 12)).tolist() for k in range(4)}
    series["ODD"] = (200 - season + rng.normal(0, 3, 12)).tolist()
    series["FLAT"] = [7.0] * 12                                                   # no variation: left out
    cm = ap.co_movement(series, [str(m) for m in range(12)])
    assert "FLAT" not in cm.labels and len(cm.labels) == 5
    assert sum(cm.eigenvalues) == pytest.approx(5) and cm.shared_share > 0.8
    assert cm.eigenvalues == sorted(cm.eigenvalues, reverse=True)
    v1 = dict(zip(cm.labels, cm.eigenvectors[0]))
    assert all(math.copysign(1, v1["ODD"]) != math.copysign(1, v1[f"I{k}"]) for k in range(4))
    assert cm.power.ok and cm.power.value["eigenvalue"] == pytest.approx(cm.eigenvalues[0], abs=1e-4)
    assert np.allclose(sorted(cm.eigenvalues), np.linalg.eigvalsh(np.array(cm.correlation)), atol=1e-6)


def test_co_movement_needs_enough_data():
    assert ap.co_movement({"A": [1, 2, 3, 4, 5], "B": [2, 1, 2, 1, 2]}, list("abcde")) is None   # < 6 months
    assert ap.co_movement({"A": [1, 2, 3, 4, 5, 6]}, list("abcdef")) is None                     # one item
