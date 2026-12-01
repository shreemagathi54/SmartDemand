"""The numerical methods applied to shop data. Pure functions: no Streamlit, no SQLite.

Where each method is used in the app:

| method                         | used for                                                       | page        |
|--------------------------------|----------------------------------------------------------------|-------------|
| Newton forward / backward      | estimate a single missing month from an equally spaced stencil | Predictions |
| Newton divided differences     | estimate missing months when the known months are unevenly spaced | Predictions |
| Gauss-Seidel                   | solve the least-squares normal equations of the TREND method   | Predictions |
| Jacobi iterative               | independent cross-check of that solution                       | Predictions |
| Power / Inverse power          | largest / smallest eigenvalue of XᵀX -> condition number        | Predictions |
| Jacobi rotation                | all eigenpairs of the item sales correlation matrix            | Dashboard   |
| Power                          | dominant eigenpair of that matrix (cross-check, shared pattern) | Dashboard   |

Interpolation only ever estimates months BETWEEN recorded months; it is never used to predict the
future (extrapolation is unreliable) — forecasting stays with the tested methods in forecasting.methods.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from common.scl import eigen_jacobi, interpolation, linear_iterative, power_methods
from common.scl.result import CONVERGED, MethodResult


MAX_GAP = 3              # longer runs of missing months are not interpolated (too little evidence)
NEIGHBOURS = 2           # recorded months used on each side of a gap (degree <= 3: no wild oscillation)
SOLVE_TOL = 1e-12        # normal equations: well below the 4 decimals stored with a forecast
SOLVE_MAX_ITER = 2000
TREND_DECIMALS = 9      # digits of a and b justified by SOLVE_TOL
EIGEN_TOL = 1e-8


# ---------------------------------------------------------------- interpolation of missing months
@dataclass(frozen=True)
class GapEstimate:
    month_index: int                # position in the full month span
    value: float                    # estimate, never below 0
    method: str                     # NEWTON_FORWARD / NEWTON_BACKWARD / DIVIDED_DIFFERENCE
    x: list[float]                  # month positions used
    y: list[float]                  # their recorded sales
    raw_value: float                # polynomial value before clipping at 0
    table_columns: list[str] = field(default_factory=list)
    table: list[list[Any]] = field(default_factory=list)


def _equal_stencil(index: int, known: dict[int, float]) -> list[int] | None:
    """Single missing month with recorded months at ±1 and ±3: equally spaced (h = 2), centred on the gap."""
    pts = [index - 3, index - 1, index + 1, index + 3]
    if all(p in known for p in pts):
        return pts
    if index - 1 in known and index + 1 in known:
        return [index - 1, index + 1]
    return None


def _nearest(index: int, known: dict[int, float]) -> list[int]:
    left = sorted((k for k in known if k < index), reverse=True)[:NEIGHBOURS]
    right = sorted(k for k in known if k > index)[:NEIGHBOURS]
    return sorted(left + right)


def interpolate_gaps(values: list[float | None]) -> dict[int, GapEstimate]:
    """Estimate each missing value (None) that lies BETWEEN recorded values and belongs to a run of at
    most MAX_GAP missing months. Missing values at either end are left alone (that would be extrapolation).

    Choice of formula (all give the unique polynomial through the chosen points):
      * one missing month with an equally spaced stencil (±1, ±3 or ±1) -> Newton forward if the month is
        in the first half of the series, Newton backward otherwise (the textbook rule);
      * otherwise the known months are unevenly spaced -> Newton divided differences.
    """
    known = {i: float(v) for i, v in enumerate(values) if v is not None}
    out: dict[int, GapEstimate] = {}
    if len(known) < 2:
        return out
    first, last = min(known), max(known)
    i = first
    while i <= last:
        if i in known:
            i += 1
            continue
        run_end = i
        while run_end + 1 <= last and run_end + 1 not in known:
            run_end += 1
        if run_end - i + 1 <= MAX_GAP:
            for m in range(i, run_end + 1):
                est = _estimate(m, known, len(values))
                if est is not None:
                    out[m] = est
        i = run_end + 1
    return out


def _estimate(index: int, known: dict[int, float], n: int) -> GapEstimate | None:
    stencil = _equal_stencil(index, known)
    if stencil is not None:
        method = "NEWTON_FORWARD" if index < n / 2 else "NEWTON_BACKWARD"
        xs = stencil
        r = interpolation.newton(method, [float(x) for x in xs], [known[x] for x in xs], float(index))
    else:
        xs = _nearest(index, known)
        method = "DIVIDED_DIFFERENCE"
        r = interpolation.divided_difference([float(x) for x in xs], [known[x] for x in xs], float(index))
    if not r.ok:
        return None
    raw = float(r.value)
    return GapEstimate(index, max(0.0, raw), method, [float(x) for x in xs], [known[x] for x in xs], raw,
                       r.table_columns, [[float(c) if c is not None else None for c in row] for row in r.table])


# ---------------------------------------------------------------- least-squares trend
def trend_normal_equations(y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """y ≈ a + b·t, t = 0..n−1. Least squares gives (XᵀX)[a, b]ᵀ = Xᵀy:
         [ n    Σt  ] [a]   [ Σy  ]
         [ Σt   Σt² ] [b] = [ Σty ]"""
    t = np.arange(len(y), dtype=float)
    a = np.array([[len(y), t.sum()], [t.sum(), (t * t).sum()]])
    b = np.array([float(np.sum(y)), float(np.sum(t * y))])
    return a, b


def solve_trend(y: np.ndarray) -> tuple[float, float, int]:
    """(intercept, slope, iterations) by Gauss-Seidel. XᵀX is symmetric positive-definite (t values
    distinct), so Gauss-Seidel converges for every start vector. Raises ArithmeticError if it does not
    (cannot happen for n >= 2; checked anyway)."""
    a, b = trend_normal_equations(y)
    x, k, status = linear_iterative.iterate("GAUSS_SEIDEL", a, b, SOLVE_TOL, SOLVE_MAX_ITER)
    if status != CONVERGED:
        raise ArithmeticError(f"Gauss-Seidel did not converge on the trend equations ({status} after {k} iterations)")
    # error ≲ ρ/(1−ρ)·tol ≈ 3e-12 (ρ(T) ≤ 0.75 for these matrices): 9 decimals are exact, more would be noise
    return round(float(x[0]), TREND_DECIMALS), round(float(x[1]), TREND_DECIMALS), k


@dataclass(frozen=True)
class TrendWorking:
    matrix: list[list[float]]
    rhs: list[float]
    gauss_seidel: MethodResult
    jacobi: MethodResult
    largest: MethodResult           # power method on XᵀX
    smallest: MethodResult          # inverse power method (σ = 0) on XᵀX
    condition: float | None         # λ_max / λ_min (XᵀX is SPD, so this is its 2-norm condition number)
    rho_gauss_seidel: float         # spectral radius of each iteration matrix: < 1 ⇔ convergence;
    rho_jacobi: float               # for this 2 × 2 system ρ_GS = ρ_J², so Gauss-Seidel needs about half the steps


def trend_working(y: np.ndarray) -> TrendWorking:
    """Everything the Predictions page shows about how the TREND line was computed and checked."""
    a, b = trend_normal_equations(np.asarray(y, dtype=float))
    gs = linear_iterative.solve("GAUSS_SEIDEL", a.tolist(), b.tolist(), None, SOLVE_TOL, SOLVE_MAX_ITER)
    jac = linear_iterative.solve("JACOBI_LINEAR", a.tolist(), b.tolist(), None, SOLVE_TOL, SOLVE_MAX_ITER)
    big = power_methods.solve("POWER", a.tolist(), None, EIGEN_TOL, 500)
    small = power_methods.solve("INVERSE_POWER", a.tolist(), None, EIGEN_TOL, 500, 0.0)
    cond = None
    if big.ok and small.ok and small.value["eigenvalue"] > 0:
        cond = big.value["eigenvalue"] / small.value["eigenvalue"]
    rho_gs = linear_iterative.spectral_radius(linear_iterative.iteration_matrix(a, "GAUSS_SEIDEL"))
    rho_j = linear_iterative.spectral_radius(linear_iterative.iteration_matrix(a, "JACOBI_LINEAR"))
    return TrendWorking(a.tolist(), b.tolist(), gs, jac, big, small, cond, rho_gs, rho_j)


# ---------------------------------------------------------------- items that sell together
MAX_ITEMS = 8            # eigen methods are for small, explainable matrices (numerics.inputs.MAX_SIZE = 10)
MIN_MONTHS = 6


@dataclass(frozen=True)
class CoMovement:
    labels: list[str]
    months: list[str]
    correlation: list[list[float]]
    eigenvalues: list[float]                 # Jacobi rotation, largest first
    eigenvectors: list[list[float]]          # one per eigenvalue
    shared_share: float                      # λ1 / k: share of all variation that is one shop-wide pattern
    jacobi: MethodResult
    power: MethodResult


def co_movement(series: dict[str, list[float]], months: list[str]) -> CoMovement | None:
    """Correlation matrix of monthly sales (items × items) and its eigen-decomposition.

    λ1 / k is the share of the month-to-month variation that one shared pattern explains (k items);
    the first eigenvector says how strongly each item follows it; the second splits items into two
    groups that tend to move in opposite directions. Items with no variation are left out (their
    correlation is undefined). Returns None if fewer than 2 items or MIN_MONTHS months remain."""
    usable = {k: np.asarray(v, dtype=float) for k, v in series.items() if len(v) == len(months) and np.std(v) > 0}
    k_max = min(MAX_ITEMS, len(months) - 2)
    labels = sorted(usable, key=lambda k: (-float(np.sum(usable[k])), k))[:k_max]
    if len(labels) < 2 or len(months) < MIN_MONTHS:
        return None
    data = np.vstack([usable[k] for k in labels])
    corr = np.corrcoef(data)
    corr = (corr + corr.T) / 2
    jac = eigen_jacobi.solve(corr.tolist(), EIGEN_TOL, 500)
    pw = power_methods.solve("POWER", corr.tolist(), None, 1e-6, 1000)
    if not jac.ok:
        return None
    values = jac.value["eigenvalues"]
    return CoMovement(labels, months, corr.tolist(), values, jac.value["eigenvectors"], values[0] / len(labels),
                      jac, pw)
