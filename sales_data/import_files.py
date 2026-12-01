from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from common import core as v
from common import files as tabular
from common import repositories as audit
from common import repositories as cat_repo
from common import repositories as repo
from common.core import SmartShopError, ValidationError
from common.database import transaction
from common.files import month_label, parse_date, parse_month, parse_optional_price_paise, parse_quantity
from sales_data import logic as sales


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
    unfilled_rows_skipped: int = 0      # template rows left empty (no quantity): nothing to record
    unchanged_rows_skipped: int = 0     # monthly totals identical to the saved ones: nothing to change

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

        # A template row the owner left empty: no quantity (and, for dated sales, no date) -> skip, not an error.
        if tabular._is_blank(get("quantity")) and (kind == MT or tabular._is_blank(get("date"))):
            pv.unfilled_rows_skipped += 1
            continue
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

        unchanged = False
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
                elif state.source == sales.MONTHLY_TOTAL and state.quantity == qty:
                    unchanged = True                          # same as saved (e.g. a re-uploaded template row)
                elif state.source == sales.MONTHLY_TOTAL:
                    if replace_existing_totals:
                        replaces = state.quantity
                        if state.quantity != qty:
                            bad("Quantity", f"will REPLACE the saved total {state.quantity} with {qty}", qty, WARNING)
                    else:
                        bad("Month", f"{variant['sku']} {month_label(period)} already has a saved total of "
                                     f"{state.quantity}. Choose 'replace existing monthly totals' to overwrite it, "
                                     "or remove this row.", get("month"))
            if unchanged:
                pv.unchanged_rows_skipped += 1
            elif not any(i.severity == ERROR for i in row_issues):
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


TEMPLATE_MONTHS = 12          # monthly-totals template: the last 12 complete months
TEMPLATE_ROWS = 2000          # rows with dropdowns and checks (room for rows the owner adds)
HEADERS = {TX: ["sku", "item name", "date", "quantity", "unit_price"], MT: ["sku", "item name", "month", "quantity"]}


def template_items(conn) -> list[dict[str, Any]]:
    """The shop's own active items, in catalogue order: the rows a template is built from."""
    return [{"sku": r["sku"], "name": f"{r['product_name']} / {r['label']}"}
            for r in cat_repo.search_variants(conn) if r["status"] == "ACTIVE"]


def _past_months(n: int, today: date) -> list[str]:
    start = today.year * 12 + today.month - 1 - n
    return [f"{m // 12:04d}-{m % 12 + 1:02d}" for m in range(start, start + n)]


def template_rows(conn, kind: str, today: date | None = None) -> list[list[Any]]:
    """Monthly totals: one row per active item and complete month (newest 12), pre-filled with the saved
    total, so the owner only types quantities; item-months recorded as dated sales are left out (they
    cannot also have a total). Dated sales: one starter row per item."""
    today = today or date.today()
    items = template_items(conn)
    if kind == TX:
        return [[i["sku"], i["name"], None, None, None] for i in items]
    variants = cat_repo.variants_by_sku(conn)
    rows = []
    for i in items:
        vid = variants[i["sku"].upper()]["id"]
        for m in _past_months(TEMPLATE_MONTHS, today):
            state = sales.month_state(conn, vid, m)
            if state.source == sales.TRANSACTIONS:
                continue
            rows.append([i["sku"], i["name"], m, state.quantity if state.source == sales.MONTHLY_TOTAL else None])
    return rows


def template(conn, kind: str, fmt: str = "xlsx", today: date | None = None) -> bytes:
    """An import file for THIS shop: its own SKUs (and months), ready to fill in and upload without errors."""
    if kind not in FIELDS:
        raise ValidationError("Import type", f"must be one of {', '.join(FIELDS)}")
    today = today or date.today()
    rows = template_rows(conn, kind, today)
    if fmt == "csv":
        return tabular.write_csv(HEADERS[kind], rows)
    return _template_xlsx(kind, rows, template_items(conn), _past_months(24, today), today)


def _template_xlsx(kind: str, rows: list[list[Any]], items: list[dict[str, Any]], months: list[str],
                   today: date) -> bytes:
    """Excel workbook whose cells only accept what the import accepts (Excel itself refuses the rest):
    SKU and month from dropdowns, whole-number quantities, real dates up to today, prices >= 0."""
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Sales"                                   # first sheet: the only one the import reads
    lists = wb.create_sheet("Lists")
    help_ws = wb.create_sheet("How to fill")

    lists.append(["sku", "item name", "", "month"])
    for k in range(max(len(items), len(months))):
        lists.append([tabular.safe_cell(items[k]["sku"]) if k < len(items) else None,
                      tabular.safe_cell(items[k]["name"]) if k < len(items) else None, None,
                      months[k] if k < len(months) else None])
    for row in lists.iter_rows(min_row=2, min_col=4, max_col=4):
        for c in row:
            c.number_format = "@"
    lists.sheet_state = "hidden"

    ws.append(HEADERS[kind])
    for r in rows:
        ws.append([tabular.safe_cell(x) for x in r])
    head_fill, head_font = PatternFill("solid", fgColor="1F4E79"), Font(bold=True, color="FFFFFF")
    for c in ws[1]:
        c.fill, c.font, c.alignment = head_fill, head_font, Alignment(vertical="center")
    ws.freeze_panes = "A2"
    widths = {"sku": 16, "item name": 38, "date": 14, "month": 12, "quantity": 12, "unit_price": 12}
    col = {h: chr(ord("A") + k) for k, h in enumerate(HEADERS[kind])}
    for h, letter in col.items():
        ws.column_dimensions[letter].width = widths[h]

    last = max(TEMPLATE_ROWS, len(rows) + 200) + 1
    n_items, n_months = max(1, len(items)), len(months)
    # text cells: SKU and month stay exactly as typed (Excel would turn 2026-09 into a date)
    for r in range(2, last + 1):
        ws[f"{col['sku']}{r}"].number_format = "@"
        if kind == MT:
            ws[f"{col['month']}{r}"].number_format = "@"
        else:
            ws[f"{col['date']}{r}"].number_format = "yyyy-mm-dd"
            ws[f"{col['unit_price']}{r}"].number_format = "0.00"
        if r - 2 >= len(rows):                           # added rows: the item name fills in from the SKU
            ws[f"{col['item name']}{r}"] = (f'=IF({col["sku"]}{r}="","",IFERROR(VLOOKUP({col["sku"]}{r},'
                                            f'Lists!$A$2:$B${n_items + 1},2,FALSE),""))')

    def rule(dv: DataValidation, letter: str, title: str, message: str) -> None:
        dv.errorTitle, dv.error, dv.showErrorMessage, dv.errorStyle = title, message, True, "stop"
        dv.add(f"{letter}2:{letter}{last}")
        ws.add_data_validation(dv)

    rule(DataValidation(type="list", formula1=f"Lists!$A$2:$A${n_items + 1}", allow_blank=True), col["sku"],
         "Unknown item", "Choose one of your items from the list (add new items on Shop Settings first).")
    if kind == MT:
        rule(DataValidation(type="list", formula1=f"Lists!$D$2:$D${n_months + 1}", allow_blank=True), col["month"],
             "Month", "Choose a finished month from the list.")
        rule(DataValidation(type="whole", operator="between", formula1="0", formula2="1000000", allow_blank=True),
             col["quantity"], "Quantity", "Type a whole number of units sold: 0 or more (no decimals).")
    else:
        rule(DataValidation(type="date", operator="between", formula1="DATE(2000,1,1)", formula2="TODAY()",
                            allow_blank=True), col["date"], "Sale date", "Type a date that is not in the future, e.g. "
             f"{today.isoformat()}.")
        rule(DataValidation(type="whole", operator="between", formula1="1", formula2="1000000", allow_blank=True),
             col["quantity"], "Quantity", "Type a whole number of units sold: 1 or more (no decimals).")
        rule(DataValidation(type="decimal", operator="between", formula1="0", formula2="10000000", allow_blank=True),
             col["unit_price"], "Unit price", "Type the selling price per unit in rupees, e.g. 10.50 (optional).")

    steps = ([f"Each row is one of your items in one month ({months[-TEMPLATE_MONTHS]} … {months[-1]}).",
              "Type the number of units sold in the 'quantity' column. 0 = nothing sold that month.",
              "Leave a quantity empty if you do not know it: that row is simply skipped.",
              "Quantities already saved are filled in; change one only if it was wrong (then tick 'Replace' on upload)."]
             if kind == MT else
             ["Add one row per sale (or per day per item): choose the SKU, type the date and the quantity.",
              "Each item has a starter row; copy it for more sales of that item.",
              "Rows left without a date and quantity are simply skipped. The unit price is optional."])
    help_ws.append(["How to fill in this file"])
    help_ws["A1"].font = Font(bold=True, size=13)
    for k, s in enumerate(steps + ["Do not rename the columns or move the 'Sales' sheet; save as .xlsx.",
                                   "Then: Sales Data → Import → upload this file → check the preview → Save."], start=1):
        help_ws.append([f"{k}. {s}"])
    help_ws.column_dimensions["A"].width = 110

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
