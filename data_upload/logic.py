"""Build the whole shop from ONE Excel workbook (or a CSV file).

Stage 1 `read_workbook`: find what each sheet holds, read and check every row; nothing is saved.
Stage 2 `build_shop`: create a fresh database in a staging file, load the rows, run the forecast and the purchase
plan, and only when every step worked swap it in for the live database (the previous one is kept as a backup
first). A failed upload therefore never changes the shop's current data.

The reader does not need a fixed layout. For every sheet it looks for the header row (title lines above it are
fine), matches the column names to what it knows (`Variant_ID *`, `Item code`, `Qty sold`, … all work), and decides
from the columns whether the sheet lists items, sales, suppliers or shop settings. Sales may be one row per item and
month, one row per sale, or one row per item with a column per month.
"""

from __future__ import annotations

import csv
import io
import random
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from common import core as v
from common.config import AppPaths, DataMode
from common.core import SmartShopError, ValidationError
from common.database import create_database, open_database, restore_backup, transaction
from common.files import MAX_FILE_BYTES, parse_date, parse_month, parse_optional_price_paise, parse_quantity
from predictions import logic as fs
from sales_data import logic as sales
from shop_settings import products as cat
from shop_settings import settings as shop_settings
from shop_settings import suppliers as sup
from stock_optimizer import logic as rs


DEFAULT_LITRES = 0.1                     # storage per unit when the file leaves it empty (a small stationery item)
NO_LIMIT_BUDGET_PAISE = 10_000_000_000   # ₹10 crore: "no budget limit" when the file gives none
NO_LIMIT_STORAGE_LITRES = 1_000_000.0    # "no storage limit" when the file gives none
DEFAULT_SUPPLIER = "Main supplier"
HEADER_SCAN_ROWS = 25                    # the header row is looked for in the first rows of each sheet

ERROR, WARNING = "Error", "Warning"


# ================================================================== column names
# field -> accepted column names, most specific first. Names are compared after normalising (lower case,
# underscores/symbols/brackets removed): "Product_Name *" == "product name". A name also matches a longer header
# that contains all its words ("purchase cost" matches "Estimated_Purchase_Cost_Per_Unit_INR").

ID_NAMES = ("sku", "variant id", "variant code", "item code", "product code", "item id", "product id", "barcode", "code")
ITEM_COLUMNS = {
    "sku": ID_NAMES,
    "name": ("item name", "product name", "item", "product", "name", "description"),
    "variant": ("variant name", "variant", "size", "colour", "color", "type"),
    "category": ("category", "group", "department"),
    "stock": ("current stock", "stock on hand", "closing stock", "stock in hand", "in stock", "opening stock",
              "stock", "balance"),
    "safety": ("safety stock", "minimum stock", "min stock", "reorder level", "reorder point"),
    "unit": ("unit of measure", "uom", "unit"),
    "litres": ("storage per unit", "storage units per unit", "litres per unit", "space per unit", "volume"),
    "supplier": ("supplier name", "supplier id", "supplier code", "supplier", "vendor"),
    "cost": ("unit cost", "cost price", "purchase cost", "purchase price", "buying price", "cost"),
    "gst": ("gst rate", "gst", "tax rate", "tax"),
    "incl": ("price includes gst", "cost includes gst", "gst price basis", "gst basis"),
    "pack": ("pack size", "units per pack", "pack qty", "pack"),
    "min_packs": ("minimum order packs", "min order packs", "minimum order", "min order", "moq"),
    "lead": ("lead time", "delivery days"),
    "status": ("availability status", "availability", "status"),
}
SALES_COLUMNS = {
    "sku": ID_NAMES,
    "name": ("item name", "product name", "item", "product", "name"),
    "variant": ("variant name", "variant"),
    "month": ("month", "period", "month year"),
    "date": ("sale date", "transaction date", "invoice date", "bill date", "date"),
    "quantity": ("quantity sold", "units sold", "qty sold", "sold qty", "sales qty", "quantity", "qty", "units", "sold"),
    "price": ("unit price", "selling price", "sale price", "price", "rate", "mrp"),
}
SUPPLIER_COLUMNS = {
    "id": ("supplier id", "supplier code", "vendor id", "id", "code"),
    "name": ("supplier name", "vendor name", "supplier", "vendor", "name"),
    "phone": ("phone", "mobile", "contact number"),
    "min_packs": ITEM_COLUMNS["min_packs"],
    "lead": ITEM_COLUMNS["lead"],
}
# Words that rule a header out for a field (a purchase quantity is not a sales quantity).
NOT_FOR = {"quantity": {"purchased", "purchase", "ordered", "received", "stock", "pack", "packs", "order"},
           "name": {"supplier", "vendor", "category", "variant", "contact", "shop"},
           "sku": {"supplier", "vendor", "transaction", "record", "cost"},
           "stock": {"safety", "minimum", "min"},
           "date": {"purchase", "received", "order"}}
SHOP_KEYS = (("budget", ("budget",)), ("storage", ("storage",)), ("review", ("review",)),
             ("gst", ("gst", "rate")), ("gst", ("gst", "percent")), ("incl", ("gst", "basis")),
             ("shop_name", ("shop", "name")), ("shop_name", ("store", "name")))
ROLE_SKIP = {"purchase", "cost", "history", "instructions", "instruction", "readme", "help", "guide", "how", "lists"}

# Template headers (what the owner sees) with a one-line help for each.
TEMPLATE_ITEMS = [
    ("SKU", "Short unique code for the item, e.g. PEN-BLU. Empty = made from the item name."),
    ("Item name", "What the item is, e.g. Gel pen. Required."),
    ("Variant", "Optional: colour / size, e.g. Blue 0.5 mm. Leave empty if there is only one kind."),
    ("Category", "Optional group, e.g. Pens. Empty = General."),
    ("Current stock", "Units on the shelf today. Empty = 0 (the item then shows as out of stock)."),
    ("Safety stock", "Optional: units you always want to keep in reserve. Empty = 0."),
    ("Supplier", "Who you buy it from. Needed for purchase suggestions."),
    ("Unit cost (₹)", "Price you pay per unit, without GST."),
    ("GST %", "GST rate on the cost, e.g. 18. Empty = 0."),
    ("Pack size", "Units in one pack you must buy, e.g. 10. Empty = 1."),
    ("Min order (packs)", "Smallest number of packs the supplier accepts. Empty = 1."),
    ("Lead time (days)", "Days from ordering to delivery. Empty = 0."),
    ("Storage per unit (litres)", f"Shelf space one unit takes. Empty = {DEFAULT_LITRES} L."),
]
TEMPLATE_SALES = [
    ("SKU", "Item code exactly as on the Items sheet."),
    ("Month", "Month of the sales, e.g. 2026-03. Use EITHER Month (a monthly total) OR Date (one sale)."),
    ("Date", "Date of one sale, e.g. 2026-03-14. Leave empty when you give a monthly total."),
    ("Quantity", "Units sold (whole number)."),
]
TEMPLATE_SHOP = [
    ("Shop name", "My Stationery Shop", "Shown on reports."),
    ("Budget (₹)", 25000, "Money available for the next purchase. Empty = no limit."),
    ("Storage capacity (litres)", 2000, "Total shelf/storage space. Empty = no limit."),
    ("Review period (months)", 1, "How many months each purchase should last (1–6)."),
]


def _norm(header: Any) -> str:
    h = header.strftime("%Y-%m") if isinstance(header, (date, datetime)) else str(header or "")
    h = re.sub(r"\(.*?\)", " ", h.lower())
    return " ".join(re.sub(r"[^a-z0-9]+", " ", h).split())


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _match_columns(headers: list[Any], spec: dict[str, tuple[str, ...]]) -> dict[str, int]:
    """field -> column index. Exact names first, then 'header contains all the words', most specific first;
    each column is used for one field only."""
    norm = [_norm(h) for h in headers]
    words = [set(n.split()) for n in norm]
    out: dict[str, int] = {}
    used: set[int] = set()

    def allowed(fld: str, i: int) -> bool:
        return i not in used and not (words[i] & NOT_FOR.get(fld, set()))

    for fld, aliases in spec.items():
        for a in aliases:
            i = next((i for i, n in enumerate(norm) if n == a and allowed(fld, i)), None)
            if i is not None:
                out[fld] = i
                used.add(i)
                break
    candidates = sorted(((len(a.split()), k, fld, a) for fld, aliases in spec.items() for k, a in enumerate(aliases)),
                        key=lambda t: (-t[0], t[1]))
    for _, _, fld, a in candidates:
        if fld in out:
            continue
        need = set(a.split())
        i = next((i for i in range(len(norm)) if need <= words[i] and allowed(fld, i)), None)
        if i is not None:
            out[fld] = i
            used.add(i)
    return out


def _month_columns(headers: list[Any]) -> dict[int, str]:
    """Columns whose header is a month (Jan 2026, 2026-01, an Excel date…): a 'wide' sales layout."""
    out = {}
    for i, h in enumerate(headers):
        if _blank(h) or isinstance(h, (int, float)) and not isinstance(h, bool):
            continue
        try:
            out[i] = parse_month(h)
        except ValueError:
            pass
    return out if len(out) >= 2 else {}


# ================================================================== raw sheets
@dataclass
class Table:
    sheet: str
    header_row: int                     # Excel row number of the header
    headers: list[Any]
    rows: list[tuple[int, list[Any]]]   # (Excel row number, cells) below the header, blank rows dropped
    cols: dict[str, int] = field(default_factory=dict)

    def get(self, cells: list[Any], fld: str) -> Any:
        i = self.cols.get(fld)
        return cells[i] if i is not None and i < len(cells) else None

    def header(self, fld: str) -> str:
        return str(self.headers[self.cols[fld]]).replace("*", "").strip()


def _load_sheets(file_name: str, data: bytes) -> dict[str, list[tuple[int, list[Any]]]]:
    if len(data) > MAX_FILE_BYTES:
        raise ValidationError("File", f"larger than {MAX_FILE_BYTES // (1024 * 1024)} MB")
    name = file_name.lower()
    if name.endswith((".csv", ".txt")):
        for enc in ("utf-8-sig", "cp1252"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValidationError("File", "could not read the text; save it as 'CSV UTF-8' from Excel")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        return {Path(file_name).stem: [(i + 1, row) for i, row in enumerate(csv.reader(io.StringIO(text), dialect))]}
    if name.endswith(".xls"):
        raise ValidationError("File", "the old .xls format cannot be read; in Excel use File → Save As → "
                                      "Excel Workbook (.xlsx)")
    import warnings

    from openpyxl import load_workbook
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=UserWarning)     # unsupported Excel extensions: values still read
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:  # openpyxl raises several unrelated types for bad files
            raise ValidationError("File", f"not a readable Excel .xlsx file ({type(exc).__name__})") from None
        try:
            return {ws.title: [(i + 1, list(r)) for i, r in enumerate(ws.iter_rows(values_only=True))]
                    for ws in wb.worksheets}
        finally:
            wb.close()


def _table(sheet: str, raw: list[tuple[int, list[Any]]], spec: dict[str, tuple[str, ...]]) -> Table | None:
    """The header row is the row (among the first ones) whose cells match the most known column names."""
    best: tuple[int, int, dict[str, int]] | None = None
    for k, (_, cells) in enumerate(raw[:HEADER_SCAN_ROWS]):
        if sum(not _blank(c) for c in cells) < 2:
            continue
        cols = _match_columns(cells, spec)
        score = len(cols) + (len(_month_columns(cells)) >= 2)
        if score >= 2 and (best is None or score > best[0]):
            best = (score, k, cols)
    if best is None:
        return None
    _, k, cols = best
    rows = [(n, c) for n, c in raw[k + 1:] if any(not _blank(x) for x in c)]
    return Table(sheet, raw[k][0], raw[k][1], rows, cols)


# ================================================================== stage 1: read and check
@dataclass(frozen=True)
class Issue:
    severity: str
    sheet: str
    row: int | None
    column: str
    message: str


@dataclass
class ItemRow:
    row: int
    sku: str
    name: str
    variant: str
    category: str
    stock: int
    safety: int
    litres: float
    supplier: str | None
    cost_paise: int | None
    gst_bp: int
    pack: int
    min_packs: int
    lead: int
    status: str = "ACTIVE"
    unit: str = "piece"
    price_includes_gst: bool = False
    sheet: str = "Items"


@dataclass
class SaleRow:
    row: int
    sku: str
    month: str
    day: str | None          # None = monthly total; 'YYYY-MM-DD' = one dated sale
    quantity: int
    price_paise: int | None = None
    sheet: str = "Sales"


@dataclass
class ParsedWorkbook:
    shop: dict[str, Any] = field(default_factory=dict)
    items: list[ItemRow] = field(default_factory=list)
    sales: list[SaleRow] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)     # plain-language "this is what we assumed" lines
    found: list[str] = field(default_factory=list)     # plain-language "this sheet was read as …" lines
    supplier_phones: dict[str, str] = field(default_factory=dict)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == ERROR]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == WARNING]

    @property
    def months(self) -> list[str]:
        return sorted({s.month for s in self.sales})

    @property
    def suppliers(self) -> list[str]:
        return sorted({i.supplier for i in self.items if i.supplier}, key=str.lower)


def read_workbook(data: bytes, today: date | None = None, file_name: str = "upload.xlsx") -> ParsedWorkbook:
    """Read and check the whole file. Never raises for content problems: they become Issues."""
    today = today or date.today()
    out = ParsedWorkbook()
    try:
        raw = _load_sheets(file_name, data)
    except ValidationError as exc:
        out.issues.append(Issue(ERROR, "(file)", None, "", str(exc)))
        return out

    def role_words(name: str) -> set[str]:
        return set(_norm(name).split())

    shop_sheets = [n for n in raw if role_words(n) & {"shop", "setting", "settings", "config"}]
    supplier_sheets = [n for n in raw if role_words(n) & {"supplier", "suppliers", "vendor", "vendors"}]
    candidates = [n for n in raw if n not in shop_sheets + supplier_sheets and not role_words(n) & ROLE_SKIP]

    item_tables = [t for n in candidates if (t := _table(n, raw[n], ITEM_COLUMNS))
                   and ("sku" in t.cols or "name" in t.cols)
                   and len(set(t.cols) - {"sku", "name", "variant"}) >= 1]
    items_table = max(item_tables, key=lambda t: (len(t.cols), len(t.rows)), default=None)
    sales_tables = []
    for n in candidates:
        t = _table(n, raw[n], SALES_COLUMNS)
        if t and ("sku" in t.cols or "name" in t.cols) and (
                ("quantity" in t.cols and ({"month", "date"} & set(t.cols))) or _month_columns(t.headers)):
            sales_tables.append(t)

    _read_shop([raw[n] for n in shop_sheets], shop_sheets, out)
    supplier_info = _read_suppliers(raw, supplier_sheets, out)
    if items_table is None and not sales_tables:
        out.issues.append(Issue(ERROR, "(file)", None, "", "Could not find a list of items or any sales in this file. "
                                f"Sheets: {', '.join(raw)}. Each needs a header row with columns such as Item name / "
                                "SKU, Current stock, Month, Quantity. Download the template to see an example."))
        return out
    if items_table is not None:
        _read_items(items_table, supplier_info, out)
    for t in sales_tables:
        _read_sales(t, out, today, create_missing=items_table is None)
    _summarise(out, items_table, sales_tables)
    return out


def _read_shop(sheets: list[list[tuple[int, list[Any]]]], names: list[str], out: ParsedWorkbook) -> None:
    out.shop = {"shop_name": None, "budget_paise": None, "storage_litres": None, "review_months": 1,
                "gst_bp": None, "incl": None}
    for name, rows in zip(names, sheets):
        read_any = False
        for row_no, cells in rows:                 # "Setting | Value" pairs anywhere on the sheet
            if len(cells) < 2 or _blank(cells[0]) or _blank(cells[1]):
                continue
            words = set(_norm(cells[0]).split())
            key = next((k for k, need in SHOP_KEYS if set(need) <= words), None)
            if key is None:
                continue
            value = cells[1]
            try:
                if key == "shop_name":
                    out.shop["shop_name"] = v.text("Shop name", value, max_len=80)
                elif key == "budget":
                    out.shop["budget_paise"] = v.parse_rupees("Budget", value)
                elif key == "storage":
                    out.shop["storage_litres"] = v.positive_number("Storage capacity", value, maximum=1_000_000)
                elif key == "review":
                    out.shop["review_months"] = v.integer("Review period", value, minimum=1, maximum=6)
                elif key == "gst":
                    out.shop["gst_bp"] = _gst(value)
                else:
                    out.shop["incl"] = "incl" in _norm(value)
                read_any = True
            except ValidationError as exc:
                out.issues.append(Issue(ERROR, name, row_no, str(cells[0]), str(exc)))
        if read_any:
            out.found.append(f"**{name}** → shop settings")
    if out.shop["budget_paise"] is None:
        out.notes.append("No purchase budget was given, so the purchase plan has **no spending limit** — it lists "
                         "everything you need. Add a budget to the file (or in Stock Optimizer) to cap it.")
    if out.shop["storage_litres"] is None:
        out.notes.append("No storage capacity was given, so shelf space is treated as **unlimited**.")


def _gst(value: Any) -> int:
    if isinstance(value, float) and 0 < value < 1:      # cell formatted as % in Excel: 0.18 = 18 %
        value = round(value * 100, 2)
    return v.parse_percent_bp("GST %", value)


def _read_suppliers(raw: dict, names: list[str], out: ParsedWorkbook) -> dict[str, dict[str, Any]]:
    """Supplier sheet: id or name -> {name, min_packs, lead}. Rows without a name are skipped."""
    info: dict[str, dict[str, Any]] = {}
    for n in names:
        t = _table(n, raw[n], SUPPLIER_COLUMNS)
        if t is None or "name" not in t.cols:
            continue
        for row_no, cells in t.rows:
            name = " ".join(str(t.get(cells, "name") or "").split())
            if not name:
                continue
            rec = {"name": name, "min_packs": t.get(cells, "min_packs"), "lead": t.get(cells, "lead")}
            info[name.lower()] = rec
            if not _blank(t.get(cells, "id")):
                info[str(t.get(cells, "id")).strip().lower()] = rec
            if not _blank(t.get(cells, "phone")):
                out.supplier_phones[name] = str(t.get(cells, "phone")).strip()
        if t.rows:
            out.found.append(f"**{n}** → {len({r['name'] for r in info.values()})} supplier(s)")
    return info


def _make_sku(name: str, variant: str, taken: set[str]) -> str:
    base = re.sub(r"[^A-Z0-9]+", "-", f"{name} {variant if variant != 'Standard' else ''}".upper()).strip("-")[:34]
    sku, k = base or "ITEM", 2
    while sku in taken:
        sku, k = f"{base}-{k}", k + 1
    return sku


def _status(value: Any) -> str:
    s = _norm(value)
    if "discontinu" in s:
        return "DISCONTINUED"
    if any(w in s for w in ("pause", "unavailable", "inactive", "out of range")):
        return "PAUSED"
    return "ACTIVE"


def _read_items(t: Table, supplier_info: dict[str, dict[str, Any]], out: ParsedWorkbook) -> None:
    seen_sku: dict[str, int] = {}
    seen_name: dict[tuple[str, str, str], int] = {}
    blank_stock = default_litres = no_supplier = made_sku = 0
    gst_default = out.shop.get("gst_bp") or 0
    for row_no, cells in t.rows:
        def issue(col: str, msg: str) -> None:
            out.issues.append(Issue(ERROR, t.sheet, row_no, col, msg))

        name = " ".join(str(t.get(cells, "name") or "").split())
        raw_sku = t.get(cells, "sku")
        if not name and _blank(raw_sku):
            continue                                       # a stray note under the table
        variant = " ".join(str(t.get(cells, "variant") or "").split()) or "Standard"
        name = name or str(raw_sku).strip()
        if _blank(raw_sku):
            sku, made_sku = _make_sku(name, variant, set(seen_sku)), made_sku + 1
        else:
            try:
                sku = v.sku("SKU", raw_sku)
            except ValidationError as exc:
                issue(t.header("sku"), str(exc))
                continue
        if sku in seen_sku:
            issue(t.header("sku") if "sku" in t.cols else "SKU",
                  f"{sku} is already used on row {seen_sku[sku]}; every item needs its own code")
            continue
        seen_sku[sku] = row_no
        category = " ".join(str(t.get(cells, "category") or "").split()) or "General"
        key = (category.lower(), name.lower(), variant.lower())
        if key in seen_name:
            issue("Variant", f"'{name} / {variant}' is already on row {seen_name[key]}; give it a different variant")
            continue
        seen_name[key] = row_no

        def number(fld: str, default: int, minimum: int, maximum: int) -> int | None:
            raw = t.get(cells, fld)
            if _blank(raw):
                return default
            try:
                return v.integer(t.header(fld), raw, minimum=minimum, maximum=maximum)
            except ValidationError as exc:
                issue(t.header(fld), str(exc))
                return None

        supplier_raw = " ".join(str(t.get(cells, "supplier") or "").split())
        sinfo = supplier_info.get(supplier_raw.lower(), {})
        stock = number("stock", 0, 0, 1_000_000)
        safety = number("safety", 0, 0, 1_000_000)
        pack = number("pack", 1, 1, 100_000)
        min_packs = number("min_packs", 1, 1, 100_000)
        lead = number("lead", 0, 0, 365)
        if None in (stock, safety, pack, min_packs, lead):
            continue
        if "min_packs" not in t.cols and not _blank(sinfo.get("min_packs")):
            min_packs = int(sinfo["min_packs"])
        if "lead" not in t.cols and not _blank(sinfo.get("lead")):
            lead = int(sinfo["lead"])
        litres_raw = t.get(cells, "litres")
        try:
            litres = DEFAULT_LITRES if _blank(litres_raw) else v.positive_number("Storage per unit", litres_raw,
                                                                                 maximum=1000)
            cost_raw = t.get(cells, "cost")
            cost = None if _blank(cost_raw) else v.parse_rupees("Unit cost", cost_raw)
            gst_raw = t.get(cells, "gst")
            gst = gst_default if _blank(gst_raw) else _gst(gst_raw)
        except ValidationError as exc:
            issue("Storage / cost / GST", str(exc))
            continue
        supplier = sinfo.get("name") or supplier_raw or None
        if supplier and cost is None:
            out.issues.append(Issue(WARNING, t.sheet, row_no, t.header("cost") if "cost" in t.cols else "Unit cost",
                                    f"{sku}: supplier '{supplier}' has no unit cost, so it cannot be priced for buying"))
            supplier = None
        if cost is not None and not supplier:
            supplier = DEFAULT_SUPPLIER
        incl_raw = t.get(cells, "incl")
        incl = (_norm(incl_raw) in ("yes", "y", "true", "1") or "incl" in _norm(incl_raw)) if not _blank(incl_raw) \
            else bool(out.shop.get("incl"))
        status = _status(t.get(cells, "status")) if "status" in t.cols else "ACTIVE"
        unit = " ".join(str(t.get(cells, "unit") or "").split()) or "piece"
        no_supplier += supplier is None
        default_litres += _blank(litres_raw)
        blank_stock += _blank(t.get(cells, "stock"))
        out.items.append(ItemRow(row_no, sku, name, variant, category, stock, safety, litres, supplier, cost, gst,
                                 pack, min_packs, lead, status, unit[:20], incl, t.sheet))
    if not out.items and not out.errors:
        out.issues.append(Issue(ERROR, t.sheet, None, "", f"The sheet '{t.sheet}' has column names but no items "
                                "below them. Add one row per item you sell."))
    n = len(out.items)
    if made_sku:
        out.notes.append(f"{made_sku} item(s) had no code (SKU); one was made from the item name.")
    if blank_stock:
        out.issues.append(Issue(WARNING, t.sheet, None, "Current stock",
                                f"{blank_stock} of {n} item(s) have no current stock filled in. They are saved with "
                                "0 in stock, so they will show as out of stock until you enter real counts."))
    if default_litres and "litres" not in t.cols:
        out.notes.append(f"No storage size per item was given; each unit is assumed to take {DEFAULT_LITRES} L.")
    elif default_litres:
        out.notes.append(f"{default_litres} item(s) had no storage size; each unit is assumed to take {DEFAULT_LITRES} L.")
    if no_supplier:
        out.issues.append(Issue(WARNING, t.sheet, None, "Supplier / cost",
                                f"{no_supplier} of {n} item(s) have no supplier with a unit cost. They are still "
                                "forecast, but the purchase plan cannot suggest buying them."))


def _read_sales(t: Table, out: ParsedWorkbook, today: date, create_missing: bool) -> None:
    """One sales sheet: long (one row per item+month or per sale) or wide (one column per month)."""
    by_sku = {i.sku: i for i in out.items}
    by_name: dict[str, str] = {}
    for i in out.items:
        by_name.setdefault(i.name.lower(), i.sku)
        by_name[f"{i.name} {i.variant}".lower()] = i.sku
        by_name[f"{i.name} / {i.variant}".lower()] = i.sku
    this_month = f"{today.year:04d}-{today.month:02d}"
    wide = {} if "quantity" in t.cols and ({"month", "date"} & set(t.cols)) else _month_columns(t.headers)
    dated = {(s.sku, s.month) for s in out.sales if s.day}
    totals = {(s.sku, s.month): s for s in out.sales if s.day is None}
    before, summed = len(out.sales), 0

    def resolve(cells: list[Any], row_no: int) -> str | None:
        raw_sku, name = t.get(cells, "sku"), " ".join(str(t.get(cells, "name") or "").split())
        variant = " ".join(str(t.get(cells, "variant") or "").split())
        if not _blank(raw_sku):
            try:
                sku = v.sku("SKU", raw_sku)
            except ValidationError as exc:
                out.issues.append(Issue(ERROR, t.sheet, row_no, t.header("sku"), str(exc)))
                return None
            if sku in by_sku:
                return sku
            if not create_missing:
                out.issues.append(Issue(ERROR, t.sheet, row_no, t.header("sku"), f"{sku} is not in the item list"))
                return None
        else:
            key = f"{name} {variant}".strip().lower()
            if key in by_name or name.lower() in by_name:
                return by_name.get(key) or by_name[name.lower()]
            if not name:
                out.issues.append(Issue(ERROR, t.sheet, row_no, "Item", "no item code or name on this row"))
                return None
            if not create_missing:
                out.issues.append(Issue(ERROR, t.sheet, row_no, t.header("name"), f"'{name}' is not in the item list"))
                return None
            sku = _make_sku(name, variant or "Standard", set(by_sku))
        # no item list in the file: the sales sheet defines the items (stock unknown -> 0)
        item = ItemRow(row_no, sku, name or sku, variant or "Standard", "General", 0, 0, DEFAULT_LITRES, None, None,
                       0, 1, 1, 0, sheet=t.sheet)
        out.items.append(item)
        by_sku[sku] = item
        by_name[f"{item.name} {item.variant}".lower()] = sku
        by_name.setdefault(item.name.lower(), sku)
        return sku

    def add(row_no: int, sku: str, month: str, day: str | None, qty: int, price: int | None) -> None:
        nonlocal summed
        if day is None:
            if (sku, month) in totals:              # two rows for the same item and month: add them up
                totals[(sku, month)].quantity += qty
                summed += 1
                return
            s = SaleRow(row_no, sku, month, None, qty, sheet=t.sheet)
            totals[(sku, month)] = s
        else:
            dated.add((sku, month))
            s = SaleRow(row_no, sku, month, day, qty, price, t.sheet)
        out.sales.append(s)

    for row_no, cells in t.rows:
        if wide:
            values = [(m, cells[i] if i < len(cells) else None) for i, m in wide.items()]
            if all(_blank(x) for _, x in values):
                continue
            sku = resolve(cells, row_no)
            if sku is None:
                continue
            for m, x in values:
                if _blank(x):
                    continue
                try:
                    if m > this_month:
                        raise ValueError(f"{m} is in the future")
                    add(row_no, sku, m, None, parse_quantity(x, allow_zero=True), None)
                except ValueError as exc:
                    out.issues.append(Issue(ERROR, t.sheet, row_no, m, str(exc)))
            continue
        qty_raw = t.get(cells, "quantity")
        if _blank(qty_raw):
            continue                                # rows left empty: nothing to save
        sku = resolve(cells, row_no)
        if sku is None:
            continue
        day_raw, month_raw = t.get(cells, "date"), t.get(cells, "month")
        try:
            if not _blank(day_raw):
                d = parse_date(day_raw)
                if d > today:
                    raise ValueError(f"{d.isoformat()} is in the future")
                day, month = d.isoformat(), f"{d.year:04d}-{d.month:02d}"
            elif not _blank(month_raw):
                day, month = None, parse_month(month_raw)
                if month > this_month:
                    raise ValueError(f"{month} is in the future")
            else:
                raise ValueError("give a month (monthly total) or a date (one sale)")
            qty = parse_quantity(qty_raw, allow_zero=day is None)
            price = parse_optional_price_paise(t.get(cells, "price")) if day else None
        except ValueError as exc:
            out.issues.append(Issue(ERROR, t.sheet, row_no, "Date / Month / Quantity", str(exc)))
            continue
        if day is not None and qty == 0:
            continue
        add(row_no, sku, month, day, qty, price)

    for (sku, month), s in totals.items():
        if (sku, month) in dated and s.sheet == t.sheet:
            out.issues.append(Issue(ERROR, t.sheet, s.row, "Month", f"{sku} {month} has a monthly total AND dated "
                                    "sales; use one or the other for a month, not both"))
    if summed:
        out.notes.append(f"{t.sheet}: {summed} row(s) repeated an item and month; their quantities were added together.")
    added = len(out.sales) - before
    if t.rows or added:
        kind = "monthly columns" if wide else ("dated sales" if "date" in t.cols and "month" not in t.cols
                                                else "monthly sales")
        out.found.append(f"**{t.sheet}** → {added} sales row(s) ({kind})")


def _summarise(out: ParsedWorkbook, items_table: Table | None, sales_tables: list[Table]) -> None:
    if items_table is not None:
        matched = ", ".join(f"{items_table.header(f)} → {f}" for f in
                            ("sku", "name", "stock", "safety", "supplier", "cost") if f in items_table.cols)
        out.found.insert(0, f"**{items_table.sheet}** → {len(out.items)} item(s) (columns used: {matched})")
    elif out.items:
        out.notes.append(f"No item list was found, so {len(out.items)} item(s) were taken from the sales and saved "
                         "with 0 in stock and no supplier. Add an item sheet with stock and prices to get purchase "
                         "suggestions.")
    if not sales_tables or not out.sales:
        out.issues.append(Issue(WARNING, "(file)", None, "Sales",
                                "No sales figures were found in this file. Items can be loaded, but the app cannot "
                                "forecast demand or suggest purchases until past sales are added (e.g. a sheet with "
                                "Item code, Month and Quantity sold)."))
    elif len(out.months) < 6:
        out.notes.append(f"Only {len(out.months)} month(s) of sales: forecasts are simple averages until 6 months "
                         "exist (accuracy cannot be tested yet).")


# ================================================================== stage 2: build the shop
@dataclass(frozen=True)
class BuildResult:
    items: int
    suppliers: int
    sales_rows: int
    months: list[str]
    forecast: fs.RunResult
    plan: rs.PlanResult | None
    previous_backup: Path | None


def build_shop(parsed: ParsedWorkbook, file_name: str, paths: AppPaths,
               progress: Callable[[str], None] = lambda _msg: None, today: date | None = None) -> BuildResult:
    """Create the shop from a checked workbook and make it the live database (see module docstring)."""
    if parsed.errors:
        raise SmartShopError("The workbook still has errors; nothing was changed.")
    if not parsed.items:
        raise SmartShopError("The file has no items; nothing was changed.")
    today = today or date.today()
    mode = DataMode.REAL
    paths.ensure_dirs()
    staging_dir = paths.mode_dir(mode) / "staging"
    staging_dir.mkdir(exist_ok=True)
    staging = staging_dir / f"upload_{datetime.now():%Y%m%d-%H%M%S-%f}.db"
    try:
        progress("Creating a fresh, empty shop database")
        create_database(staging, mode, paths)
        with open_database(staging, mode, paths, backup_dir=staging_dir) as conn:
            progress(f"Saving {len(parsed.items)} items, their suppliers, prices and stock")
            with transaction(conn):                   # one transaction: fast, and all-or-nothing
                _load_items(conn, parsed, today)
                if parsed.sales:
                    progress(f"Saving {len(parsed.sales)} sales rows covering {len(parsed.months)} month(s)")
                _load_sales(conn, parsed, today)
                conn.execute("INSERT INTO app_meta (key, value) VALUES ('source_file', ?), ('loaded_at', ?)",
                             (file_name, datetime.now().strftime("%Y-%m-%d %H:%M")))
            progress("Forecasting the next 3 months for every item (testing 5 methods on past months)"
                     if parsed.sales else "No sales in the file: recording that no forecast is possible yet")
            forecast = fs.run_forecast(conn, today=today, note=f"Automatic, from {file_name}")
            plan = None
            if any(i.supplier for i in parsed.items):
                progress("Working out what to buy within your budget, storage space and pack sizes")
                plan = rs.create_plan(conn, rs.PlanOptions(note=f"Automatic, from {file_name}"))
        progress("Replacing the shop's data (the previous data is kept as a backup)")
        restored = restore_backup(staging, paths.db_path(mode), mode, paths.backup_dir(mode))
    except sqlite3.Error as exc:
        raise SmartShopError(f"The database could not be built: {exc}") from exc
    finally:
        staging.unlink(missing_ok=True)
        staging.with_name(staging.name + "-journal").unlink(missing_ok=True)
    return BuildResult(len(parsed.items), len(parsed.suppliers), len(parsed.sales), parsed.months, forecast, plan,
                       restored.safety_copy)


def _row_error(sheet: str, row: int, exc: SmartShopError) -> SmartShopError:
    return SmartShopError(f"Sheet '{sheet}', row {row}: {exc}")


def _load_items(conn, parsed: ParsedWorkbook, today: date) -> None:
    s = parsed.shop
    shop_settings.update_settings(
        conn, shop_name=s.get("shop_name"),
        default_budget_paise=NO_LIMIT_BUDGET_PAISE if s.get("budget_paise") is None else s["budget_paise"],
        storage_capacity_litres=NO_LIMIT_STORAGE_LITRES if s.get("storage_litres") is None else s["storage_litres"],
        review_period_months=s.get("review_months", 1))
    categories: dict[str, int] = {}
    products: dict[tuple[str, str], int] = {}
    suppliers = {name.lower(): sup.create_supplier(conn, name, phone=_clean_phone(parsed.supplier_phones.get(name)))
                 for name in parsed.suppliers}
    for it in parsed.items:
        try:
            cid = categories.get(it.category.lower()) or categories.setdefault(
                it.category.lower(), cat.create_category(conn, it.category))
            pid = products.get((it.category.lower(), it.name.lower())) or products.setdefault(
                (it.category.lower(), it.name.lower()), cat.create_product(conn, cid, it.name))
            vid = cat.create_variant(conn, pid, it.sku, it.variant, it.litres, safety_stock=it.safety, unit=it.unit,
                                     status=it.status, opening_stock=it.stock, opening_date=today)
            if it.supplier and it.status != "DISCONTINUED":
                sup.add_offer(conn, vid, suppliers[it.supplier.lower()], it.cost_paise, gst_rate_bp=it.gst_bp,
                              pack_size=it.pack, min_order_packs=it.min_packs, lead_time_days=it.lead,
                              is_preferred=True, price_includes_gst=it.price_includes_gst)
        except SmartShopError as exc:
            raise _row_error(it.sheet, it.row, exc) from exc


def _clean_phone(phone: str | None) -> str:
    """Keep a phone number only if it uses the characters the supplier form accepts."""
    phone = (phone or "").strip()
    return phone if phone and len(phone) <= 20 and all(c.isdigit() or c in "+- ()" for c in phone) else ""


def _load_sales(conn, parsed: ParsedWorkbook, today: date) -> None:
    ids = {r["sku"]: r["id"] for r in cat.search_variants(conn)}
    for s in parsed.sales:
        try:
            if s.day is None:
                sales.set_monthly_total(conn, ids[s.sku], s.month, s.quantity, today=today)
            else:     # history: the item list already gives today's stock, so old sales must not reduce it
                sales.add_transaction(conn, ids[s.sku], s.day, s.quantity, s.price_paise, reduce_stock=False,
                                      today=today)
        except SmartShopError as exc:
            raise _row_error(s.sheet, s.row, exc) from exc


# ================================================================== what is loaded now
def current_source(paths: AppPaths) -> dict[str, Any] | None:
    """Which file the live shop data came from and how much it holds (read-only; None if there is none)."""
    path = paths.db_path(DataMode.REAL)
    if not path.is_file():
        return None
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            meta = dict(conn.execute("SELECT key, value FROM app_meta").fetchall())
            items = conn.execute("SELECT COUNT(*) FROM variant").fetchone()[0]
            sales_rows = conn.execute("SELECT COUNT(*) FROM v_monthly_sales").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    return {"items": items, "sales_rows": sales_rows, "file": meta.get("source_file"),
            "loaded_at": meta.get("loaded_at")}


def has_shop_data(paths: AppPaths) -> bool:
    src = current_source(paths)
    return bool(src and src["items"])


# ================================================================== downloadable workbooks
def _past_months(n: int, today: date) -> list[str]:
    """The n complete months before `today`, oldest first."""
    start = today.year * 12 + today.month - 1 - n
    return [f"{m // 12:04d}-{m % 12 + 1:02d}" for m in range(start, start + n)]


SAMPLE_ITEMS = [  # sku, name, variant, category, stock, safety, supplier, cost ₹, gst %, pack, min packs, lead, litres, base sales
    ("PEN-GEL-BLU", "Gel pen", "Blue", "Pens", 60, 40, "Sri Ganesh Traders", 8.5, 18, 10, 1, 5, 0.02, 160),
    ("PEN-GEL-BLK", "Gel pen", "Black", "Pens", 45, 30, "Sri Ganesh Traders", 8.5, 18, 10, 1, 5, 0.02, 120),
    ("PEN-BALL-BLU", "Ball pen", "Blue", "Pens", 700, 50, "Sri Ganesh Traders", 4, 18, 20, 1, 5, 0.02, 220),
    ("PCL-HB", "Pencil", "HB", "Pencils", 90, 40, "Kalpana Stationers", 3, 12, 12, 2, 7, 0.01, 180),
    ("ERS-WHT", "Eraser", "White", "Pencils", 400, 30, "Kalpana Stationers", 2.5, 12, 20, 1, 7, 0.01, 90),
    ("NB-A4-200", "Notebook", "A4 200 pages", "Notebooks", 35, 25, "Lakshmi Paper Mart", 48, 12, 5, 2, 10, 0.6, 70),
    ("NB-LONG-100", "Long notebook", "100 pages", "Notebooks", 450, 40, "Lakshmi Paper Mart", 30, 12, 10, 1, 10, 0.4, 130),
    ("GEO-BOX", "Geometry box", "Standard", "Instruments", 8, 5, "Kalpana Stationers", 95, 18, 1, 5, 14, 0.5, 18),
    ("GLUE-STK", "Glue stick", "15 g", "Art & craft", 160, 15, "Sri Ganesh Traders", 22, 18, 12, 1, 5, 0.05, 45),
    ("CRAY-12", "Crayons", "12 colours", "Art & craft", 0, 10, "Kalpana Stationers", 40, 12, 6, 1, 7, 0.15, 25),
]
# School-year rhythm: busy at reopening (June) and before exams (Feb–Mar), quiet in April–May.
SEASON = {1: 1.0, 2: 1.15, 3: 1.2, 4: 0.6, 5: 0.7, 6: 1.9, 7: 1.4, 8: 1.0, 9: 0.95, 10: 0.9, 11: 0.95, 12: 0.85}


def workbook(sample: bool, today: date | None = None) -> bytes:
    """The upload workbook: blank (headers + instructions) or filled with a realistic sample shop."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    today = today or date.today()
    head_fill, head_font = PatternFill("solid", fgColor="1F4E79"), Font(bold=True, color="FFFFFF")
    wb = Workbook()
    guide = wb.active
    guide.title = "How to fill"
    shop, items, sales_ws = wb.create_sheet("Shop"), wb.create_sheet("Items"), wb.create_sheet("Sales")

    def header(ws, names: list[str], widths: list[int]) -> None:
        ws.append(names)
        for c, w in zip(ws[1], widths):
            c.fill, c.font, c.alignment = head_fill, head_font, Alignment(vertical="center", wrap_text=True)
            ws.column_dimensions[c.column_letter].width = w
        ws.freeze_panes = "A2"

    header(shop, ["Setting", "Value", "What it means"], [28, 22, 60])
    for name, value, meaning in TEMPLATE_SHOP:
        shop.append([name, value if sample or name == "Review period (months)" else None, meaning])

    header(items, [h for h, _ in TEMPLATE_ITEMS], [16, 18, 16, 14, 13, 12, 22, 13, 8, 10, 12, 12, 14])
    header(sales_ws, [h for h, _ in TEMPLATE_SALES], [16, 12, 12, 10])
    for col in ("B", "C"):                       # keep 2026-03 as text: Excel would turn it into a date
        for r in range(2, 3000):
            sales_ws[f"{col}{r}"].number_format = "@"
    if sample:
        rnd = random.Random(7)
        months = _past_months(18, today)
        for (sku, name, variant, category, stock, safety, supplier, cost, gst, pack, mn, lead, litres,
             base) in SAMPLE_ITEMS:
            items.append([sku, name, variant, category, stock, safety, supplier, cost, gst, pack, mn, lead, litres])
            for k, m in enumerate(months):
                growth = 1 + 0.01 * k
                qty = max(0, round(base * SEASON[int(m[5:])] * growth * rnd.uniform(0.85, 1.15)))
                sales_ws.append([sku, m, None, qty])

    guide.column_dimensions["A"].width = 120
    lines = [("Smart Demand — your shop in one Excel file", True), ("", False),
             ("Fill in the three sheets, save as .xlsx, and upload the file on the 'Upload data' page.", False),
             ("The app then builds everything else for you: stock status, forecasts and a purchase plan.", False),
             ("Your own layout also works: the app finds the header row and recognises common column names.", False),
             ("", False), ("Sheet 'Shop' — optional settings", True)]
    lines += [(f"  • {n}: {m}", False) for n, _, m in TEMPLATE_SHOP]
    lines += [("", False), ("Sheet 'Items' — one row per item you sell", True)]
    lines += [(f"  • {n}: {m}", False) for n, m in TEMPLATE_ITEMS]
    lines += [("", False), ("Sheet 'Sales' — past sales (the more months, the better the forecast)", True)]
    lines += [(f"  • {n}: {m}", False) for n, m in TEMPLATE_SALES]
    lines += [("  • Or: one row per item with one column per month (Jan 2026, Feb 2026, …).", False),
              ("", False), ("Tips", True),
              ("  • At least 6 months of sales lets the app test how accurate each forecast is; 12+ is best.", False),
              ("  • Months with no row for an item are treated as 'not recorded', not as zero. Type 0 if nothing sold.", False),
              ("  • Uploading a new file replaces the shop's data; the previous data is kept as a backup.", False)]
    for text, bold in lines:
        guide.append([text])
        if bold:
            guide.cell(guide.max_row, 1).font = Font(bold=True, size=13 if guide.max_row == 1 else 11)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
