"""Common result structure for every SCL Lab method (data only; layout belongs to the UI).

Quick Mode shows: inputs, value, summary, status, warnings.
Guided Mode adds: steps (formula -> substitution -> result), the iteration/difference table,
the stopping criterion and the stop reason.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


CONVERGED = "CONVERGED"          # iterative method met its stopping criterion
NOT_CONVERGED = "NOT_CONVERGED"  # reached the maximum number of iterations
DIVERGED = "DIVERGED"            # changes grew without bound
FAILED = "FAILED"                # could not run (invalid input, singular matrix, …)
COMPUTED = "COMPUTED"            # direct (non-iterative) method finished


@dataclass(frozen=True)
class Step:
    title: str
    formula: str = ""
    substitution: str = ""
    result: str = ""


@dataclass
class MethodResult:
    method: str
    label: str
    status: str
    summary: str
    value: Any = None                         # numbers (vector / eigenpair / interpolated value) or None
    display: str = ""                         # value rounded to defensible precision
    inputs: dict[str, Any] = field(default_factory=dict)
    steps: list[Step] = field(default_factory=list)
    table_columns: list[str] = field(default_factory=list)
    table: list[list[Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stopping_criterion: str = ""
    stop_reason: str = ""
    iterations: int = 0
    decimals: int = 6                         # digits shown for the result

    @property
    def ok(self) -> bool:
        return self.status in (CONVERGED, COMPUTED)


def failed(method: str, label: str, message: str, inputs: dict[str, Any] | None = None,
           warnings: list[str] | None = None) -> MethodResult:
    return MethodResult(method, label, FAILED, f"Not computed: {message}", inputs=inputs or {},
                        warnings=warnings or [], stop_reason=message)


def decimals_for_tolerance(tol: float) -> int:
    """Digits justified by a stopping tolerance: 1e-4 -> 4 decimals (no false precision)."""
    return max(0, min(12, math.ceil(-math.log10(tol)) if tol > 0 else 6))


def fmt(x: float, decimals: int = 6) -> str:
    """Fixed decimals, no '-0.0000'."""
    if x is None or not math.isfinite(x):
        return str(x)
    s = f"{x:.{decimals}f}"
    return s[1:] if s.startswith("-") and float(s) == 0 else s


def fmt_sig(x: float, sig: int = 6) -> str:
    """Significant figures (for interpolation, whose accuracy depends on the data, not a tolerance)."""
    if x is None or not math.isfinite(x):
        return str(x)
    if x == 0:
        return "0"
    s = f"{x:.{sig}g}"
    return s


def fmt_vec(v, decimals: int = 6) -> str:
    return "(" + ", ".join(fmt(float(a), decimals) for a in v) + ")"


def format_cell(result: MethodResult, column: str, value: Any) -> str:
    """One table cell as text, used by both the page and the generated docs (one rounding policy).

    Iterative tables show 2 more decimals than the answer so small changes stay visible; change and
    off-diagonal columns use scientific notation; interpolation tables use significant figures."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if column in ("k", "rotation"):
        return str(int(value))
    v = float(value)
    if not math.isfinite(v):
        return str(v)
    if "change" in column or "off-diagonal" in column:
        return f"{v:.2e}"
    if result.status == COMPUTED or column == "a_pq zeroed":
        return fmt_sig(v)
    return fmt(v, min(12, result.decimals + 2))
