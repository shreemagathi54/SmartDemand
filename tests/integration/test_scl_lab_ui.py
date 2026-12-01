"""SCL Methods Lab page through Streamlit AppTest (no database is touched)."""

import pytest
from streamlit.testing.v1 import AppTest

from smartshop.numerics import lab
from smartshop.numerics.result import MethodResult
from smartshop.ui.views.scl_lab_view import table_frame

PAGE = "app/app_pages/scl_lab.py"


def _app(project_root):
    at = AppTest.from_file(str(project_root / PAGE), default_timeout=30).run()
    assert not at.exception, at.exception
    return at


def _calculate(at):
    next(b for b in at.button if b.label == "Calculate").click()
    at.run()
    assert not at.exception, at.exception
    return at


def test_page_renders_with_example_and_no_result_yet(project_root):
    at = _app(project_root)
    assert at.title[0].value == "SCL Methods Lab"
    assert any("never feed" in i.value for i in at.info)
    assert at.text_area(key="scl_JACOBI_LINEAR_A").value.startswith("4 1 2")
    assert any("press Calculate" in i.value for i in at.info)


def test_quick_mode_jacobi_shows_answer_without_steps(project_root):
    at = _calculate(_app(project_root))
    assert any("CONVERGED" in s.value for s in at.success)
    assert at.metric[0].value == "(0.5000, 1.0000, 0.5000)"      # x = (0.5, 1, 0.5), 4 decimals for tol 1e-4
    assert not any(s.value == "Step by step" for s in at.subheader)


def test_guided_mode_shows_formula_steps_and_iteration_table(project_root):
    at = _app(project_root)
    at.radio(key="scl_mode").set_value("Guided").run()
    _calculate(at)
    heads = [s.value for s in at.subheader]
    assert "Step by step" in heads and "Iteration table" in heads
    codes = " ".join(c.value for c in at.code)
    assert "x_i(k+1)" in codes and "x1(1) = ( 4 −" in codes
    table = at.dataframe[0].value
    assert list(table.columns)[:2] == ["k", "x1"] and table.iloc[0]["x1"] == "1.000000"


def test_invalid_input_shows_error_not_crash(project_root):
    at = _app(project_root)
    at.text_area(key="scl_JACOBI_LINEAR_A").set_value("4 1\n2")   # form field: committed on submit
    _calculate(at)
    assert any("FAILED" in e.value and "same number of entries" in e.value for e in at.error)
    assert not at.metric


def test_divergent_system_is_reported_without_an_answer(project_root):
    at = _app(project_root)
    at.text_area(key="scl_JACOBI_LINEAR_A").set_value("1 2\n3 1")   # form field: committed on submit
    at.text_input(key="scl_JACOBI_LINEAR_b").set_value("3 4")   # form field: committed on submit
    at.text_input(key="scl_JACOBI_LINEAR_x0").set_value("0 0")   # form field: committed on submit
    _calculate(at)
    assert any(("DIVERGED" in w.value or "NOT_CONVERGED" in w.value) for w in at.warning)
    assert any("Spectral radius" in w.value for w in at.warning)
    assert not at.metric


@pytest.mark.parametrize("group,method", [("Eigenvalues", "JACOBI_EIGEN"), ("Eigenvalues", "POWER"),
                                          ("Eigenvalues", "INVERSE_POWER"), ("Interpolation", "NEWTON_FORWARD"),
                                          ("Interpolation", "NEWTON_BACKWARD"), ("Interpolation", "DIVIDED_DIFFERENCE"),
                                          ("Linear systems", "GAUSS_SEIDEL")])
def test_every_method_example_runs_in_guided_mode(project_root, group, method):
    at = _app(project_root)
    at.radio(key="scl_group").set_value(group).run()
    at.selectbox(key=f"scl_method_{group}").set_value(method).run()
    at.radio(key="scl_mode").set_value("Guided").run()
    _calculate(at)
    assert any(("CONVERGED" in s.value or "COMPUTED" in s.value) for s in at.success), [e.value for e in at.error]
    assert at.dataframe, "guided mode should show the table"


def test_newton_forward_rejects_uneven_spacing_in_ui(project_root):
    at = _app(project_root)
    at.radio(key="scl_group").set_value("Interpolation").run()
    at.text_input(key="scl_NEWTON_FORWARD_x").set_value("1 2 4 5")   # form field: committed on submit
    _calculate(at)
    assert any("not equally spaced" in e.value and "divided-difference" in e.value for e in at.error)


def test_table_frame_formats_without_false_precision():
    r = lab.run("NEWTON_FORWARD", lab.EXAMPLES["NEWTON_FORWARD"])
    df = table_frame(r)
    assert list(df.iloc[0]) == ["1", "1", "7", "12", "6"]
    assert df.iloc[3, 2] == ""                         # no difference below the triangle
    r = lab.run("JACOBI_LINEAR", lab.EXAMPLES["JACOBI_LINEAR"])
    df = table_frame(r)
    assert df.iloc[0]["k"] == "1" and "e" in df.iloc[0]["max change"]
    assert isinstance(r, MethodResult)
