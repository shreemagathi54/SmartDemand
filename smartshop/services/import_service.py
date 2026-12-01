"""Sales import: raw file -> validated rows + issues (preview) -> saved records (commit).

Stage 1  RawTable      smartshop.io.tabular: cells exactly as found, with spreadsheet row numbers.
Stage 2  ImportPreview this module: every row checked; ERRORs block saving, WARNINGs need consent.
Stage 3  commit        re-validates against the database inside ONE transaction, then writes the
                       batch record, the rows (with file row numbers) and an audit event. Any failure
                       rolls everything back. Nothing is ever partially imported (D-037).
Duplicate-file policy: the SHA-256 of the file content is stored per import kind; importing the
same content again (even renamed) is refused.
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from smartshop.core import validation as v
from smartshop.core.errors import SmartShopError, ValidationError
from smartshop.db.connection import transaction
from smartshop.db.repositories import audit
from smartshop.db.repositories import catalogue as cat_repo
from smartshop.db.repositories import sales as repo
from smartshop.io import tabular
from smartshop.io.parsing import (month_label, parse_date, parse_month, parse_optional_price_paise,
                                  parse_quantity)
from smartshop.services import sales_service as sales

TX, MT = "SALES_TRANSACTIONS", "MONTHLY_TOTALS"
ERROR, WARNING = "ERROR", "WARNING"


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    required: bool
    aliases: tuple[str, ...]


FIELDS: dict[str, tuple[FieldSpec, ...]] = {
    TX: (FieldSpec("sku", "SKU", True, ("sku", "item code", "code", "product code", "item")),
         FieldSpec("date", "Sale date", True, ("date", "sale date", "sale_date", "bill date", "invoice date")),
         FieldSpec("quantity", "Quantity", True, ("quantity", "qty", "units", "quantity sold", "qty sold")),
         FieldSpec("unit_price", "Unit price (₹, optional)", False, ("unit price", "unit_price", "price", "rate", "selling price"))),
    MT: (FieldSpec("sku", "SKU", True, ("sku", "item code", "code", "product code", "item")),
         FieldSpec("month", "Month", True, ("month", "sales month", "period", "month_year")),
         FieldSpec("quantity", "Quantity", True, ("quantity", "qty", "units", "total", "quantity sold", "monthly quantity"))),
}
KIND_LABELS = {TX: "Dated sales (one row per sale)", MT: "Monthly totals (one row per item per month)"}


@dataclass(frozen=True)
class RowIssue:
    row_number: int | None      # None = about the whole file
    column: str
    severity: str
    message: str
    value: str = ""


@dataclass(frozen=True)
class ValidatedRow:
    row_number: int
    variant_id: int
    sku: str
    period: str                 # sale date (YYYY-MM-DD) or month (YYYY-MM)
    quantity: int
    unit_price_paise: int | None = None
    replaces_quantity: int | None = None   # monthly totals only: existing value being replaced


@dataclass
class ImportPreview:
    kind: str
    file_name: str
    file_sha256: str
    column_map: dict[str, str | None]
    headers: list[str] = field(default_factory=list)
    rows: list[ValidatedRow] = field(default_factory=list)
    issues: list[RowIssue] = field(default_factory=list)
    data_rows: int = 0
    blank_rows_skipped: int = 0

    @property
    def errors(self) -> list[RowIssue]:
        return [i for i in self.issues if i.severity == ERROR]

    @property
    def warnings(self) -> list[RowIssue]:
        return [i for i in self.issues if i.severity == WARNING]

    @property
    def can_commit(self) -> bool:
        return not self.errors and bool(self.rows)

    @property
    def total_quantity(self) -> int:
        return sum(r.quantity for r in self.rows)


@dataclass(frozen=True)
class ImportResult:
    batch_id: int
    inserted: int
    replaced: int
    warnings_accepted: int


class ImportBlockedError(SmartShopError):
    def __init__(self, message: str, preview: ImportPreview):
        super().__init__(message)
        self.preview = preview


# ---------------------------------------------------------------- column mapping
def suggest_column_map(kind: str, headers: list[str]) -> dict[str, str | None]:
    folded = {h.strip().casefold(): h for h in headers}
    return {f.name: next((folded[a] for a in f.aliases if a in folded), None) for f in FIELDS[kind]}


def column_guidance(kind: str) -> str:
    parts = [f"{f.label}{' (required)' if f.required else ''}: accepted names " +
             ", ".join(f"'{a}'" for a in f.aliases[:4]) for f in FIELDS[kind]]
    return "; ".join(parts)


def _check_map(kind: str, headers: list[str], cmap: dict[str, str | None]) -> list[RowIssue]:
    issues = []
    for f in FIELDS[kind]:
        col = cmap.get(f.name)
        if col is None:
            if f.required:
                issues.append(RowIssue(None, f.label, ERROR, f"required column not found. Accepted names: "
                                       + ", ".join(f"'{a}'" for a in f.aliases[:5]) + ". Rename the column or choose it in the mapping."))
        elif col not in headers:
            issues.append(RowIssue(None, f.label, ERROR, f"mapped to '{col}', which is not a column in this file"))
    used = [c for c in cmap.values() if c]
    for c in sorted({c for c in used if used.count(c) > 1}):
        issues.append(RowIssue(None, c, ERROR, "the same column is mapped to more than one field"))
    return issues


# ---------------------------------------------------------------- preview (validation)
def preview_import(conn: sqlite3.Connection, kind: str, file_name: str, data: bytes,
                   column_map: dict[str, str | None] | None = None, replace_existing_totals: bool = False,
                   today: date | None = None) -> ImportPreview:
    if kind not in FIELDS:
        raise ValidationError("Import type", f"must be one of {', '.join(FIELDS)}")
    today = today or date.today()
    sha = hashlib.sha256(data).hexdigest()
    pv = ImportPreview(kind, file_name, sha, {})
    try:
        table = tabular.read_table(file_name, data)
    except ValidationError as exc:
        pv.issues.append(RowIssue(None, exc.field, ERROR, exc.message))
        return pv
    pv.headers, pv.data_rows, pv.blank_rows_skipped = table.headers, len(table.rows), table.blank_rows_skipped
    pv.column_map = dict(column_map) if column_map else suggest_column_map(kind, table.headers)
    map_issues = _check_map(kind, table.headers, pv.column_map)
    if table.other_sheets and any("required column not found" in i.message for i in map_issues):
        map_issues.append(RowIssue(None, "Sheet", ERROR,
                                   f"only the first sheet ('{table.sheet_name}') is read. This workbook also has: "
                                   + ", ".join(f"'{n}'" for n in table.other_sheets)
                                   + ". Move the sales table to the first sheet, or save that sheet as CSV."))
    pv.issues += map_issues
    prior = repo.find_batch(conn, sha, kind)
    if prior:
        pv.issues.append(RowIssue(None, "File", ERROR,
                                  f"this exact file content was already imported on {prior['created_at'][:10]} "
                                  f"(import #{prior['id']}, '{prior['file_name']}'). Duplicate imports are refused."))
    if pv.errors:
        return pv
    if not table.rows:
        pv.issues.append(RowIssue(None, "File", ERROR, "the file has column names but no data rows"))
        return pv

    variants = cat_repo.variants_by_sku(conn)
    seen: dict[tuple, int] = {}
    for raw in table.rows:
        row_issues: list[RowIssue] = []
        get = lambda name: raw.values.get(pv.column_map.get(name)) if pv.column_map.get(name) else None  # noqa: E731

        def bad(col: str, msg: str, value: Any = None, severity: str = ERROR) -> None:
            row_issues.append(RowIssue(raw.row_number, col, severity, msg, "" if value is None else str(value)))

        if "__extra__" in raw.values:
            bad("(extra cells)", "values found to the right of the last named column were ignored",
                raw.values["__extra__"], WARNING)
        sku_raw = get("sku")
        variant = None
        try:
            sku = v.sku("SKU", sku_raw)
            variant = variants.get(sku)
            if variant is None:
                bad("SKU", f"'{sku}' is not in the catalogue; add the variant first (Shop Settings) or fix the code", sku_raw)
            elif variant["status"] != "ACTIVE":
                bad("SKU", f"{sku} is {variant['status'].lower()}; its sales will still be recorded", sku_raw, WARNING)
        except ValidationError as exc:
            bad("SKU", exc.message, sku_raw)

        qty = period = price = None
        try:
            qty = parse_quantity(get("quantity"), allow_zero=(kind == MT))
        except ValueError as exc:
            bad("Quantity", str(exc), get("quantity"))
        if kind == TX:
            try:
                d = parse_date(get("date"))
                if d > today:
                    bad("Sale date", f"{d.isoformat()} is in the future", get("date"))
                else:
                    period = d.isoformat()
            except ValueError as exc:
                bad("Sale date", str(exc), get("date"))
            try:
                price = parse_optional_price_paise(get("unit_price"))
            except ValueError as exc:
                bad("Unit price", str(exc), get("unit_price"))
        else:
            try:
                m = parse_month(get("month"))
                current = f"{today.year:04d}-{today.month:02d}"
                if m > current:
                    bad("Month", f"{month_label(m)} is in the future", get("month"))
                else:
                    period = m
                    if m == current:
                        bad("Month", f"{month_label(m)} is not finished yet; its total may be incomplete",
                            get("month"), WARNING)
            except ValueError as exc:
                bad("Month", str(exc), get("month"))

        if variant is not None and period is not None and qty is not None and not any(i.severity == ERROR for i in row_issues):
            replaces = None
            key = (variant["id"], period) if kind == MT else (variant["id"], period, qty)
            if key in seen:
                if kind == MT:
                    bad("Month", f"{variant['sku']} {month_label(period)} also appears on row {seen[key]}; "
                                 "a month can have only one total", get("month"))
                else:
                    bad("Row", f"identical to row {seen[key]} (same SKU, date and quantity) — check it is not a "
                               "repeated line", None, WARNING)
            seen.setdefault(key, raw.row_number)
            state = sales.month_state(conn, variant["id"], period[:7])
            if kind == TX:
                if state.source == sales.MONTHLY_TOTAL:
                    bad("Sale date", sales.describe_conflict(variant["sku"], state), get("date"))
                elif repo.count_identical_active(conn, variant["id"], period, qty):
                    bad("Row", "an identical sale is already saved (same SKU, date and quantity) — possible repeat",
                        None, WARNING)
            else:
                if state.source == sales.TRANSACTIONS:
                    bad("Month", sales.describe_conflict(variant["sku"], state), get("month"))
                elif state.source == sales.MONTHLY_TOTAL:
                    if replace_existing_totals:
                        replaces = state.quantity
                        if state.quantity != qty:
                            bad("Quantity", f"will REPLACE the saved total {state.quantity} with {qty}", qty, WARNING)
                    else:
                        bad("Month", f"{variant['sku']} {month_label(period)} already has a saved total of "
                                     f"{state.quantity}. Choose 'replace existing monthly totals' to overwrite it, "
                                     "or remove this row.", get("month"))
            if not any(i.severity == ERROR for i in row_issues):
                pv.rows.append(ValidatedRow(raw.row_number, variant["id"], variant["sku"], period, qty, price, replaces))
        pv.issues += row_issues
    return pv


# ---------------------------------------------------------------- commit (save)
def commit_import(conn, kind: str, file_name: str, data: bytes, column_map: dict[str, str | None] | None = None,
                  replace_existing_totals: bool = False, accept_warnings: bool = False,
                  today: date | None = None) -> ImportResult:
    name = v.text("File name", file_name, max_len=200)
    with transaction(conn):
        pv = preview_import(conn, kind, name, data, column_map, replace_existing_totals, today)  # re-check now
        if not pv.can_commit:
            raise ImportBlockedError(f"Import not saved: {len(pv.errors)} error(s). Nothing was changed.", pv)
        if pv.warnings and not accept_warnings:
            raise ImportBlockedError(f"Import not saved: {len(pv.warnings)} warning(s) need confirmation.", pv)
        batch = repo.insert_batch(conn, kind, name, pv.file_sha256, len(pv.rows), 0)
        replaced = 0
        for r in pv.rows:
            if kind == TX:
                repo.insert_transaction(conn, r.variant_id, r.period, r.quantity, r.unit_price_paise,
                                        import_batch_id=batch, source_row=r.row_number)
            elif r.replaces_quantity is not None:
                existing = repo.get_total(conn, r.variant_id, r.period)
                repo.update_total(conn, existing["id"], r.quantity, batch, r.row_number)
                audit.record(conn, "monthly_sales_total", existing["id"], "REPLACE_BY_IMPORT",
                             {"quantity": existing["quantity"], "import_batch_id": existing["import_batch_id"]},
                             {"quantity": r.quantity, "import_batch_id": batch, "source_row": r.row_number})
                replaced += 1
            else:
                repo.insert_total(conn, r.variant_id, r.period, r.quantity, import_batch_id=batch,
                                  source_row=r.row_number)
        audit.record(conn, "import_batch", batch, "IMPORT",
                     after={"kind": kind, "file_name": name, "sha256": pv.file_sha256, "rows": len(pv.rows),
                            "replaced": replaced, "total_quantity": pv.total_quantity,
                            "warnings_accepted": len(pv.warnings)})
    return ImportResult(batch, len(pv.rows) - replaced, replaced, len(pv.warnings))


# ---------------------------------------------------------------- reports and templates
def issues_report_csv(pv: ImportPreview) -> bytes:
    rows = [[i.row_number if i.row_number is not None else "(file)", i.severity, i.column, i.message, i.value]
            for i in sorted(pv.issues, key=lambda i: (i.row_number or 0, i.severity))]
    return tabular.write_csv(["Row", "Severity", "Column", "Problem", "Value in file"], rows)


def template(kind: str, fmt: str = "csv") -> bytes:
    headers = {TX: ["sku", "date", "quantity", "unit_price"], MT: ["sku", "month", "quantity"]}[kind]
    example = {TX: [["GP-BLU-05", "2026-09-14", 3, "10.00"]], MT: [["GP-BLU-05", "2026-09", 85]]}[kind]
    return tabular.write_xlsx(headers, example, "Template") if fmt == "xlsx" else tabular.write_csv(headers, example)
