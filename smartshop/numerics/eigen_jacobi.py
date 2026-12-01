"""Jacobi ROTATION method: all eigenvalues and eigenvectors of a SYMMETRIC matrix.

(Not the Jacobi iterative method for Ax = b in linear_iterative.py.)

Idea: repeatedly choose the largest off-diagonal entry a_pq and apply a plane rotation P that
makes it zero:  A' = Pᵀ A P.  The rotation angle satisfies  tan 2θ = 2·a_pq / (a_pp − a_qq)
(θ = π/4 when a_pp = a_qq). Rotations keep the eigenvalues; the matrix tends to diagonal form,
whose diagonal holds the eigenvalues, and the product of all rotations V = P1·P2·… holds the
eigenvectors as columns.
Stopping criterion: largest |off-diagonal entry| < tolerance, or the rotation limit.
Requirement: A must be symmetric (then all eigenvalues are real and the method always converges).
"""

from __future__ import annotations

import math

import numpy as np

from smartshop.numerics import inputs as inp
from smartshop.numerics.result import (CONVERGED, NOT_CONVERGED, MethodResult, Step, decimals_for_tolerance, failed,
                                       fmt, fmt_vec)

METHOD, LABEL = "JACOBI_EIGEN", "Jacobi rotation method (eigenvalues of a symmetric matrix)"


def solve(a_in, tol_in=1e-8, max_iter_in=100) -> MethodResult:
    try:
        a = inp.parse_matrix(a_in, "Matrix A")
        tol, max_rot = inp.parse_tolerance(tol_in), inp.parse_max_iter(max_iter_in)
    except inp.InputError as exc:
        return failed(METHOD, LABEL, str(exc))
    n = a.shape[0]
    dec = decimals_for_tolerance(tol)
    shown = {"A": a.tolist(), "tolerance": tol, "max_rotations": max_rot}
    if not inp.is_symmetric(a):
        return failed(METHOD, LABEL, "A is not symmetric (a_ij ≠ a_ji). The Jacobi rotation method needs a symmetric "
                      "matrix; a non-symmetric matrix may have complex eigenvalues. Use the Power method for a "
                      "dominant eigenvalue instead.", shown)
    if n == 1:
        return MethodResult(METHOD, LABEL, CONVERGED, f"1 × 1 matrix: eigenvalue {fmt(a[0, 0], dec)}",
                            value={"eigenvalues": [float(a[0, 0])], "eigenvectors": [[1.0]]},
                            display=fmt(a[0, 0], dec), inputs=shown, decimals=dec)

    work, v = a.copy(), np.eye(n)
    steps = [Step("Rotation rule", "choose the largest |a_pq| (p < q);  tan 2θ = 2a_pq / (a_pp − a_qq);  "
                  "A ← Pᵀ A P;  V ← V P", "The rotation P equals the identity except P_pp = P_qq = cos θ, "
                  "P_pq = −sin θ, P_qp = sin θ.")]
    table = []
    status, reason, k = NOT_CONVERGED, f"reached the maximum of {max_rot} rotations", 0

    def largest_off(m):
        off = np.abs(m - np.diag(np.diag(m)))
        p, q = np.unravel_index(int(np.argmax(np.triu(off, 1))), m.shape)
        return int(p), int(q), float(off[p, q])

    p, q, biggest = largest_off(work)
    if biggest < tol:
        status, reason = CONVERGED, "A is already diagonal (all off-diagonal entries below the tolerance)"
    else:
        for k in range(1, max_rot + 1):
            app, aqq, apq = work[p, p], work[q, q], work[p, q]
            theta = math.pi / 4 if app == aqq else 0.5 * math.atan2(2 * apq, app - aqq)
            c, s = math.cos(theta), math.sin(theta)
            rot = np.eye(n)
            rot[p, p] = rot[q, q] = c
            rot[p, q], rot[q, p] = -s, s
            work = rot.T @ work @ rot
            work = (work + work.T) / 2                         # remove rounding asymmetry
            v = v @ rot
            if k == 1:
                steps.append(Step(f"Rotation 1: largest off-diagonal a_{p + 1}{q + 1} = {apq:g}",
                                  "θ = ½·atan( 2a_pq / (a_pp − a_qq) )" if app != aqq else "a_pp = a_qq  ⇒  θ = π/4",
                                  f"θ = ½·atan( 2·{apq:g} / ({app:g} − {aqq:g}) ) = {theta:.6f} rad" if app != aqq
                                  else f"θ = π/4 = {theta:.6f} rad",
                                  "A after rotation 1 = " + "; ".join(fmt_vec(r, dec) for r in work)))
            p_new, q_new, biggest = largest_off(work)
            table.append([k, f"({p + 1},{q + 1})", apq, theta, biggest])
            p, q = p_new, q_new
            if biggest < tol:
                status, reason = CONVERGED, f"largest |off-diagonal| = {biggest:.2e} < tolerance {tol:g} after {k} rotation(s)"
                break

    order = np.argsort(-np.diag(work))
    values = np.diag(work)[order]
    vectors = v[:, order]
    for j in range(n):                                          # sign convention: largest component positive
        if vectors[np.argmax(np.abs(vectors[:, j])), j] < 0:
            vectors[:, j] *= -1
    residual = max(float(np.max(np.abs(a @ vectors[:, j] - values[j] * vectors[:, j]))) for j in range(n))
    steps.append(Step("Stopping criterion", f"stop when max |a_ij| (i ≠ j) < {tol:g}  or  {max_rot} rotations", "", reason))
    if status == CONVERGED:
        steps.append(Step("Eigenpairs (diagonal of the final A; columns of V)", "check: max |A·v − λ·v|",
                          "\n".join(f"λ{j + 1} = {fmt(values[j], dec)},  v{j + 1} = {fmt_vec(vectors[:, j], dec)}"
                                    for j in range(n)), f"residual = {residual:.2e}"))
    display = ", ".join(fmt(x, dec) for x in values) if status == CONVERGED else ""
    return MethodResult(METHOD, LABEL, status,
                        f"{status}: eigenvalues {display}" if status == CONVERGED else f"{status}: {reason}. No answer reported.",
                        value={"eigenvalues": values.tolist(), "eigenvectors": vectors.T.tolist()} if status == CONVERGED else None,
                        display=display, inputs=shown, steps=steps,
                        table_columns=["rotation", "(p,q)", "a_pq zeroed", "θ (rad)", "largest |off-diagonal| after"],
                        table=table, stopping_criterion=f"max |off-diagonal| < {tol:g}, at most {max_rot} rotations",
                        stop_reason=reason, iterations=k, decimals=dec)
