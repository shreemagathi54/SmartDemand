"""Single entry point for the SCL Methods Lab page: METHODS (what to show) and run() (what to compute).

The page passes raw user input (text or numbers); run() always returns a MethodResult — invalid
input or an unexpected numerical error becomes a FAILED result with a message, never a crash.
Results are for learning only and never feed shop decisions (D-011).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from smartshop.numerics import eigen_jacobi, interpolation, linear_iterative, power_methods
from smartshop.numerics.result import MethodResult, failed


@dataclass(frozen=True)
class MethodInfo:
    code: str
    label: str
    group: str
    inputs: tuple[str, ...]
    purpose: str
    converges_when: str
    limitations: str


METHODS: dict[str, MethodInfo] = {m.code: m for m in (
    MethodInfo("JACOBI_LINEAR", linear_iterative.LABELS["JACOBI_LINEAR"], "Linear systems",
               ("A", "b", "x0", "tolerance", "max_iterations"),
               "Solves Ax = b by repeatedly solving each equation for its own variable using the previous values.",
               "For every start vector iff ρ(T) < 1 (T = −D⁻¹(L+U)); strict diagonal dominance is sufficient.",
               "Can diverge; slow when ρ(T) is near 1; needs non-zero diagonal; ill-conditioned A loses digits."),
    MethodInfo("GAUSS_SEIDEL", linear_iterative.LABELS["GAUSS_SEIDEL"], "Linear systems",
               ("A", "b", "x0", "tolerance", "max_iterations"),
               "Like Jacobi, but each new value is used immediately within the same sweep.",
               "For every start vector iff ρ(T) < 1 (T = −(D+L)⁻¹U); diagonal dominance or symmetric positive-definite A is sufficient.",
               "Can diverge; result depends on equation order; needs non-zero diagonal."),
    MethodInfo("JACOBI_EIGEN", eigen_jacobi.LABEL, "Eigenvalues",
               ("A", "tolerance", "max_iterations"),
               "Finds ALL eigenvalues and eigenvectors of a symmetric matrix by plane rotations (not the Ax = b Jacobi).",
               "Always, for a symmetric matrix (off-diagonal entries shrink every rotation).",
               "Symmetric matrices only; cost grows quickly with size."),
    MethodInfo("POWER", power_methods.LABELS["POWER"], "Eigenvalues",
               ("A", "x0", "tolerance", "max_iterations"),
               "Finds the eigenvalue of largest magnitude and its eigenvector by repeated multiplication.",
               "When one eigenvalue is strictly largest in magnitude and x0 has a component along its eigenvector.",
               "Fails/oscillates for ties in magnitude (λ, −λ) or complex pairs; slow when |λ2/λ1| ≈ 1."),
    MethodInfo("INVERSE_POWER", power_methods.LABELS["INVERSE_POWER"], "Eigenvalues",
               ("A", "x0", "shift", "tolerance", "max_iterations"),
               "Finds the eigenvalue closest to a chosen shift σ (σ = 0: smallest in magnitude).",
               "When exactly one eigenvalue is closest to σ and A − σI is not singular.",
               "Cannot start if σ is an eigenvalue (singular); no convergence if σ is midway between two eigenvalues."),
    MethodInfo("NEWTON_FORWARD", interpolation.LABELS["NEWTON_FORWARD"], "Interpolation",
               ("x", "y", "at"), "Polynomial through equally spaced points, built from forward differences.",
               "Direct method (no iteration).", "Equal spacing required; extrapolation unreliable; not a forecaster."),
    MethodInfo("NEWTON_BACKWARD", interpolation.LABELS["NEWTON_BACKWARD"], "Interpolation",
               ("x", "y", "at"), "Same polynomial built from backward differences — convenient near the end of the table.",
               "Direct method (no iteration).", "Equal spacing required; extrapolation unreliable; not a forecaster."),
    MethodInfo("DIVIDED_DIFFERENCE", interpolation.LABELS["DIVIDED_DIFFERENCE"], "Interpolation",
               ("x", "y", "at"), "Polynomial through points with ANY spacing, built from divided differences.",
               "Direct method (no iteration).", "Distinct x values required; extrapolation unreliable; not a forecaster."),
)}


def run(method: str, params: dict[str, Any]) -> MethodResult:
    if method not in METHODS:
        return failed(method, method, f"unknown method; choose one of {', '.join(METHODS)}")
    p = params
    try:
        with np.errstate(all="ignore"):           # overflow during divergence is detected and reported, not printed
            if method in ("JACOBI_LINEAR", "GAUSS_SEIDEL"):
                return linear_iterative.solve(method, p.get("A"), p.get("b"), p.get("x0"),
                                              p.get("tolerance", 1e-6), p.get("max_iterations", 100))
            if method == "JACOBI_EIGEN":
                return eigen_jacobi.solve(p.get("A"), p.get("tolerance", 1e-8), p.get("max_iterations", 100))
            if method in ("POWER", "INVERSE_POWER"):
                return power_methods.solve(method, p.get("A"), p.get("x0"), p.get("tolerance", 1e-6),
                                           p.get("max_iterations", 200), p.get("shift", 0.0))
            if method == "DIVIDED_DIFFERENCE":
                return interpolation.divided_difference(p.get("x"), p.get("y"), p.get("at"))
            return interpolation.newton(method, p.get("x"), p.get("y"), p.get("at"))
    except (np.linalg.LinAlgError, ArithmeticError, ValueError, TypeError) as exc:     # last-resort safety net
        return failed(method, METHODS[method].label, f"numerical error: {exc}")


EXAMPLES: dict[str, dict[str, Any]] = {
    "JACOBI_LINEAR": {"A": "4 1 2; 3 5 1; 1 1 3", "b": "4 7 3", "x0": "0 0 0", "tolerance": 1e-4, "max_iterations": 100},
    "GAUSS_SEIDEL": {"A": "4 1 2; 3 5 1; 1 1 3", "b": "4 7 3", "x0": "0 0 0", "tolerance": 1e-4, "max_iterations": 100},
    "JACOBI_EIGEN": {"A": "4 1 0; 1 3 1; 0 1 2", "tolerance": 1e-6, "max_iterations": 50},
    "POWER": {"A": "2 1; 1 2", "x0": "1 0", "tolerance": 1e-4, "max_iterations": 100},
    "INVERSE_POWER": {"A": "2 1; 1 2", "x0": "1 0", "shift": 0.0, "tolerance": 1e-4, "max_iterations": 100},
    "NEWTON_FORWARD": {"x": "1 2 3 4", "y": "1 8 27 64", "at": 1.5},
    "NEWTON_BACKWARD": {"x": "1 2 3 4", "y": "1 8 27 64", "at": 3.5},
    "DIVIDED_DIFFERENCE": {"x": "0 1 3", "y": "1 3 2", "at": 2},
}
