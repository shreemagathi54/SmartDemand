"""Turn a Report into files: one Excel workbook (About sheet + one sheet per section) or one CSV per section.

Text cells are protected against spreadsheet formula injection (io.tabular.safe_cell). Money columns —
headers ending in '(₹)' — get a two-decimal number format in Excel.
"""

from __future__ import annotations

import io
import re
from smartshop.io import tabular
from smartshop.reporting.model import Report, Section

_SHEET_BAD = re.compile(r"[\[\]:*?/\\]")


def _sheet_name(title: str, used: set[str]) -> str:
    base = _SHEET_BAD.sub(" ", title)[:31].strip() or "Sheet"
    name, n = base, 2
    while name.lower() in used:
        suffix = f" ({n})"
        name, n = base[:31 - len(suffix)] + suffix, n + 1
    used.add(name.lower())
    return name


def _cell(v):
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return tabular.safe_cell(v)


def to_xlsx(report: Report) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    about = wb.active
    about.title = "About"
    about.append([report.title])
    about["A1"].font = Font(bold=True, size=14)
    about.append([])
    for k, v in report.meta:
        about.append([k, _cell(v)])
    if report.definitions:
        about.append([])
        about.append(["What the columns mean"])
        about.cell(about.max_row, 1).font = Font(bold=True)
        for d in report.definitions:
            about.append([_cell(d)])
    about.append([])
    about.append(["Sheets"])
    about.cell(about.max_row, 1).font = Font(bold=True)
    for s in report.sections:
        about.append([s.title, f"{len(s.rows)} row(s)"])
    about.column_dimensions["A"].width = 34
    about.column_dimensions["B"].width = 70

    used = {"about"}
    for s in report.sections:
        ws = wb.create_sheet(_sheet_name(s.title, used))
        ws.append(s.headers)
        for c in ws[1]:
            c.font = Font(bold=True)
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for row in s.rows:
            ws.append([_cell(v) for v in row])
        for j, h in enumerate(s.headers, start=1):
            letter = ws.cell(1, j).column_letter
            if h.endswith("(₹)"):
                for (cell,) in ws.iter_rows(min_row=2, min_col=j, max_col=j):
                    cell.number_format = "#,##0.00"
            width = max([len(str(h))] + [len(str(r[j - 1])) for r in s.rows[:200] if r[j - 1] is not None])
            ws.column_dimensions[letter].width = min(max(10, width + 2), 60)
        ws.freeze_panes = "A2"
        if s.notes:
            ws.append([])
            for n in s.notes:
                ws.append([_cell(n)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_csv(section: Section) -> bytes:
    """One table as CSV (UTF-8 with BOM for Excel). Decimal money is written exactly, e.g. 1290.24."""
    # Decimal stays a number (str(Decimal('1290.24')) == '1290.24'); only text is formula-protected, so a
    # negative amount is never turned into "'-5.00".
    rows = [[("Yes" if v is True else "No" if v is False else v) for v in r] for r in section.rows]
    return tabular.write_csv(section.headers, rows)


def file_stem(report: Report) -> str:
    return re.sub(r"[^a-z0-9]+", "_", report.key.lower()).strip("_")
