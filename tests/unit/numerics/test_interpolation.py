"""Newton forward/backward (equal spacing) and divided differences (any spacing)."""

import pytest

from smartshop.numerics.lab import run

X, Y = [1, 2, 3, 4], [1, 8, 27, 64]                    # y = x³: a cubic is reproduced exactly by 4 points


def test_forward_difference_table_and_value_by_hand():
    r = run("NEWTON_FORWARD", {"x": X, "y": Y, "at": 2.5})
    # Δy: 7, 19, 37;  Δ²y: 12, 18;  Δ³y: 6.  p = 1.5:
    # 1 + 1.5·7 + (1.5·0.5/2)·12 + (1.5·0.5·(−0.5)/6)·6 = 1 + 10.5 + 4.5 − 0.375 = 15.625 = 2.5³
    assert r.table[0] == [1, 1, 7, 12, 6]
    assert r.value == pytest.approx(15.625) and r.display == "15.625"
    assert "p = 1.5" in [s.result for s in r.steps if s.title == "Parameter p"][0]


def test_backward_by_hand():
    r = run("NEWTON_BACKWARD", {"x": X, "y": Y, "at": 3.5})
    # p = (3.5 − 4)/1 = −0.5;  64 + (−0.5)·37 + (−0.5·0.5/2)·18 + (−0.5·0.5·1.5/6)·6 = 42.875 = 3.5³
    assert r.value == pytest.approx(42.875)


@pytest.mark.parametrize("at", [1, 1.3, 2.75, 4])
def test_forward_backward_divided_agree(at):
    vals = [run(m, {"x": X, "y": Y, "at": at}).value for m in ("NEWTON_FORWARD", "NEWTON_BACKWARD", "DIVIDED_DIFFERENCE")]
    assert vals == pytest.approx([at ** 3] * 3)


def test_divided_differences_uneven_by_hand():
    # x = 0,1,3; y = 1,3,2: f[0,1] = 2; f[1,3] = −0.5; f[0,1,3] = (−0.5 − 2)/3 = −5/6
    # P(2) = 1 + 2·2 + (2)(1)(−5/6) = 5 − 5/3 = 10/3
    r = run("DIVIDED_DIFFERENCE", {"x": [0, 1, 3], "y": [1, 3, 2], "at": 2})
    assert r.table[0][1:] == pytest.approx([1, 2, -5 / 6])
    assert r.value == pytest.approx(10 / 3) and r.display == "3.33333"


def test_divided_differences_accept_unsorted_x():
    a = run("DIVIDED_DIFFERENCE", {"x": [3, 0, 1], "y": [2, 1, 3], "at": 2}).value
    assert a == pytest.approx(10 / 3)


def test_newton_rejects_uneven_spacing_and_points_to_divided():
    r = run("NEWTON_FORWARD", {"x": [0, 1, 3], "y": [1, 3, 2], "at": 2})
    assert r.status == "FAILED" and "not equally spaced" in r.summary and "divided-difference" in r.summary


@pytest.mark.parametrize("method, params, msg", [
    ("NEWTON_FORWARD", {"x": [3, 2, 1], "y": [1, 2, 3], "at": 2}, "increasing order"),
    ("NEWTON_BACKWARD", {"x": [1, 2], "y": [1, 2, 3], "at": 1}, "same number"),
    ("DIVIDED_DIFFERENCE", {"x": [0, 1, 1], "y": [1, 2, 3], "at": 1}, "repeated x"),
    ("DIVIDED_DIFFERENCE", {"x": [1], "y": [1], "at": 1}, "at least 2"),
    ("NEWTON_FORWARD", {"x": "1 2 x", "y": "1 2 3", "at": 1}, "not a number"),
    ("NEWTON_FORWARD", {"x": X, "y": Y, "at": "abc"}, "not a number"),
    ("DIVIDED_DIFFERENCE", {"x": list(range(11)), "y": list(range(11)), "at": 1}, "at most 10"),
])
def test_invalid_interpolation_inputs(method, params, msg):
    r = run(method, params)
    assert r.status == "FAILED" and msg in r.summary


def test_extrapolation_warning():
    r = run("NEWTON_FORWARD", {"x": X, "y": Y, "at": 6})
    assert r.status == "COMPUTED" and any("EXTRAPOLATION" in w for w in r.warnings)
    assert not any("EXTRAPOLATION" in w for w in run("NEWTON_FORWARD", {"x": X, "y": Y, "at": 2}).warnings)


def test_high_degree_warning():
    xs = list(range(9))
    r = run("DIVIDED_DIFFERENCE", {"x": xs, "y": [v * v for v in xs], "at": 4.5})
    assert any("Runge" in w for w in r.warnings)


def test_significant_figures_not_false_precision():
    r = run("DIVIDED_DIFFERENCE", {"x": [0, 1, 3], "y": [1, 3, 2], "at": 2})
    assert len(r.display.replace(".", "").lstrip("0")) <= 6
    assert any("cannot be more accurate than the y data" in w for w in r.warnings)


def test_backward_table_is_bottom_aligned():
    # ∇y_i = y_i − y_(i−1): at x = 4, ∇y = 64 − 27 = 37, ∇²y = 37 − 19 = 18, ∇³y = 18 − 12 = 6
    from smartshop.numerics.interpolation import newton
    r = newton("NEWTON_BACKWARD", "1 2 3 4", "1 8 27 64", 3.5)
    assert r.table[-1] == [4, 64, 37, 18, 6]
    assert r.table[1] == [2, 8, 7, None, None]        # ∇y_2 = 8 − 1 = 7; ∇²y_2 undefined
    assert r.table[0] == [1, 1, None, None, None]
