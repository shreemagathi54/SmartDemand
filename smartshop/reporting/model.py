"""Report data model (Phase 9): a report is metadata plus titled tables. No calculations live here.

Money is carried as Decimal rupees with exactly two decimals (converted once from integer paise), so
CSV text and Excel numbers show the same value as the database without float rounding.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

PAISE = Decimal(100)
TWO_PLACES = Decimal("0.01")


def rupees(paise: int | None) -> Decimal | None:
    """Integer paise -> Decimal rupees with 2 decimals (exact)."""
    return None if paise is None else (Decimal(int(paise)) / PAISE).quantize(TWO_PLACES)


def percent_bp(bp: int | None) -> Decimal | None:
    """Basis points -> percent with 2 decimals (1800 -> 18.00)."""
    return None if bp is None else (Decimal(int(bp)) / PAISE).quantize(TWO_PLACES)


@dataclass
class Section:
    title: str
    headers: list[str]
    rows: list[list[Any]]
    notes: list[str] = field(default_factory=list)

    def column(self, header: str) -> list[Any]:
        i = self.headers.index(header)
        return [r[i] for r in self.rows]

    def records(self) -> list[dict[str, Any]]:
        return [dict(zip(self.headers, r)) for r in self.rows]


@dataclass
class Report:
    key: str
    title: str
    meta: list[tuple[str, Any]]                      # shown on the "About" sheet
    sections: list[Section]
    definitions: list[str] = field(default_factory=list)

    def section(self, title: str) -> Section:
        return next(s for s in self.sections if s.title == title)
