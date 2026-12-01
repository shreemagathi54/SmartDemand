"""Phase 7 acceptance criteria that span several methods (ACCEPTANCE_CRITERIA.md §P7)."""

import numpy as np
import pytest

from smartshop.numerics import lab
from smartshop.numerics.lab import run

X, Y = [0.5, 1.0, 1.5, 2.0, 2.5], [0.2, -1.3, 4.7, 2.25, 9.0]


@pytest.mark.parametrize("method", ["NEWTON_FORWARD", "NEWTON_BACKWARD", "DIVIDED_DIFFERENCE"])
def test_interpolation_reproduces_the_given_points(method):
    for xi, yi in zip(X, Y):
        r = run(method, {"x": X, "y": Y, "at": xi})
        assert r.status == "COMPUTED" and abs(r.value - yi) < 1e-9


def test_power_method_dominant_eigenvalue_within_1e6_of_numpy():
    a = [[6, 2, 1], [2, 3, 1], [1, 1, 1]]
    r = run("POWER", {"A": a, "x0": [1, 1, 1], "tolerance": 1e-10, "max_iterations": 1000})
    lam = max(np.linalg.eigvalsh(a), key=abs)
    assert r.status == "CONVERGED" and abs(r.value["eigenvalue"] - lam) < 1e-6
    assert not any("try a different x0" in w for w in r.warnings)


@pytest.mark.parametrize("method", list(lab.METHODS))
def test_every_method_gives_formula_substitution_and_stopping_reason(method):
    r = run(method, lab.EXAMPLES[method])
    assert r.steps, method
    assert any(s.formula for s in r.steps) and any(s.substitution for s in r.steps)
    assert r.stopping_criterion and r.stop_reason
