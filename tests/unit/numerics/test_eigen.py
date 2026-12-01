"""Jacobi rotation, Power and Inverse Power methods."""

import math

import numpy as np
import pytest

from smartshop.numerics.lab import run


# ---------------------------------------------------------------- Jacobi rotation (eigen)
def test_jacobi_eigen_2x2_one_rotation_by_hand():
    # [[2,1],[1,2]]: a_pp = a_qq ⇒ θ = π/4; one rotation diagonalises it: eigenvalues 3 and 1
    r = run("JACOBI_EIGEN", {"A": [[2, 1], [1, 2]], "tolerance": 1e-10})
    assert r.status == "CONVERGED" and r.iterations == 1
    assert r.table[0][3] == pytest.approx(math.pi / 4)
    assert r.value["eigenvalues"] == pytest.approx([3, 1])
    s = 1 / math.sqrt(2)
    assert r.value["eigenvectors"][0] == pytest.approx([s, s])


def test_jacobi_eigen_matches_numpy_on_3x3():
    a = [[4, 1, 0], [1, 3, 1], [0, 1, 2]]                 # eigenvalues 3 + √3, 3, 3 − √3
    r = run("JACOBI_EIGEN", {"A": a, "tolerance": 1e-10, "max_iterations": 100})
    assert r.value["eigenvalues"] == pytest.approx(sorted(np.linalg.eigvalsh(a), reverse=True), abs=1e-9)
    assert r.value["eigenvalues"] == pytest.approx([3 + math.sqrt(3), 3, 3 - math.sqrt(3)], abs=1e-9)
    for lam, v in zip(r.value["eigenvalues"], r.value["eigenvectors"]):
        assert np.allclose(np.array(a) @ v, lam * np.array(v), atol=1e-8)


def test_jacobi_eigen_diagonal_matrix_needs_no_rotation():
    r = run("JACOBI_EIGEN", {"A": [[5, 0], [0, 2]]})
    assert r.status == "CONVERGED" and r.iterations == 0 and r.value["eigenvalues"] == [5, 2]


def test_jacobi_eigen_rejects_non_symmetric():
    r = run("JACOBI_EIGEN", {"A": [[1, 2], [3, 4]]})
    assert r.status == "FAILED" and "not symmetric" in r.summary


def test_jacobi_eigen_rotation_limit():
    r = run("JACOBI_EIGEN", {"A": [[4, 1, 2], [1, 3, 1], [2, 1, 5]], "tolerance": 1e-12, "max_iterations": 1})
    assert r.status == "NOT_CONVERGED" and r.value is None


def test_jacobi_eigen_labelled_differently_from_linear_jacobi():
    from smartshop.numerics.lab import METHODS
    assert "rotation" in METHODS["JACOBI_EIGEN"].label and "eigen" in METHODS["JACOBI_EIGEN"].label
    assert "Ax = b" in METHODS["JACOBI_LINEAR"].label


# ---------------------------------------------------------------- Power method
def test_power_first_iterations_by_hand():
    # A=[[2,1],[1,2]], x0=(1,0): y1=(2,1), m1=2, x1=(1,0.5); y2=(2.5,2), m2=2.5, x2=(1,0.8)
    r = run("POWER", {"A": [[2, 1], [1, 2]], "x0": [1, 0], "tolerance": 1e-10, "max_iterations": 200})
    assert r.table[0][1:4] == pytest.approx([1, 0.5, 2])
    assert r.table[1][1:4] == pytest.approx([1, 0.8, 2.5])
    assert r.status == "CONVERGED" and r.value["eigenvalue"] == pytest.approx(3)
    assert r.value["eigenvector"] == pytest.approx([1, 1])


def test_power_negative_dominant_eigenvalue():
    r = run("POWER", {"A": [[-5, 0], [0, 2]], "x0": [1, 1], "tolerance": 1e-8, "max_iterations": 500})
    assert r.status == "CONVERGED" and r.value["eigenvalue"] == pytest.approx(-5, abs=1e-6)


def test_power_equal_magnitude_does_not_converge():
    r = run("POWER", {"A": [[1, 0], [0, -1]], "x0": [1, 1], "max_iterations": 50})
    assert r.status == "NOT_CONVERGED" and "equal magnitude" in r.stop_reason and r.value is None


def test_power_complex_pair_does_not_converge():
    r = run("POWER", {"A": [[0, -1], [1, 0]], "max_iterations": 50})        # eigenvalues ±i
    assert r.status == "NOT_CONVERGED"


def test_power_start_vector_without_dominant_component_is_flagged():
    r = run("POWER", {"A": [[2, 1], [1, 2]], "x0": [1, -1]})
    assert r.status == "CONVERGED" and r.value["eigenvalue"] == pytest.approx(1, abs=1e-6)
    assert any("dominant eigenvalue is ≈ 3" in w for w in r.warnings)


@pytest.mark.parametrize("params, msg", [
    ({"A": [[2, 1], [1, 2]], "x0": [0, 0]}, "all zeros"),
    ({"A": [[0, 1], [0, 0]], "x0": [1, 0]}, "zero vector"),
    ({"A": [[2, 1], [1, 2]], "x0": [1, 0, 0]}, "must have 2 entries"),
])
def test_power_invalid(params, msg):
    r = run("POWER", params)
    assert r.status == "FAILED" and msg in r.summary


# ---------------------------------------------------------------- Inverse power
def test_inverse_power_smallest_eigenvalue():
    r = run("INVERSE_POWER", {"A": [[2, 1], [1, 2]], "x0": [1, 0], "shift": 0, "tolerance": 1e-10, "max_iterations": 200})
    assert r.status == "CONVERGED" and r.value["eigenvalue"] == pytest.approx(1, abs=1e-6)
    assert r.value["eigenvector"] == pytest.approx([1, -1])
    # first step: solve A y = (1,0) → y = (2/3, −1/3); m = 2/3; λ ≈ 0 + 1/(2/3) = 1.5
    assert r.table[0][3] == pytest.approx(2 / 3) and r.table[0][4] == pytest.approx(1.5)


def test_inverse_power_shift_targets_nearest_eigenvalue():
    a = [[4, 1, 0], [1, 3, 1], [0, 1, 2]]
    r = run("INVERSE_POWER", {"A": a, "x0": [1, 1, 1], "shift": 3.2, "tolerance": 1e-10, "max_iterations": 500})
    assert r.status == "CONVERGED" and r.value["eigenvalue"] == pytest.approx(3, abs=1e-8)


def test_inverse_power_shift_equal_to_eigenvalue_is_singular():
    r = run("INVERSE_POWER", {"A": [[2, 1], [1, 2]], "shift": 1})
    assert r.status == "FAILED" and "singular" in r.summary and "Move σ slightly" in r.summary


def test_inverse_power_midway_shift_does_not_converge():
    r = run("INVERSE_POWER", {"A": [[2, 1], [1, 2]], "x0": [1, 0], "shift": 2, "max_iterations": 60})
    assert r.status == "NOT_CONVERGED" and "midway" in r.stop_reason
