"""Read and write tabular files (CSV, Excel .xlsx) WITHOUT interpreting the values.

Stage 1 of the import pipeline (raw input): every row keeps its spreadsheet row number and
its cell values exactly as found (text from CSV; text/number/date from Excel). Meaning is
assigned later by the import service.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Any

from smartshop.core.errors import ValidationError

MAX_FILE_BYTES = 5 * 1024 * 1024   # 5 MB: far more than a shop's yearly sales file
MAX_DATA_ROWS = 50_000
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True)
class RawRow:
    row_number: int               # as the user sees it in Excel / a text editor (header = row 1 usually)
    values: dict[str, Any]        # original header text -> original cell value


@dataclass(frozen=True)
class RawTable:
    headers: list[str]
    rows: list[RawRow]
    blank_rows_skipped: int
    file_type: str                # "csv" or "xlsx"
    sheet_name: str = ""          # xlsx: the sheet that was read
    other_sheets: tuple[str, ...] = ()   # xlsx: sheets that were NOT read (shown in "column not found" help)


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):   # Excel on Windows often saves CSV as cp1252
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValidationError("File", "could not read the text encoding; save the file as 'CSV UTF-8' from Excel")


def _build(header_cells: list[Any], header_row_no: int, body: list[tuple[int, list[Any]]], file_type: str) -> RawTable:
    headers = [str(h).strip() if not _is_blank(h) else "" for h in header_cells]
    while headers and headers[-1] == "":
        headers.pop()
    if not any(headers):
        raise ValidationError("File", "the first non-empty row must contain column names")
    named = [h for h in headers if h]
    dupes = sorted({h for h in named if [x.casefold() for x in named].count(h.casefold()) > 1})
    if dupes:
        raise ValidationError("File", f"column names appear more than once: {', '.join(dupes)}")
    rows, blanks = [], 0
    for row_no, cells in body:
        if all(_is_blank(c) for c in cells):
            blanks += 1
            continue
        values = {h: (cells[i] if i < len(cells) else None) for i, h in enumerate(headers) if h}
        extra = [c for c in cells[len(headers):] if not _is_blank(c)]
        if extra:
            values["__extra__"] = extra
        rows.append(RawRow(row_no, values))
        if len(rows) > MAX_DATA_ROWS:
            raise ValidationError("File", f"more than {MAX_DATA_ROWS:,} rows; split the file into smaller parts")
    _ = header_row_no
    return RawTable(headers, rows, blanks, file_type)


def read_csv(data: bytes) -> RawTable:
    if len(data) > MAX_FILE_BYTES:
        raise ValidationError("File", f"larger than {MAX_FILE_BYTES // (1024 * 1024)} MB")
    text = _decode(data)
    if not text.strip():
        raise ValidationError("File", "the file is empty")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    lines = list(csv.reader(io.StringIO(text), dialect))
    numbered = [(i + 1, row) for i, row in enumerate(lines)]
    start = next((k for k, (_, row) in enumerate(numbered) if not all(_is_blank(c) for c in row)), None)
    if start is None:
        raise ValidationError("File", "the file is empty")
    header_no, header = numbered[start]
    return _build(header, header_no, numbered[start + 1:], "csv")


def read_xlsx(data: bytes, sheet: str | None = None) -> RawTable:
    if len(data) > MAX_FILE_BYTES:
        raise ValidationError("File", f"larger than {MAX_FILE_BYTES // (1024 * 1024)} MB")
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl raises several unrelated types for bad files
        raise ValidationError("File", f"not a readable Excel .xlsx file ({type(exc).__name__})") from None
    try:
        if sheet is not None and sheet not in wb.sheetnames:
            raise ValidationError("Sheet", f"'{sheet}' not found; sheets are: {', '.join(wb.sheetnames)}")
        ws = wb[sheet] if sheet else wb.worksheets[0]
        others = tuple(n for n in wb.sheetnames if n != ws.title)
        numbered = [(i + 1, list(r)) for i, r in enumerate(ws.iter_rows(values_only=True))]
    finally:
        wb.close()
    start = next((k for k, (_, row) in enumerate(numbered) if not all(_is_blank(c) for c in row)), None)
    if start is None:
        raise ValidationError("File", f"the sheet '{ws.title}' is empty"
                              + (f"; only the first sheet is read (this workbook also has: "
                                 f"{', '.join(repr(n) for n in others)})" if others and sheet is None else ""))
    header_no, header = numbered[start]
    return replace(_build(header, header_no, numbered[start + 1:], "xlsx"), sheet_name=ws.title, other_sheets=others)


def read_table(file_name: str, data: bytes) -> RawTable:
    name = file_name.lower()
    if name.endswith(".csv") or name.endswith(".txt"):
        return read_csv(data)
    if name.endswith(".xlsx") or name.endswith(".xlsm"):
        return read_xlsx(data)
    if name.endswith(".xls"):
        raise ValidationError("File", "old .xls format is not supported; in Excel use Save As → .xlsx or CSV UTF-8")
    raise ValidationError("File", "unsupported file type; use .csv or .xlsx")


# ---------------------------------------------------------------- writing
def safe_cell(value: Any) -> Any:
    """Neutralise spreadsheet formula injection in exported text ('=HYPERLINK(...)' etc.)."""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def write_csv(headers: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow(["" if v is None else (v.isoformat() if isinstance(v, (date, datetime)) else safe_cell(v))
                         for v in row])
    return buf.getvalue().encode("utf-8-sig")   # BOM so Excel opens Tamil/₹ text correctly


def write_xlsx(headers: list[str], rows: list[list[Any]], sheet_name: str = "Data") -> bytes:
    from openpyxl import Workbook
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title=sheet_name[:31])
    ws.append(headers)
    for row in rows:
        ws.append([safe_cell(v) for v in row])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
