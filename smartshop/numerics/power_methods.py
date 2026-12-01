"""Power method (dominant eigenvalue) and Inverse Power method (eigenvalue closest to a shift σ).

Power method:          y(k) = A·x(k−1);   m_k = component of y(k) with the largest |value|;
                       x(k) = y(k) / m_k;  m_k → λ_dominant, x(k) → its eigenvector (largest entry 1).
Inverse power method:  solve (A − σI)·y(k) = x(k−1) (never form the inverse);  scale as above;
                       μ = m_k → 1/(λ − σ)  ⇒  λ = σ + 1/μ   (the eigenvalue closest to σ).
Stopping criterion: |m_k − m_(k−1)| < tol AND max |x(k) − x(k−1)| < tol, or the iteration limit.

Limitations (reported, not hidden):
* needs ONE eigenvalue strictly largest in magnitude (power) / strictly closest to σ (inverse);
  if two tie (e.g. λ = 3 and −3, a complex pair, or σ exactly midway) the iteration oscillates;
* speed depends on |λ2/λ1| — close to 1 means very slow;
* the start vector must have a component along the wanted eigenvector (a random/ones vector usually does);
* inverse power: if σ IS an eigenvalue, A − σI is singular and the method cannot start; a shift very
  close to an eigenvalue converges fast but the linear solves are ill-conditioned.
"""

from __future__ import annotations

import numpy as np

from smartshop.numerics import inputs as inp
from smartshop.numerics.result import (CONVERGED, NOT_CONVERGED, MethodResult, Step, decimals_for_tolerance, failed,
                                       fmt, fmt_vec)

LABELS = {"POWER": "Power method (dominant eigenvalue)",
          "INVERSE_POWER": "Inverse power method (eigenvalue closest to a shift σ)"}


def _scale(y: np.ndarray) -> float:
    return float(y[int(np.argmax(np.abs(y)))])


def solve(method: str, a_in, x0_in=None, tol_in=1e-6, max_iter_in=200, shift_in=0.0) -> MethodResult:
    label = LABELS[method]
    inverse = method == "INVERSE_POWER"
    try:
        a = inp.parse_matrix(a_in, "Matrix A")
        n = a.shape[0]
        x = np.ones(n) if inp.is_blank(x0_in) else inp.parse_vector(x0_in, "Starting vector x0", n)
        tol, max_iter = inp.parse_tolerance(tol_in), inp.parse_max_iter(max_iter_in)
        shift = inp._number(shift_in, "Shift σ") if inverse else 0.0
    except inp.InputError as exc:
        return failed(method, label, str(exc))
    dec = decimals_for_tolerance(tol)
    shown = {"A": a.tolist(), "x0": x.tolist(), "tolerance": tol, "max_iterations": max_iter}
    if inverse:
        shown["shift"] = shift
    if not np.any(x):
        return failed(method, label, "the starting vector is all zeros; it must have at least one non-zero entry", shown)

    warnings: list[str] = []
    m_mat = a - shift * np.eye(n) if inverse else a
    if inverse:
        if inp.is_singular(m_mat):
            return failed(method, label, f"A − σI is singular for σ = {shift:g}: σ is (numerically) an eigenvalue of A, "
                          "so (A − σI)y = x has no unique solution. Move σ slightly (e.g. σ + 0.01) — a shift close to "
                          "an eigenvalue converges quickly.", shown)
        cond = inp.condition_number(m_mat)
        if cond > inp.COND_WARN:
            warnings.append(f"A − σI is ill-conditioned (condition ≈ {cond:.1e}); results may lose digits.")

    steps = [Step("Iteration formula",
                  "solve (A − σI)·y(k) = x(k−1);  m_k = entry of y(k) with largest |·|;  x(k) = y(k)/m_k;  λ = σ + 1/m_k"
                  if inverse else "y(k) = A·x(k−1);  m_k = entry of y(k) with largest |·|;  x(k) = y(k)/m_k;  λ ≈ m_k")]
    table, m_prev, lam = [], None, None
    status, reason, k = NOT_CONVERGED, (f"reached the maximum of {max_iter} iterations; the estimates are still changing. "
                                        "Possible causes: two eigenvalues of equal magnitude"
                                        + (" (or σ exactly midway between two eigenvalues)" if inverse else
                                           " (e.g. λ and −λ, or a complex pair)") + ", or slow convergence."), 0
    for k in range(1, max_iter + 1):
        y = np.linalg.solve(m_mat, x) if inverse else a @ x
        if not np.any(np.abs(y) > 1e-300):
            return failed(method, label, f"A·x became the zero vector at iteration {k}: the start vector lies in the null "
                          "space of A (eigenvalue 0 direction). Choose a different start vector.", shown, warnings)
        m = _scale(y)
        x_new = y / m
        lam = shift + 1.0 / m if inverse else m
        if k == 1:
            steps.append(Step("Iteration 1 in full", "solve (A − σI)y = x0" if inverse else "y = A·x0",
                              f"y(1) = {fmt_vec(y, dec)};  m_1 = {fmt(m, dec)};  x(1) = y/m = {fmt_vec(x_new, dec)}",
                              f"λ estimate = {fmt(lam, dec)}" + (f" ( = {shift:g} + 1/{fmt(m, dec)} )" if inverse else "")))
        dx = float(np.max(np.abs(x_new - x)))
        dm = abs(m - m_prev) if m_prev is not None else float("inf")
        table.append([k, *x_new.tolist(), m, lam, dx])
        x, m_prev = x_new, m
        if dm < tol and dx < tol:
            status, reason = CONVERGED, (f"|m_k − m_(k−1)| = {dm:.2e} and max |x(k) − x(k−1)| = {dx:.2e} are both "
                                         f"< tolerance {tol:g} at iteration {k}")
            break

    residual = float(np.max(np.abs(a @ x - lam * x))) if status == CONVERGED else None
    steps.append(Step("Stopping criterion", f"stop when |m_k − m_(k−1)| < {tol:g} and max |x(k) − x(k−1)| < {tol:g}, "
                      f"or k = {max_iter}", "", reason))
    if status == CONVERGED:
        steps.append(Step("Answer and check", "residual = max |A·x − λ·x|",
                          f"λ = {fmt(lam, dec)},  x = {fmt_vec(x, dec)}", f"residual = {residual:.2e}"))
        if residual > 1e3 * tol * max(1.0, abs(lam)):
            warnings.append("The residual is large compared with the tolerance; treat the result with caution.")
        # Independent cross-check: a converged iteration is an eigenpair, but not necessarily the WANTED one
        # (e.g. x0 with no component along the dominant eigenvector converges to another eigenvalue).
        eig = np.linalg.eigvals(a)
        wanted = eig[int(np.argmin(np.abs(eig - shift)))] if inverse else eig[int(np.argmax(np.abs(eig)))]
        steps.append(Step("Cross-check (numpy.linalg.eigvals, for verification only)",
                          "eigenvalue closest to σ" if inverse else "eigenvalue of largest magnitude",
                          "all eigenvalues: " + ", ".join(f"{complex(e).real:.6g}" + (f"{complex(e).imag:+.3g}i" if abs(complex(e).imag) > 1e-12 else "")
                                                         for e in eig), f"expected ≈ {complex(wanted).real:.6g}"))
        if abs(complex(wanted).imag) > 1e-9 or abs(complex(wanted).real - lam) > 1e3 * tol * max(1.0, abs(lam)):
            warnings.append(f"The iteration converged to λ = {fmt(lam, dec)}, but the "
                            + ("eigenvalue closest to σ" if inverse else "dominant eigenvalue")
                            + f" is ≈ {complex(wanted).real:.6g}. The start vector probably had no component along "
                            "the wanted eigenvector — try a different x0.")
    cols = ["k", *[f"x{i + 1}" for i in range(n)], "m_k (scale)", "λ estimate", "max change in x"]
    return MethodResult(method, label, status,
                        f"{status} in {k} iterations: λ = {fmt(lam, dec)}, eigenvector {fmt_vec(x, dec)}"
                        if status == CONVERGED else f"{status}: {reason} No answer is reported.",
                        value={"eigenvalue": lam, "eigenvector": x.tolist()} if status == CONVERGED else None,
                        display=fmt(lam, dec) if status == CONVERGED else "", inputs=shown, steps=steps,
                        table_columns=cols, table=table, warnings=warnings,
                        stopping_criterion=f"|Δm| < {tol:g} and max |Δx| < {tol:g}, at most {max_iter} iterations",
                        stop_reason=reason, iterations=k, decimals=dec)
