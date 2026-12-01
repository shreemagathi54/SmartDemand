"""Jacobi (linear) and Gauss-Seidel: hand-checked first iterations, numpy agreement, failure cases."""

import numpy as np
import pytest

from smartshop.numerics.lab import run
from smartshop.numerics.linear_iterative import iteration_matrix, solve, spectral_radius

A = [[4, 1, 2], [3, 5, 1], [1, 1, 3]]
B = [4, 7, 3]                                    # exact solution x = (0.5, 1, 0.5): 4·0.5+1+1 = 4 ✓ etc.


def go(method, **kw):
    params = {"A": A, "b": B, "x0": [0, 0, 0], "tolerance": 1e-8, "max_iterations": 500, **kw}
    return run(method, params)


def test_jacobi_first_iteration_by_hand():
    r = go("JACOBI_LINEAR")
    # x1 = 4/4 = 1, x2 = 7/5 = 1.4, x3 = 3/3 = 1 (all from x0 = 0)
    assert r.table[0][1:4] == pytest.approx([1.0, 1.4, 1.0])


def test_gauss_seidel_first_iteration_by_hand():
    r = go("GAUSS_SEIDEL")
    # x1 = 4/4 = 1;  x2 = (7 − 3·1)/5 = 0.8;  x3 = (3 − 1 − 0.8)/3 = 0.4  (new values used at once)
    assert r.table[0][1:4] == pytest.approx([1.0, 0.8, 0.4])


@pytest.mark.parametrize("method", ["JACOBI_LINEAR", "GAUSS_SEIDEL"])
def test_converges_to_numpy_solution(method):
    r = go(method)
    assert r.status == "CONVERGED"
    assert r.value == pytest.approx(np.linalg.solve(A, B).tolist(), abs=1e-7)
    assert r.value == pytest.approx([0.5, 1.0, 0.5], abs=1e-7)
    assert r.table[-1][-1] < 1e-8 and "< tolerance" in r.stop_reason


def test_gauss_seidel_needs_fewer_iterations_here():
    assert go("GAUSS_SEIDEL").iterations < go("JACOBI_LINEAR").iterations


def test_spectral_radius_matches_definition():
    a = np.array(A, float)
    t = iteration_matrix(a, "JACOBI_LINEAR")
    assert np.allclose(t, -np.linalg.inv(np.diag(np.diag(a))) @ (a - np.diag(np.diag(a))))
    assert spectral_radius(t) < 1


def test_divergence_detected_and_explained():
    r = run("JACOBI_LINEAR", {"A": [[1, 2], [3, 1]], "b": [3, 4], "max_iterations": 500})
    assert r.status == "DIVERGED" and r.value is None and r.display == ""
    assert any("not strictly diagonally dominant" in w for w in r.warnings)
    assert any("ρ(T) = 2.4495" in w for w in r.warnings)                   # √6 = 2.449…


def test_not_dominant_but_converges_spd_example():
    # [[2,3],[3,5]] is symmetric positive definite but not diagonally dominant: Gauss-Seidel still converges
    r = run("GAUSS_SEIDEL", {"A": [[2, 3], [3, 5]], "b": [5, 8], "tolerance": 1e-8, "max_iterations": 1000})
    assert r.status == "CONVERGED" and r.value == pytest.approx([1, 1], abs=1e-6)
    assert any("not strictly diagonally dominant" in w for w in r.warnings)


def test_iteration_limit_reported_as_not_converged():
    r = go("JACOBI_LINEAR", max_iterations=3)
    assert r.status == "NOT_CONVERGED" and r.iterations == 3 and r.value is None
    assert "maximum of 3 iterations" in r.stop_reason


def test_precision_follows_tolerance():
    r = go("GAUSS_SEIDEL", tolerance=1e-3)
    assert r.decimals == 3 and r.display == "(0.500, 1.000, 0.500)"


@pytest.mark.parametrize("params, msg", [
    ({"A": [[0, 1], [1, 0]], "b": [1, 1]}, "a_ii = 0"),
    ({"A": [[1, 1], [1, 1]], "b": [1, 2]}, "singular"),
    ({"A": [[1, 2, 3], [4, 5, 6]], "b": [1, 2]}, "square"),
    ({"A": [[2, 1], [1, 2]], "b": [1, 2, 3]}, "must have 2 entries"),
    ({"A": "2 1; 1", "b": "1 2"}, "same number of entries"),
    ({"A": "2 x; 1 2", "b": "1 2"}, "not a number"),
    ({"A": [[2, float("nan")], [1, 2]], "b": [1, 2]}, "not a finite number"),
    ({"A": [[2, 1], [1, 2]], "b": [1, 2], "tolerance": 0}, "Tolerance"),
    ({"A": [[2, 1], [1, 2]], "b": [1, 2], "max_iterations": 2.5}, "whole number"),
    ({"A": "", "b": "1"}, "empty"),
])
def test_invalid_input_fails_gracefully(params, msg):
    r = run("GAUSS_SEIDEL", params)
    assert r.status == "FAILED" and msg in r.summary and r.value is None


def test_ill_conditioned_warning():
    r = run("GAUSS_SEIDEL", {"A": [[1, 1], [1, 1 + 1e-10]], "b": [2, 2], "max_iterations": 5})
    assert r.status == "FAILED" or any("ill-conditioned" in w for w in r.warnings)


def test_text_input_accepted():
    r = run("JACOBI_LINEAR", {"A": "4 1 2\n3 5 1\n1 1 3", "b": "4, 7, 3", "tolerance": "1e-6", "max_iterations": "200"})
    assert r.status == "CONVERGED"


def test_guided_steps_present():
    r = go("JACOBI_LINEAR")
    titles = [s.title for s in r.steps]
    assert titles[0] == "Iteration formula" and "Convergence check before iterating" in titles
    assert any(t.startswith("Iteration 1 in full") for t in titles) and "Stopping criterion" in titles
    assert r.table_columns == ["k", "x1", "x2", "x3", "max change"]


def test_error_estimate_warns_when_last_digit_is_doubtful():
    # Example system: Jacobi ρ = 0.7361, last change 8.94e-5 → estimate 0.7361/0.2639 × 8.94e-5 ≈ 2.5e-4 > 0.5e-4
    r = solve("JACOBI_LINEAR", "4 1 2; 3 5 1; 1 1 3", "4 7 3", "0 0 0", 1e-4, 100)
    assert r.status == "CONVERGED"
    assert any("last displayed digit may be off" in w for w in r.warnings)
    # Gauss-Seidel: ρ = 0.2, last change 2.56e-5 → 0.25 × 2.56e-5 = 6.4e-6 < 0.5e-4: no warning
    r = solve("GAUSS_SEIDEL", "4 1 2; 3 5 1; 1 1 3", "4 7 3", "0 0 0", 1e-4, 100)
    assert not any("last displayed digit" in w for w in r.warnings)
    from smartshop.numerics.linear_iterative import error_estimate
    assert error_estimate(0.5, 1e-3) == pytest.approx(1e-3) and error_estimate(1.0, 1e-3) == float("inf")
