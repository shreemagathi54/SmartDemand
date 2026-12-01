"""Lab facade: every method has metadata and an example; unknown methods and bad input never crash."""

import pytest

from smartshop.numerics.lab import EXAMPLES, METHODS, run


def test_every_method_has_example_that_succeeds():
    assert set(EXAMPLES) == set(METHODS)
    for code, params in EXAMPLES.items():
        r = run(code, params)
        assert r.ok, (code, r.summary)
        assert r.summary and r.display and r.steps and r.stopping_criterion


def test_unknown_method():
    assert run("BISECTION", {}).status == "FAILED"


@pytest.mark.parametrize("code", list(METHODS))
def test_missing_inputs_fail_gracefully(code):
    r = run(code, {})
    assert r.status == "FAILED" and r.summary.startswith("Not computed")


@pytest.mark.parametrize("code", list(METHODS))
def test_garbage_inputs_fail_gracefully(code):
    r = run(code, {"A": object(), "b": object(), "x": None, "y": 5, "at": [1], "x0": {}, "shift": "σ",
                   "tolerance": "tiny", "max_iterations": -1})
    assert r.status == "FAILED"


def test_metadata_mentions_convergence_and_limitations():
    for m in METHODS.values():
        assert m.converges_when and m.limitations and m.purpose


def test_numpy_array_and_list_inputs_accepted():
    import numpy as np
    r = run("JACOBI_LINEAR", {"A": np.array([[4.0, 1], [1, 3]]), "b": np.array([1.0, 2]),
                              "x0": np.zeros(2), "tolerance": 1e-8, "max_iterations": 100})
    assert r.status == "CONVERGED"
    r = run("POWER", {"A": [[2, 1], [1, 2]], "x0": [1, 0], "tolerance": 1e-6, "max_iterations": 100})
    assert r.status == "CONVERGED" and abs(r.value["eigenvalue"] - 3) < 1e-5


def test_text_rows_inside_list_rejected():
    r = run("JACOBI_EIGEN", {"A": ["1 2", "2 1"]})
    assert r.status == "FAILED" and "row" in r.summary.lower()
