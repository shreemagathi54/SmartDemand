"""Jacobi iterative method and Gauss-Seidel method for solving A x = b.

(The *Jacobi iterative method* solves linear systems. It is unrelated to the *Jacobi rotation
method* for eigenvalues in eigen_jacobi.py — same mathematician, different problem.)

Jacobi:        x_i(k+1) = ( b_i − Σ_{j≠i} a_ij · x_j(k) ) / a_ii          (uses only old values)
Gauss-Seidel:  x_i(k+1) = ( b_i − Σ_{j<i} a_ij · x_j(k+1) − Σ_{j>i} a_ij · x_j(k) ) / a_ii
                                                                       (uses new values at once)
Stopping criterion: max_i |x_i(k+1) − x_i(k)| < tolerance, or the iteration limit is reached.
Convergence: guaranteed for every starting vector iff the spectral radius ρ(T) of the iteration
matrix T is < 1. Strict diagonal dominance is a simple SUFFICIENT condition (not necessary);
Gauss-Seidel also converges for symmetric positive-definite A.
"""

from __future__ import annotations

import math

import numpy as np

from common.scl import inputs as inp
from common.scl.result import (CONVERGED, decimals_for_tolerance, DIVERGED, failed, fmt, fmt_vec, MethodResult, NOT_CONVERGED, Step)


DIVERGENCE_LIMIT = 1e12

LABELS = {"JACOBI_LINEAR": "Jacobi iterative method (linear system Ax = b)",
          "GAUSS_SEIDEL": "Gauss-Seidel iterative method (linear system Ax = b)"}


def iteration_matrix(a: np.ndarray, method: str) -> np.ndarray:
    """T such that x(k+1) = T x(k) + c.  Jacobi: T = −D⁻¹(L+U);  Gauss-Seidel: T = −(D+L)⁻¹U."""
    d = np.diag(np.diag(a))
    lower, upper = np.tril(a, -1), np.triu(a, 1)
    if method == "JACOBI_LINEAR":
        return -np.linalg.solve(d, lower + upper)
    return -np.linalg.solve(d + lower, upper)


def spectral_radius(t: np.ndarray) -> float:
    return float(np.max(np.abs(np.linalg.eigvals(t))))


def error_estimate(rho: float, last_change: float) -> float:
    """Standard a-posteriori estimate ‖x(k) − x*‖ ≲ ρ/(1−ρ)·‖x(k) − x(k−1)‖ (valid only when ρ < 1)."""
    return float("inf") if rho >= 1 else rho / (1 - rho) * last_change


def iterate(method: str, a: np.ndarray, b: np.ndarray, tol: float, max_iter: int,
            x0: np.ndarray | None = None) -> tuple[np.ndarray, int, str]:
    """The bare iteration of solve() (same formulas and stopping rule) without the step records, for use
    inside the forecasting engine where it runs thousands of times. Returns (x, iterations, status)."""
    rows, rhs = np.asarray(a, dtype=float).tolist(), np.asarray(b, dtype=float).tolist()   # plain floats: fast loop
    n = len(rhs)
    off = [[(j, rows[i][j]) for j in range(n) if j != i and rows[i][j] != 0.0] for i in range(n)]
    x = [0.0] * n if x0 is None else [float(v) for v in x0]
    gs = method == "GAUSS_SEIDEL"
    for k in range(1, max_iter + 1):
        new = list(x)
        source = new if gs else x
        for i in range(n):
            s = 0                                   # same summation order as solve(): identical results
            for j, aij in off[i]:
                s += aij * source[j]
            new[i] = (rhs[i] - s) / rows[i][i]
        change = max(abs(p - q) for p, q in zip(new, x))
        x = new
        if not all(math.isfinite(v) for v in x) or change > DIVERGENCE_LIMIT:
            return np.array(x), k, DIVERGED
        if change < tol:
            return np.array(x), k, CONVERGED
    return np.array(x), max_iter, NOT_CONVERGED


def solve(method: str, a_in, b_in, x0_in=None, tol_in=1e-6, max_iter_in=100) -> MethodResult:
    label = LABELS[method]
    try:
        a = inp.parse_matrix(a_in, "Matrix A")
        n = a.shape[0]
        b = inp.parse_vector(b_in, "Vector b", n)
        x0 = np.zeros(n) if inp.is_blank(x0_in) else inp.parse_vector(x0_in, "Starting vector x0", n)
        tol, max_iter = inp.parse_tolerance(tol_in), inp.parse_max_iter(max_iter_in)
    except inp.InputError as exc:
        return failed(method, label, str(exc))
    dec = decimals_for_tolerance(tol)
    shown = {"A": a.tolist(), "b": b.tolist(), "x0": x0.tolist(), "tolerance": tol, "max_iterations": max_iter}
    zero_diag = [i + 1 for i in range(n) if a[i, i] == 0]
    if zero_diag:
        return failed(method, label, f"a_ii = 0 on row(s) {zero_diag}: the formula divides by a_ii. Reorder the "
                      "equations (swap rows) so no diagonal entry is zero, ideally making A diagonally dominant.", shown)
    if inp.is_singular(a):
        return failed(method, label, "A is singular (or numerically singular): Ax = b has no unique solution, so no "
                      "iterative method can find one.", shown)

    warnings: list[str] = []
    dominant, notes = inp.diagonal_dominance(a)
    t = iteration_matrix(a, method)
    rho = spectral_radius(t)
    cond = inp.condition_number(a)
    if not dominant:
        warnings.append("A is not strictly diagonally dominant (" + "; ".join(notes) + "), so convergence is not "
                        "guaranteed by that test.")
    if rho >= 1:
        warnings.append(f"Spectral radius ρ(T) = {rho:.4f} ≥ 1: the iteration is not expected to converge.")
    if cond > inp.COND_WARN:
        warnings.append(f"A is ill-conditioned (condition number ≈ {cond:.2e}); even a converged answer may have "
                        "few correct digits.")

    gs = method == "GAUSS_SEIDEL"
    var = [f"x{i + 1}" for i in range(n)]
    steps = [
        Step("Iteration formula",
             "x_i(k+1) = ( b_i − Σ_{j<i} a_ij·x_j(k+1) − Σ_{j>i} a_ij·x_j(k) ) / a_ii" if gs
             else "x_i(k+1) = ( b_i − Σ_{j≠i} a_ij·x_j(k) ) / a_ii"),
        Step("Convergence check before iterating",
             "converges for every x0  ⇔  ρ(T) < 1;   T = " + ("−(D+L)⁻¹U" if gs else "−D⁻¹(L+U)"),
             f"diagonally dominant: {'yes' if dominant else 'no'}",
             f"ρ(T) = {rho:.4f} → " + ("convergence expected" if rho < 1 else "NOT expected to converge")),
    ]
    x = x0.copy()
    table = []
    status, reason, k = NOT_CONVERGED, f"reached the maximum of {max_iter} iterations without meeting the tolerance", 0
    for k in range(1, max_iter + 1):
        new = x.copy()
        subs = []
        for i in range(n):
            source = new if gs else x
            s = sum(a[i, j] * source[j] for j in range(n) if j != i)
            new[i] = (b[i] - s) / a[i, i]
            if k == 1:
                terms = " − ".join(f"({a[i, j]:g})({fmt(source[j], dec)})" for j in range(n) if j != i)
                subs.append(f"{var[i]}(1) = ( {b[i]:g} − {terms} ) / {a[i, i]:g} = {fmt(new[i], dec)}")
        if k == 1:
            steps.append(Step("Iteration 1 in full (starting from x0 = " + fmt_vec(x, dec) + ")",
                              "Gauss-Seidel uses each new value immediately" if gs else "Jacobi uses only the previous values",
                              "\n".join(subs)))
        change = float(np.max(np.abs(new - x)))
        table.append([k, *new.tolist(), change])
        x = new
        if not np.all(np.isfinite(x)) or change > DIVERGENCE_LIMIT:
            status, reason = DIVERGED, f"the changes grew beyond {DIVERGENCE_LIMIT:.0e} at iteration {k}: the method diverges"
            break
        if change < tol:
            status, reason = CONVERGED, f"max |x(k) − x(k−1)| = {change:.2e} < tolerance {tol:g} at iteration {k}"
            break

    residual = float(np.max(np.abs(a @ x - b))) if np.all(np.isfinite(x)) else float("inf")
    exact = np.linalg.solve(a, b)
    steps.append(Step("Stopping criterion", f"stop when max_i |x_i(k) − x_i(k−1)| < {tol:g}  or  k = {max_iter}", "", reason))
    if status == CONVERGED:
        steps.append(Step("Answer and check", "residual r = max |A·x − b|",
                          f"x = {fmt_vec(x, dec)}", f"r = {residual:.2e}; direct solution for comparison: {fmt_vec(exact, dec)}"))
        # A small last change does not mean a small error: error ≲ ρ/(1−ρ) · last change (estimate, uses ρ(T)).
        # A tiny change between iterations does not prove A·x ≈ b (e.g. entries of wildly different sizes):
        # the same relative test as the power method's residual check.
        if residual > 1e3 * tol * max(1.0, float(np.max(np.abs(b)))):
            warnings.append(f"The residual r = max |A·x − b| = {residual:.2e} is large compared with the tolerance "
                            f"{tol:g}: the iterations stopped changing, but A·x does not reproduce b closely. This "
                            "usually means A is badly scaled (entries of very different sizes). Compare with the "
                            "direct solution shown, and treat the result with caution.")
        bound = error_estimate(rho, change)
        steps.append(Step("How accurate is the answer?", "estimated error ≲ ρ/(1 − ρ) × last change",
                          f"{rho:.4f}/(1 − {rho:.4f}) × {change:.2e}", f"≈ {bound:.1e}"))
        if bound > 0.5 * 10 ** (-dec):
            warnings.append(f"Estimated error ≈ {bound:.1e} is larger than the shown precision (±{0.5 * 10 ** (-dec):.0e}): "
                            "the last displayed digit may be off. Use a smaller tolerance for more correct digits.")
        summary = f"{status} in {k} iterations: x = {fmt_vec(x, dec)}"
        display = fmt_vec(x, dec)
    else:
        summary = f"{status}: {reason}. No answer is reported."
        display = ""
    return MethodResult(method, label, status, summary, value=x.tolist() if status == CONVERGED else None,
                        display=display, inputs=shown, steps=steps, table_columns=["k", *var, "max change"],
                        table=table, warnings=warnings,
                        stopping_criterion=f"max |x(k) − x(k−1)| < {tol:g}, at most {max_iter} iterations",
                        stop_reason=reason, iterations=k, decimals=dec)
