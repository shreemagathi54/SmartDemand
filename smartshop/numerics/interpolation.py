"""Newton forward / backward interpolation (EQUALLY spaced x) and Newton divided differences (ANY spacing).

Forward:   p = (x − x0)/h;  P(x) = y0 + pΔy0 + p(p−1)/2!·Δ²y0 + p(p−1)(p−2)/3!·Δ³y0 + …
Backward:  p = (x − xn)/h;  P(x) = yn + p∇yn + p(p+1)/2!·∇²yn + p(p+1)(p+2)/3!·∇³yn + …
Divided:   f[xi,…,xj] = (f[xi+1,…,xj] − f[xi,…,xj−1]) / (xj − xi)
           P(x) = f[x0] + (x−x0)f[x0,x1] + (x−x0)(x−x1)f[x0,x1,x2] + …
All three give the SAME polynomial of degree ≤ n−1 through the n points (it is unique); they differ
in how the terms are organised. Forward suits x near the start of the table, backward near the end.

Interpolation estimates values BETWEEN known points. Outside [x_min, x_max] it is extrapolation and
can be badly wrong — it is NOT a demand forecasting method (D-011, D-040). High-degree polynomials
through many points can oscillate (Runge's phenomenon).
"""

from __future__ import annotations

import math

import numpy as np

from smartshop.numerics import inputs as inp
from smartshop.numerics.result import COMPUTED, MethodResult, Step, failed, fmt_sig

LABELS = {"NEWTON_FORWARD": "Newton forward interpolation (equal spacing)",
          "NEWTON_BACKWARD": "Newton backward interpolation (equal spacing)",
          "DIVIDED_DIFFERENCE": "Newton divided-difference interpolation (any spacing)"}
MAX_POINTS = 10
HIGH_DEGREE = 6
SPACING_REL_TOL = 1e-9


def _points(x_in, y_in, method):
    x = inp.parse_vector(x_in, "x values")
    y = inp.parse_vector(y_in, "y values")
    if len(x) != len(y):
        raise inp.InputError(f"x and y must have the same number of values ({len(x)} x, {len(y)} y)")
    if len(x) < 2:
        raise inp.InputError("at least 2 data points are needed")
    if len(x) > MAX_POINTS:
        raise inp.InputError(f"at most {MAX_POINTS} points (higher-degree polynomials are unreliable)")
    if len(set(x.tolist())) != len(x):
        dup = sorted({v for v in x.tolist() if x.tolist().count(v) > 1})
        raise inp.InputError(f"repeated x value(s) {dup}: a function cannot have two values at one x")
    return x, y


def _equal_spacing(x: np.ndarray) -> float:
    d = np.diff(x)
    if np.any(d <= 0):
        raise inp.InputError("x values must be in increasing order for Newton forward/backward")
    h = float(d[0])
    bad = [i for i, di in enumerate(d) if abs(di - h) > SPACING_REL_TOL * max(1.0, abs(h))]
    if bad:
        gaps = ", ".join(f"{x[i + 1]:g} − {x[i]:g} = {d[i]:g}" for i in bad[:3])
        raise inp.InputError(f"x values are not equally spaced (h = {h:g}, but {gaps}). Newton forward/backward "
                             "need equal spacing — use divided-difference interpolation for uneven spacing.")
    return h


def _range_warnings(x: np.ndarray, at: float) -> list[str]:
    w = []
    lo, hi = float(np.min(x)), float(np.max(x))
    if at < lo or at > hi:
        w.append(f"x = {at:g} is outside the data range [{lo:g}, {hi:g}]: this is EXTRAPOLATION and may be very "
                 "inaccurate. Interpolating polynomials are not reliable forecasts.")
    if len(x) - 1 > HIGH_DEGREE:
        w.append(f"Degree {len(x) - 1} polynomial: high degrees can oscillate between points (Runge's phenomenon).")
    return w


def _precision_note(y: np.ndarray) -> str:
    return ("Shown to 6 significant figures; the result cannot be more accurate than the y data and the "
            "assumption that a polynomial describes the function.")


def newton(method: str, x_in, y_in, at_in) -> MethodResult:
    label = LABELS[method]
    try:
        x, y = _points(x_in, y_in, method)
        at = inp._number(at_in, "Interpolation point x")
        h = _equal_spacing(x)
    except inp.InputError as exc:
        return failed(method, label, str(exc))
    n = len(x)
    shown = {"x": x.tolist(), "y": y.tolist(), "at": at}
    diffs = [y.copy()]
    for _ in range(1, n):
        diffs.append(np.diff(diffs[-1]))
    forward = method == "NEWTON_FORWARD"
    origin = 0 if forward else n - 1
    p = (at - x[origin]) / h
    sym = "Δ" if forward else "∇"
    steps = [Step("Equal spacing check", "h = x_(i+1) − x_i must be constant", f"h = {h:g} for all {n - 1} gaps", "OK"),
             Step("Difference table", f"{sym}^k y_i = {sym}^(k−1) y_(i+1) − {sym}^(k−1) y_i",
                  "see the table below; the formula uses the " + ("first row" if forward else "last row")),
             Step("Parameter p", "p = (x − x0)/h" if forward else "p = (x − xn)/h",
                  f"p = ({at:g} − {x[origin]:g}) / {h:g}", f"p = {p:g}")]
    total, coeff, term_rows = 0.0, 1.0, []
    for k in range(n):
        delta = float(diffs[k][0] if forward else diffs[k][-1])
        if k > 0:
            coeff *= (p - (k - 1)) / k if forward else (p + (k - 1)) / k
        term = coeff * delta
        total += term
        factors = "·".join(f"(p{'−' if forward else '+'}{j})" if j else "p" for j in range(k)) or "1"
        term_rows.append(f"k={k}: [{factors}/{k}!] · {sym}^{k}y = {coeff:.6g} × {delta:g} = {term:.6g}   (sum {total:.6g})")
    steps.append(Step("Terms of the formula",
                      "P(x) = y0 + pΔy0 + p(p−1)/2!·Δ²y0 + …" if forward else "P(x) = yn + p∇yn + p(p+1)/2!·∇²yn + …",
                      "\n".join(term_rows), f"P({at:g}) = {fmt_sig(total)}"))
    if forward and p > (n - 1) / 2 and 0 <= p <= n - 1:
        steps.append(Step("Note", "", "x is in the second half of the table; Newton backward would use the nearer "
                          "points first (the polynomial and its value are the same)."))
    if not forward and p < -(n - 1) / 2 and -(n - 1) <= p <= 0:
        steps.append(Step("Note", "", "x is in the first half of the table; Newton forward would use the nearer points first."))
    # Forward: Δ^k y_i sits on row i (top-aligned).  Backward: ∇^k y_i = Δ^k y_(i−k) sits on row i
    # (bottom-aligned), so the last row holds y_n, ∇y_n, ∇²y_n, … — exactly the values the formula uses.
    table = []
    for i in range(n):
        if forward:
            cells = [float(diffs[k][i]) if i < len(diffs[k]) else None for k in range(n)]
        else:
            cells = [float(diffs[k][i - k]) if i >= k else None for k in range(n)]
        table.append([x[i], *cells])
    cols = ["x", "y"] + [f"{sym}^{k}y" for k in range(1, n)]
    return MethodResult(method, label, COMPUTED, f"P({at:g}) = {fmt_sig(total)} (degree-{n - 1} polynomial through {n} points)",
                        value=total, display=fmt_sig(total), inputs=shown, steps=steps, table_columns=cols, table=table,
                        warnings=_range_warnings(x, at) + [_precision_note(y)],
                        stopping_criterion="direct method (no iteration): all n−1 differences are used",
                        stop_reason="computed exactly from the difference table")


def divided_difference(x_in, y_in, at_in) -> MethodResult:
    method, label = "DIVIDED_DIFFERENCE", LABELS["DIVIDED_DIFFERENCE"]
    try:
        x, y = _points(x_in, y_in, method)
        at = inp._number(at_in, "Interpolation point x")
    except inp.InputError as exc:
        return failed(method, label, str(exc))
    n = len(x)
    shown = {"x": x.tolist(), "y": y.tolist(), "at": at}
    levels = [y.copy()]
    examples = []
    for k in range(1, n):
        prev = levels[-1]
        cur = np.array([(prev[i + 1] - prev[i]) / (x[i + k] - x[i]) for i in range(n - k)])
        if k <= 2:
            examples.append(f"f[x0..x{k}] = ({prev[1]:.6g} − {prev[0]:.6g}) / ({x[k]:g} − {x[0]:g}) = {cur[0]:.6g}")
        levels.append(cur)
    coeffs = [float(levels[k][0]) for k in range(n)]
    total, prod, rows = 0.0, 1.0, []
    for k in range(n):
        if k > 0:
            prod *= at - x[k - 1]
        term = prod * coeffs[k]
        total += term
        factors = "".join(f"(x−{x[j]:g})" for j in range(k)) or "1"
        rows.append(f"k={k}: {factors} · f[x0..x{k}] = {prod:.6g} × {coeffs[k]:.6g} = {term:.6g}   (sum {total:.6g})")
    uneven = n > 2 and len({round(d, 12) for d in np.diff(np.sort(x))}) > 1
    steps = [Step("Spacing", "divided differences allow any distinct x values",
                  "uneven spacing" if uneven else "equal spacing (Newton forward would give the same value)", "OK"),
             Step("Divided differences", "f[xi..xj] = (f[xi+1..xj] − f[xi..xj−1]) / (xj − xi)", "\n".join(examples)),
             Step("Newton's form", "P(x) = f[x0] + (x−x0)f[x0,x1] + (x−x0)(x−x1)f[x0,x1,x2] + …", "\n".join(rows),
                  f"P({at:g}) = {fmt_sig(total)}")]
    table = [[x[i], *[float(levels[k][i]) if i < len(levels[k]) else None for k in range(n)]] for i in range(n)]
    cols = ["x", "f[x]"] + [f"order {k}" for k in range(1, n)]
    return MethodResult(method, label, COMPUTED, f"P({at:g}) = {fmt_sig(total)} (degree-{n - 1} polynomial through {n} points)",
                        value=total, display=fmt_sig(total), inputs=shown, steps=steps, table_columns=cols, table=table,
                        warnings=_range_warnings(x, at) + [_precision_note(y)],
                        stopping_criterion="direct method (no iteration): all divided differences are used",
                        stop_reason="computed exactly from the divided-difference table")
