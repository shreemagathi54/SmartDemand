"""SCL Methods Lab calculation report (Phase 9): inputs, formulas, steps, iteration table, result and
convergence information for ONE calculation, built from the MethodResult the page shows (no recalculation).

The iteration table is exported twice on purpose: rounded as on screen, and with full stored precision,
so an examiner can check a step by hand and also see the digits behind the rounding.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from smartshop import __version__
from smartshop.numerics.lab import METHODS
from smartshop.numerics.result import COMPUTED, MethodResult, format_cell
from smartshop.reporting.model import Report, Section


def _text(v: Any) -> str:
    if isinstance(v, list):
        return "; ".join(" ".join(f"{x:g}" if isinstance(x, (int, float)) else str(x) for x in row)
                         if isinstance(row, list) else (f"{row:g}" if isinstance(row, (int, float)) else str(row))
                         for row in v)
    return f"{v:g}" if isinstance(v, float) else str(v)


def scl_report(result: MethodResult, entered: dict[str, Any] | None = None) -> Report:
    info = METHODS.get(result.method)
    meta = [("Method", result.label), ("Status", result.status), ("Summary", result.summary),
            ("Answer (rounded as shown)", result.display or "— no answer (see status) —"),
            ("Stopping criterion", result.stopping_criterion), ("Stopped because", result.stop_reason),
            ("Iterations / rotations", result.iterations if result.status != COMPUTED else "direct method"),
            ("Decimals shown", result.decimals if result.status != COMPUTED else "6 significant figures"),
            ("Generated (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")), ("App version", __version__),
            ("Note", "Learning tool: this calculation does not use or change any shop data.")]
    if info:
        meta += [("Converges when", info.converges_when), ("Limitations", info.limitations)]
    inputs = [[k, _text(v)] for k, v in (result.inputs or {}).items()]
    if not inputs and entered:                       # FAILED before parsing: show what was typed
        inputs = [[k, str(v)] for k, v in entered.items()]
    steps = [[i, s.title, s.formula, s.substitution, s.result] for i, s in enumerate(result.steps, start=1)]
    sections = [Section("Inputs", ["Input", "Value"], inputs),
                Section("Steps", ["Step", "Title", "Formula", "Substituted values", "Result"], steps),
                Section("Warnings", ["Warning"], [[w] for w in result.warnings])]
    if result.table:
        rounded = [[format_cell(result, c, v) for c, v in zip(result.table_columns, row)] for row in result.table]
        sections.append(Section("Table (as shown)", list(result.table_columns), rounded))
        sections.append(Section("Table (full precision)", list(result.table_columns),
                                [list(row) for row in result.table],
                                notes=["Stored values before rounding; the answer is rounded to the precision the "
                                       "stopping tolerance supports (docs/SCL_METHODS_LAB.md §3). Excel keeps about 15 "
                                       "significant digits; the CSV download keeps every stored digit."]))
    if result.value is not None:
        sections.append(Section("Answer (full precision)", ["Quantity", "Value"], _answer_rows(result.value)))
    return Report(f"scl_{result.method.lower()}", f"SCL Methods Lab — {result.label}", meta, sections)


def _answer_rows(value: Any) -> list[list[Any]]:
    if isinstance(value, dict):
        rows = []
        for k, v in value.items():
            if isinstance(v, list) and v and isinstance(v[0], list):       # e.g. eigenvectors: one row per component
                rows += [[f"{k} {i + 1}[{j + 1}]", x] for i, vec in enumerate(v) for j, x in enumerate(vec)]
            elif isinstance(v, list):
                rows += [[f"{k}[{i + 1}]", x] for i, x in enumerate(v)]
            else:
                rows.append([k, v])
        return rows
    if isinstance(value, list):
        return [[f"x{i + 1}", x] for i, x in enumerate(value)]
    return [["P(x)", value]]
