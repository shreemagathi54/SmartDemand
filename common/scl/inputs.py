"""Input parsing and validation for the SCL Lab. Every problem raises InputError with a message a
student can act on; lab.run() turns it into a FAILED result (never a crash).

Accepted matrix input: a list of rows, or text with one row per line / rows separated by ';'
and numbers separated by spaces or commas, e.g. "4 1 2; 3 5 1; 1 1 3".
"""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np


MAX_SIZE = 10            # classroom-size problems; keeps step tables readable
MAX_ITER_LIMIT = 10_000
COND_WARN = 1e8          # condition number above which results lose many digits
COND_SINGULAR = 1e12     # treated as numerically singular


class InputError(ValueError):
    pass


def _number(token: Any, where: str) -> float:
    if isinstance(token, bool):
        raise InputError(f"{where}: '{token}' is not a number")
    try:
        v = float(token)
    except (TypeError, ValueError):
        raise InputError(f"{where}: '{token}' is not a number") from None
    if not math.isfinite(v):
        raise InputError(f"{where}: '{token}' is not a finite number")
    return v


def _split_rows(text: str) -> list[list[str]]:
    rows = [r for r in re.split(r"[;\n]", text.strip()) if r.strip()]
    return [[t for t in re.split(r"[,\s]+", r.strip()) if t] for r in rows]


def parse_matrix(value: Any, name: str = "Matrix A", square: bool = True) -> np.ndarray:
    if isinstance(value, str):
        rows = _split_rows(value)
    else:
        try:
            rows = [list(r) for r in value]          # also rejects non-iterables and rows that are plain numbers
        except TypeError:
            raise InputError(f"{name} must be rows of numbers, e.g. \"4 1; 2 5\"") from None
        if any(isinstance(r, (str, bytes)) for r in value):
            raise InputError(f"{name}: each row must be a list of numbers, not text")
    if not rows:
        raise InputError(f"{name} is empty")
    width = len(rows[0])
    if any(len(r) != width for r in rows):
        raise InputError(f"{name}: every row must have the same number of entries "
                         f"(found {', '.join(str(len(r)) for r in rows)})")
    m = np.array([[_number(x, f"{name} row {i + 1}, column {j + 1}") for j, x in enumerate(r)]
                  for i, r in enumerate(rows)], dtype=float)
    if square and m.shape[0] != m.shape[1]:
        raise InputError(f"{name} must be square (n × n); it is {m.shape[0]} × {m.shape[1]}")
    if max(m.shape) > MAX_SIZE:
        raise InputError(f"{name} is larger than {MAX_SIZE} × {MAX_SIZE}; the Lab is for small, explainable examples")
    return m


def parse_vector(value: Any, name: str, length: int | None = None) -> np.ndarray:
    if isinstance(value, str):
        tokens = [t for t in re.split(r"[,;\s]+", value.strip()) if t]
    else:
        try:
            tokens = list(value)
        except TypeError:
            raise InputError(f"{name} must be a list of numbers") from None
    if not tokens:
        raise InputError(f"{name} is empty")
    v = np.array([_number(t, f"{name} entry {i + 1}") for i, t in enumerate(tokens)], dtype=float)
    if length is not None and len(v) != length:
        raise InputError(f"{name} must have {length} entries to match the matrix; it has {len(v)}")
    return v


def is_blank(value: Any) -> bool:
    """True for 'not given' (None or empty text). Safe for arrays/lists, unlike `value in (None, "")`."""
    return value is None or (isinstance(value, str) and not value.strip())


def parse_tolerance(value: Any) -> float:
    tol = _number(value, "Tolerance")
    if not 1e-14 <= tol <= 1:
        raise InputError("Tolerance must be between 1e-14 and 1 (e.g. 0.0001)")
    return tol


def parse_max_iter(value: Any) -> int:
    n = _number(value, "Maximum iterations")
    if n != int(n) or not 1 <= n <= MAX_ITER_LIMIT:
        raise InputError(f"Maximum iterations must be a whole number from 1 to {MAX_ITER_LIMIT}")
    return int(n)


def condition_number(a: np.ndarray) -> float:
    try:
        return float(np.linalg.cond(a))
    except np.linalg.LinAlgError:
        return math.inf


def is_singular(a: np.ndarray) -> bool:
    return not math.isfinite(condition_number(a)) or condition_number(a) > COND_SINGULAR


def diagonal_dominance(a: np.ndarray) -> tuple[bool, list[str]]:
    """Strict row diagonal dominance |a_ii| > Σ_{j≠i} |a_ij| — a SUFFICIENT (not necessary) condition."""
    notes, ok = [], True
    for i in range(a.shape[0]):
        off = float(np.sum(np.abs(a[i])) - abs(a[i, i]))
        if abs(a[i, i]) <= off:
            ok = False
            notes.append(f"row {i + 1}: |{a[i, i]:g}| ≤ {off:g}")
    return ok, notes


def is_symmetric(a: np.ndarray) -> bool:
    scale = max(1.0, float(np.max(np.abs(a))))
    return bool(np.max(np.abs(a - a.T)) <= 1e-10 * scale)
