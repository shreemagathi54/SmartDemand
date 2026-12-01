"""Screen building blocks shared by every page: theme, colours, data mode, headers, tables, charts.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypeVar

import altair as alt
import pandas as pd
import streamlit as st

from common import __version__, APP_NAME
from common.config import AppPaths, DataMode
from common.core import DatabaseError, SmartShopError
from common.database import create_database, open_database, summarize


# ================================================================== palette
# Colour palettes, text sizes and data-kind styles (pure data + WCAG contrast maths; no Streamlit).
#
# Contrast targets (WCAG 2.1): normal text ≥ 4.5:1, chart marks and other graphics ≥ 3:1. They are
# checked by tests/unit/ui/test_palette.py, so a colour change that hurts readability fails a test.

TEXT_SIZES = {"Small": 14, "Normal": 16, "Large": 18, "Extra large": 20}      # base font size in px
DEFAULT_TEXT_SIZE = "Normal"
THEMES = ("Dark", "Light")
DEFAULT_THEME = "Dark"

# Streamlit theme options per theme. Alert colours are given as opaque pairs so contrast can be computed exactly.
PALETTES: dict[str, dict[str, str]] = {
    "Dark": {
        "base": "dark",
        "backgroundColor": "#0E1117",
        "secondaryBackgroundColor": "#1C2230",
        "textColor": "#F2F4F8",
        "primaryColor": "#2563C9",          # filled buttons carry white text
        "linkColor": "#8CC2FF",
        "borderColor": "#3A4253",
        "redTextColor": "#FF9B9B", "redBackgroundColor": "#3B1D22",
        "orangeTextColor": "#FFC27A", "orangeBackgroundColor": "#3A2A17",
        "yellowTextColor": "#FFE38A", "yellowBackgroundColor": "#36301A",
        "greenTextColor": "#86E3A8", "greenBackgroundColor": "#163525",
        "blueTextColor": "#9CCBFF", "blueBackgroundColor": "#172B45",
    },
    "Light": {
        "base": "light",
        "backgroundColor": "#FFFFFF",
        "secondaryBackgroundColor": "#F0F2F6",
        "textColor": "#14171F",
        "primaryColor": "#1F5FBF",
        "linkColor": "#0B4F9C",
        "borderColor": "#C3C8D2",
        "redTextColor": "#9E1C1F", "redBackgroundColor": "#FDECEC",
        "orangeTextColor": "#8A4300", "orangeBackgroundColor": "#FFF1E0",
        "yellowTextColor": "#6B4E00", "yellowBackgroundColor": "#FFF7D6",
        "greenTextColor": "#16612E", "greenBackgroundColor": "#E6F5EA",
        "blueTextColor": "#0B4A92", "blueBackgroundColor": "#E6F0FB",
    },
}

# Text/background pairs that must reach 4.5:1 in every theme.
TEXT_PAIRS = [("textColor", "backgroundColor"), ("textColor", "secondaryBackgroundColor"),
              ("linkColor", "backgroundColor"), ("#FFFFFF", "primaryColor"),
              ("redTextColor", "redBackgroundColor"), ("orangeTextColor", "orangeBackgroundColor"),
              ("yellowTextColor", "yellowBackgroundColor"), ("greenTextColor", "greenBackgroundColor"),
              ("blueTextColor", "blueBackgroundColor")]


@dataclass(frozen=True)
class DataKind:
    """How one kind of number is shown everywhere (chart colour + line style + symbol + words)."""
    key: str
    label: str
    symbol: str
    dash: tuple[int, ...]           # Altair strokeDash; () = solid
    colors: dict[str, str]          # theme -> colour
    meaning: str


# Chart colours: slots 1–3 (blue, orange, aqua) of the dataviz reference palette, stepped for each surface and
# validated together (all pairs) for colour-blind separation (ΔE ≥ 8) and normal vision (ΔE ≥ 15).
# Every kind also has its own symbol / line style and a text label, so colour is never the only cue.
DATA_KINDS = {
    "actual": DataKind("actual", "Actual sales (dated)", "●", (), {"Dark": "#3987E5", "Light": "#2A78D6"},
                       "Sales recorded one by one with a date — measured, not estimated."),
    "owner_total": DataKind("owner_total", "Owner's monthly total", "■", (), {"Dark": "#199E70", "Light": "#138A60"},
                            "A month's total typed in by the owner — reported, not itemised."),
    "forecast": DataKind("forecast", "Forecast", "◆", (6, 4), {"Dark": "#D95926", "Light": "#D4561F"},
                         "Estimated future demand from a tested method — not a guarantee."),
    "recommendation": DataKind("recommendation", "Purchase recommendation", "▲", (),
                               {"Dark": "#C98500", "Light": "#9A6A00"},
                               "Suggested quantity to buy, within budget and storage limits — the owner decides."),
    "estimate": DataKind("estimate", "Owner estimate", "◇", (2, 3), {"Dark": "#A3A8B8", "Light": "#5F6573"},
                         "A value the owner estimated (price list cost, safety stock, storage size)."),
}


def _channel(c: float) -> float:
    c /= 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def resolve(theme: str, name: str) -> str:
    return name if name.startswith("#") else PALETTES[theme][name]


def theme_options(theme: str, text_size: str) -> dict[str, object]:
    """The Streamlit `theme.*` options for a theme and text size."""
    opts: dict[str, object] = {f"theme.{k}": v for k, v in PALETTES[theme].items()}
    opts["theme.baseFontSize"] = TEXT_SIZES[text_size]
    return opts


# ================================================================== theme
# Theme and text-size controls.
#
# Streamlit has no public API to change the theme while the app runs. The documented `theme.*` config
# options are set through `st._config.set_option` and the page is rerun; Streamlit then re-sends the theme,
# so every widget, table and chart switches (verified in a real browser). This is the only private API
# used in the project; it is isolated here, Streamlit is pinned, and if it ever fails the app keeps its
# start-up theme and says so instead of crashing.
#
# The config is per server process. This is a single-user, single-PC app, so one browser's choice
# applying to the whole app is acceptable. A new browser tab starts from the current choice.

def current_appearance() -> tuple[str, str]:
    """(theme, text size) read from the live config, so all sessions agree."""
    try:
        base = st._config.get_option("theme.base")
        size = st._config.get_option("theme.baseFontSize")
    except Exception:                                    # pragma: no cover - private API changed
        return "Dark", DEFAULT_TEXT_SIZE
    theme = "Light" if base == "light" else "Dark"
    label = next((k for k, v in TEXT_SIZES.items() if v == size), DEFAULT_TEXT_SIZE)
    return theme, label


def apply_appearance(theme: str, text_size: str) -> bool:
    """Set the theme options; return True when something changed (the caller reruns)."""
    if theme not in PALETTES or text_size not in TEXT_SIZES:
        raise ValueError("unknown theme or text size")
    changed = False
    try:
        for key, value in theme_options(theme, text_size).items():
            if st._config.get_option(key) != value:
                st._config.set_option(key, value)
                if st._config.get_option(key) != value:      # did not take effect: never loop on reruns
                    raise RuntimeError(key)
                changed = True
    except Exception:                                    # private API changed or refused the value
        st.sidebar.caption("Appearance could not be changed in this Streamlit version; the start-up theme is used.")
        return False
    return changed


def ensure_appearance() -> None:
    """At start-up the config may hold only the base theme: apply the full checked palette once."""
    theme, size = current_appearance()
    if apply_appearance(theme, size):
        st.rerun()


def appearance_controls() -> None:
    theme, size = current_appearance()
    with st.sidebar.expander("Appearance", icon=":material/contrast:"):
        new_theme = st.radio("Theme", THEMES, index=THEMES.index(theme), horizontal=True, key="ui_theme")
        sizes = list(TEXT_SIZES)
        new_size = st.select_slider("Text size", sizes, value=size, key="ui_text_size",
                                    help="Changes the size of all text, tables and inputs.")
        if (new_theme, new_size) != (theme, size) and apply_appearance(new_theme, new_size):
            st.rerun()


# ================================================================== state
# Per-browser-session UI state: paths, the shop database connection, one-time form keys.
#
# State lives in st.session_state (one per browser session), never in module globals.
# A connection is opened per script run and always closed at the end of it.

T = TypeVar("T")
MODE_LABELS = {DataMode.REAL: "shop"}


def get_paths() -> AppPaths:
    if "app_paths" not in st.session_state:
        st.session_state["app_paths"] = AppPaths.from_env()
    return st.session_state["app_paths"]


def get_mode() -> DataMode:
    """The app works on one database: the shop's own records (there is no practice/demo data)."""
    return DataMode.REAL


# Session keys that survive a restore. Everything else (selected runs, plans, items, form drafts,
# manual method choices) refers to records of the database and is cleared when it is replaced.
APP_LEVEL_KEYS = {"app_paths", "flash_messages", "ui_theme", "ui_text_size"}


def reset_selections() -> None:
    """Forget every selection that refers to records of the current database (after a restore)."""
    for key in [k for k in st.session_state if k not in APP_LEVEL_KEYS]:
        del st.session_state[key]


@contextmanager
def shop_connection() -> Iterator[Any]:
    """Open the shop database for this run; on the very first start an empty one is created."""
    paths, mode = get_paths(), get_mode()
    db_path = paths.db_path(mode)
    try:
        if not db_path.exists():
            paths.ensure_dirs()
            create_database(db_path, mode, paths)
        with open_database(db_path, mode, paths) as conn:
            yield conn
    except DatabaseError as exc:
        st.error(f"Database problem: {exc}", icon=":material/error:")
        st.info("**Recovery:** open **Reports → Backup & restore** and restore the most recent backup. A copy of the "
                "current file is kept automatically before anything is replaced.", icon=":material/healing:")
        st.stop()


def submission_key(form: str) -> str:
    """One-time key for a form; a double-submitted form reuses it, so the change applies once."""
    return st.session_state.setdefault(f"submission_{form}", uuid.uuid4().hex)


def rotate_submission_key(form: str) -> None:
    st.session_state[f"submission_{form}"] = uuid.uuid4().hex


def flash(message: str) -> None:
    st.session_state.setdefault("flash_messages", []).append(message)


def show_flash() -> None:
    for message in st.session_state.pop("flash_messages", []):
        st.success(message)


def run_action(action: Callable[[], T], success: str | Callable[[T], str], form: str | None = None) -> T | None:
    """Run a service call; show a readable error instead of a traceback; refresh on success."""
    try:
        result = action()
    except SmartShopError as exc:
        st.error(str(exc))
        return None
    flash(success(result) if callable(success) else success)
    if form:
        rotate_submission_key(form)
    st.rerun()
    return result  # pragma: no cover (st.rerun interrupts)


# ================================================================== explanations
# Plain-language guidance shown next to data-quality warnings (text only; the rules live in forecasting).

FLAG_TITLE = {
    "NO_DATA": "No sales history",
    "INSUFFICIENT_HISTORY": "Short history",
    "ASSUMED_ZERO_MONTHS": "Months treated as zero",
    "INTERPOLATED_MONTHS": "Missing months estimated",
    "GAP_EXCLUDED": "Older months before a gap left out",
    "NEGATIVE_CLIPPED": "Negative quantities treated as zero",
    "CURRENT_MONTH_EXCLUDED": "Current month not used",
    "OLDER_HISTORY_IGNORED": "Only recent months used",
    "ALL_ZERO": "All months are zero",
    "INTERMITTENT": "Sells only now and then",
    "NO_RECENT_SALES": "No recent sales",
    "OUTLIERS": "Unusual months",
    "HIGH_VARIABILITY": "Sales vary a lot",
    "ITEM_PAUSED": "Item temporarily unavailable",
}

FLAG_ADVICE = {
    "NO_DATA": "Enter or import at least one complete month of sales for this item, then run the forecast again.",
    "INSUFFICIENT_HISTORY": "The forecast is a simple average and was not tested. Keep recording sales; testing "
                            "starts automatically once enough months exist.",
    "ASSUMED_ZERO_MONTHS": "If the item really sold nothing, no action is needed. If sales were not entered, "
                           "enter them on Sales Data and run the forecast again.",
    "INTERPOLATED_MONTHS": "The estimate comes from the months before and after (Newton interpolation). Enter the "
                           "real figures on Sales Data if you have them, or 0 if nothing was sold, and run again.",
    "GAP_EXCLUDED": "Information only. Fill the missing months on Sales Data if you have the figures.",
    "NEGATIVE_CLIPPED": "Check the sales entries for those months; a negative month usually means a typing error "
                        "or returns recorded as sales.",
    "CURRENT_MONTH_EXCLUDED": "Information only: a month is used once it is complete.",
    "OLDER_HISTORY_IGNORED": "Information only: forecasts use at most the latest 12 complete months.",
    "ALL_ZERO": "Check whether the item is still sold. Consider marking it Temporarily Unavailable or Discontinued.",
    "INTERMITTENT": "Treat month-by-month figures as rough. Safety stock matters more than the forecast here.",
    "NO_RECENT_SALES": "Demand may have stopped. Check before buying more; consider discontinuing the item.",
    "OUTLIERS": "Decide whether the unusual month will repeat (e.g. school reopening). The forecast keeps it.",
    "HIGH_VARIABILITY": "Expect large errors; look at the past-error range and keep a sensible safety stock.",
    "ITEM_PAUSED": "Forecast shown for planning only; the item is not bought while it is Temporarily Unavailable. "
                   "Change its availability on Shop Settings when it can be sold again.",
}


def flag_title(code: str) -> str:
    return FLAG_TITLE.get(code, code.replace("_", " ").title())


def flag_advice(code: str) -> str:
    return FLAG_ADVICE.get(code, "See the message for details.")


# ================================================================== components
# Reusable Streamlit components shared by every page (Phase 8): header, mode banner, legends,
# searchable tables, confirmations. Layout only — no business rules here.

# Page registry: (page file, relative to the project folder, title, icon, phase that implemented it, purpose).
PAGES = (
    ("data_upload/page.py", "Upload data", ":material/upload_file:", 12, "Start here: one Excel file with your items and sales builds every other page."),
    ("dashboard/page.py", "Dashboard", ":material/dashboard:", 8, "Stock status, items needing attention and the latest forecast and plan at a glance."),
    ("sales_data/page.py", "Sales Data", ":material/receipt_long:", 4, "Enter sales manually or import CSV/Excel files with validation."),
    ("predictions/page.py", "Predictions", ":material/trending_up:", 5, "Three-month demand forecasts with accuracy checks and limitations."),
    ("stock_optimizer/page.py", "Stock Optimizer", ":material/inventory_2:", 6, "Purchase recommendations within budget, storage and pack-size limits."),
    ("shop_settings/page.py", "Shop Settings", ":material/settings:", 3, "Products, variants, suppliers, stock, purchases and shop settings."),
    ("reports/page.py", "Reports", ":material/description:", 8, "Data exports and manual backups (full shop and academic reports: Phase 9)."),
)
# Sidebar sections (navigation groups) -> page files, in display order.
SECTIONS = {
    "Start here": ["data_upload/page.py"],
    "Shop": ["dashboard/page.py", "sales_data/page.py", "predictions/page.py", "stock_optimizer/page.py", "reports/page.py"],
    "Setup": ["shop_settings/page.py"],
}


def app_header() -> None:
    """Sidebar: identity and appearance. Shown on every page by app.py."""
    st.sidebar.markdown(f"**{APP_NAME}**  \nVersion {__version__}")
    appearance_controls()


# Plain-language guide per page: (one-line summary always shown, "how to read it" details in an expander).
PAGE_GUIDES = {
    "Dashboard": (
        "Your shop at a glance, worked out from the Excel file you uploaded: today's stock (Items sheet), past sales "
        "(Sales sheet), and the forecast and purchase plan the app made from them.",
        "- **The four numbers at the top:** how many items you sell, how many need attention, and which forecast and "
        "purchase plan are being used.\n"
        "- **Items needing attention:** items that are out of stock, below the safety stock you set, or likely to run "
        "out next month. The *Why* column explains each one in words.\n"
        "- **Units sold per month:** all items added together, so you can see busy and quiet months.\n"
        "- **Sales history and forecast for one item:** bars are what really sold; the dashed line is what the app "
        "expects to sell in the next 3 months; the shaded band shows how far off the forecast was on past months.\n"
        "- **Items that sell together:** items whose sales rise and fall at the same time — worth ordering together "
        "before busy months.\n"
        "- **Stock status of all items:** the full list, searchable, with a CSV download."),
    "Sales Data": (
        "Every sales figure from your Sales sheet, one cell per item per month. You can also add or correct sales here.",
        "- **Monthly overview:** **D** means the month was added up from dated sales, **M** means a monthly total "
        "you gave. A month never uses both, so nothing is counted twice.\n"
        "- **Enter sales / Corrections:** for small changes. For big changes, edit your Excel file and upload it "
        "again on **Upload data**.\n"
        "- **Import / Export:** add more sales from a file, or download what is saved."),
    "Predictions": (
        "How many of each item the app expects you to sell in each of the next 3 months, and how much to trust it.",
        "- **How it works:** for every item the app tries 5 simple methods (last month repeated, average of all "
        "months, 3-month moving average, exponential smoothing, straight-line trend). It tests each one on months whose real sales it already knows, and keeps the one that "
        "was **least wrong**.\n"
        "- **Tested / Untested:** *tested* items had at least 6 months of sales, so accuracy could be checked. "
        "*Untested* items have a simple average only.\n"
        "- **Error numbers (MAE, WAPE…):** how many units, or what percentage, the method was off by on past months. "
        "Smaller is better.\n"
        "- **Warnings:** plain-language notes such as *missing months* or *sales vary a lot* — the forecast is still "
        "made, but treat it with more care.\n"
        "- A new forecast was made automatically from your file. Press **Run forecast now** to make another one."),
    "Stock Optimizer": (
        "What to buy now, and how much, so you don't run out — within your budget, storage space and the supplier's "
        "pack sizes. These are suggestions; you decide.",
        "- **How the quantity is worked out:** expected sales until the next purchase + safety stock − stock you have "
        "− stock already on order, rounded up to whole packs and the supplier's minimum order.\n"
        "- **Urgency:** *Critical* items are at or would fall below safety stock before the supplier can deliver; "
        "*High* items could sell out before the next order; *Normal* items are only short of their safety buffer. "
        "Money and space go to Critical items first, then High, then Normal — until the budget or storage runs out.\n"
        "- **Unmet need:** items that could not be fully bought, with the reason (budget, storage, no supplier).\n"
        "- **Overrides:** change any quantity; the app keeps the original next to yours and warns if a limit is broken.\n"
        "- A plan was made automatically from your file using the budget and storage on its Shop sheet. Create a new "
        "plan here to try a different budget."),
    "Shop Settings": (
        "The items, suppliers, prices and stock that came from your Excel file. You can edit single values here.",
        "- To change many things at once, edit the Excel file and upload it again on **Upload data**.\n"
        "- After changing stock or prices here, make a new plan on **Stock Optimizer** so it uses the new values."),
    "Reports": (
        "Download everything as Excel or CSV, see the history of every change, and make or restore backups.",
        "- Every upload of a new Excel file keeps the previous data as a backup, listed under **Backup & restore**."),
}


def shop_has_items() -> bool:
    """True when the shop database holds at least one item (read-only check; never raises)."""
    db = get_paths().db_path(get_mode())
    return db.is_file() and bool(summarize(db).get("variant"))


def page_header(title: str, purpose: str) -> None:
    """Title, one-line purpose and a plain-language guide at the top of the page itself."""
    st.title(title)
    st.caption(f"{APP_NAME} · {purpose}")
    show_flash()
    if title != "Upload data" and not shop_has_items():
        st.warning("**No shop data yet.** Start by uploading your Excel file — every page is built from it.",
                   icon=":material/upload_file:")
        st.page_link("data_upload/page.py", label="Go to Upload data", icon=":material/arrow_forward:")
    if title in PAGE_GUIDES:
        summary, details = PAGE_GUIDES[title]
        st.info(summary, icon=":material/lightbulb:")
        with st.expander("How to read this page"):
            st.markdown(details)


def data_kind_legend(kinds: Sequence[str]) -> None:
    """Explain the kinds of numbers on this page with symbol + words (never colour alone)."""
    parts = [f"{DATA_KINDS[k].symbol} **{DATA_KINDS[k].label}** — {DATA_KINDS[k].meaning}" for k in kinds]
    with st.expander("What the numbers on this page are", icon=":material/info:"):
        st.markdown("\n".join(f"- {p}" for p in parts))


def filter_frame(df: pd.DataFrame, text: str = "", selections: dict[str, Sequence] | None = None) -> pd.DataFrame:
    """Rows whose text contains `text` (any column, case-insensitive) and whose filter columns match (pure)."""
    out = df
    if text and text.strip():
        needle = text.strip().lower()
        mask = out.astype(str).apply(lambda col: col.str.lower().str.contains(needle, regex=False)).any(axis=1)
        out = out[mask]
    for col, chosen in (selections or {}).items():
        if chosen:
            out = out[out[col].astype(str).isin([str(c) for c in chosen])]
    return out


def searchable_table(df: pd.DataFrame, key: str, *, filters: Sequence[str] = (), search_label: str = "Search",
                     download_name: str | None = None, column_config: dict | None = None, height: int | str = "auto") -> pd.DataFrame:
    """Search box + per-column filters + row count + table (+ optional CSV of the filtered rows)."""
    if df.empty:
        st.info("Nothing to show yet.")
        return df
    cols = st.columns([2] + [1] * len(filters)) if filters else [st.container()]
    text = cols[0].text_input(search_label, key=f"{key}_search", placeholder="Type to filter rows…")
    selections = {}
    for i, col in enumerate(filters, start=1):
        options = sorted(df[col].dropna().astype(str).unique().tolist())
        selections[col] = cols[i].multiselect(col, options, key=f"{key}_f_{col}", placeholder="All")
    shown = filter_frame(df, text, selections)
    st.caption(f"Showing {len(shown)} of {len(df)} row(s).")
    st.dataframe(shown, hide_index=True, width="stretch", column_config=column_config, height=height)
    if download_name and not shown.empty:
        st.download_button("Download these rows (CSV)", shown.to_csv(index=False).encode("utf-8-sig"),
                           file_name=download_name, mime="text/csv", key=f"{key}_dl")
    return shown


def confirm_gate(key: str, statement: str, *, typed: str | None = None) -> bool:
    """A confirmation the user must give before a destructive or irreversible button is enabled.

    `typed`: require typing this exact text (for deletions); otherwise a tick box with `statement`.
    """
    if typed is not None:
        value = st.text_input(f"{statement} Type **{typed}** to confirm.", key=f"{key}_typed")
        return value.strip() == typed
    return st.checkbox(statement, key=f"{key}_ok")


def explain_unavailable(what: str, why: str, next_step: str) -> None:
    """Standard message when a result cannot be shown: what, why, and what to do next."""
    st.info(f"**{what} is not available.** {why}  \n**Next step:** {next_step}", icon=":material/help:")


def placeholder_page(title: str, phase: int, purpose: str) -> None:
    """Honest placeholder: says what the page will do and when; shows no fake data."""
    st.title(title)
    st.caption(APP_NAME)
    st.write(purpose)
    st.warning(f"Not implemented yet — planned for Phase {phase}. "
               "This page intentionally shows no sample figures.")


# ================================================================== charts
# Chart builders (Altair, which ships with Streamlit). Each returns a chart object; pages decide where to show it.
#
# Conventions: one y-axis with a title that states the unit; months on the x-axis; every data kind
# keeps its colour, symbol and line style from palette.DATA_KINDS; tooltips on every mark; a legend whenever
# two or more kinds are shown. Charts never compute business numbers — they draw what services return.

def month_label(month: str) -> str:
    """'2026-03' -> 'Mar 2026' (short, so axis labels do not collide)."""
    y, m = month.split("-")
    return f"{datetime(int(y), int(m), 1):%b %Y}"


SOURCE_KIND = {"TRANSACTIONS": "actual", "MONTHLY_TOTAL": "owner_total"}
HEIGHT = 300


def _scale(theme: str, kinds: list[str]) -> alt.Scale:
    return alt.Scale(domain=[DATA_KINDS[k].label for k in kinds], range=[DATA_KINDS[k].colors[theme] for k in kinds])


def _base_config(chart: alt.Chart, theme: str, height: int = HEIGHT) -> alt.Chart:
    p = PALETTES[theme]
    return (chart.properties(height=height)
            .configure_axis(labelColor=p["textColor"], titleColor=p["textColor"], gridColor=p["borderColor"],
                            gridOpacity=0.5, domainColor=p["borderColor"], labelFontSize=12, titleFontSize=13)
            .configure_legend(labelColor=p["textColor"], titleColor=p["textColor"], orient="top", labelFontSize=12,
                              titleFontSize=12, symbolSize=120)
            .configure_view(strokeWidth=0))


def history_forecast_chart(history: list[dict[str, Any]], forecast: list[dict[str, Any]], theme: str) -> alt.Chart:
    """Monthly sales as bars (dated sales vs owner's monthly total) and the forecast as a dashed line with its
    past-error range as a light band."""
    hist = pd.DataFrame([{"Month": month_label(h["month"]), "month": h["month"], "Units": h["quantity"],
                          "Kind": DATA_KINDS[SOURCE_KIND[h["source"]]].label} for h in history])
    fc = pd.DataFrame([{"Month": month_label(f["month"]), "month": f["month"], "Units": round(f["quantity"], 1),
                        "Low": f["low"], "High": f["high"], "Kind": DATA_KINDS["forecast"].label} for f in forecast])
    kinds = [k for k in ("actual", "owner_total") if not hist.empty and DATA_KINDS[k].label in set(hist["Kind"])]
    if not fc.empty:
        kinds.append("forecast")
    order = sorted(set(hist.get("month", pd.Series(dtype=str))) | set(fc.get("month", pd.Series(dtype=str))))
    x = alt.X("Month:N", sort=[month_label(m) for m in order], title="Month", axis=alt.Axis(labelAngle=-40))
    y_title = "Units per month"
    colour = alt.Color("Kind:N", scale=_scale(theme, kinds), title="")
    layers = []
    if not hist.empty:
        layers.append(alt.Chart(hist).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, width={"band": 0.7})
                      .encode(x=x, y=alt.Y("Units:Q", title=y_title), color=colour,
                              tooltip=[alt.Tooltip("Month:N"), alt.Tooltip("Units:Q", title="Units sold"),
                                       alt.Tooltip("Kind:N", title="Source")]))
    if not fc.empty:
        f_col = DATA_KINDS["forecast"].colors[theme]
        ranged = fc.dropna(subset=["Low", "High"])
        if not ranged.empty:
            layers.append(alt.Chart(ranged).mark_area(opacity=0.18, color=f_col)
                          .encode(x=x, y=alt.Y("Low:Q", title=y_title), y2="High:Q",
                                  tooltip=[alt.Tooltip("Month:N"), alt.Tooltip("Low:Q", title="Past-error range low"),
                                           alt.Tooltip("High:Q", title="Past-error range high")]))
        layers.append(alt.Chart(fc).mark_line(strokeDash=list(DATA_KINDS["forecast"].dash), strokeWidth=2,
                                              point=alt.OverlayMarkDef(shape="diamond", size=90, filled=True))
                      .encode(x=x, y=alt.Y("Units:Q", title=y_title), color=colour,
                              tooltip=[alt.Tooltip("Month:N"), alt.Tooltip("Units:Q", title="Forecast units"),
                                       alt.Tooltip("Low:Q", title="Range low"), alt.Tooltip("High:Q", title="Range high")]))
    return _base_config(alt.layer(*layers), theme)


def sales_trend_chart(trend: list[dict[str, Any]], theme: str) -> alt.Chart:
    """Total units per month, stacked by source (dated sales vs owner's monthly totals)."""
    df = pd.DataFrame([{"Month": month_label(r["month"]), "month": r["month"], "Units": r["quantity"],
                        "Kind": DATA_KINDS[SOURCE_KIND[r["source"]]].label} for r in trend])
    kinds = [k for k in ("actual", "owner_total") if DATA_KINDS[k].label in set(df["Kind"])]
    order = [month_label(m) for m in sorted(set(df["month"]))]
    chart = (alt.Chart(df).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, stroke=PALETTES[theme]["backgroundColor"],
                                    strokeWidth=2, width={"band": 0.7})
             .encode(x=alt.X("Month:N", sort=order, title="Month", axis=alt.Axis(labelAngle=-40)),
                     y=alt.Y("sum(Units):Q", title="Units sold per month (all items)"),
                     color=alt.Color("Kind:N", scale=_scale(theme, kinds), title=""),
                     order=alt.Order("Kind:N"),
                     tooltip=[alt.Tooltip("Month:N"), alt.Tooltip("Kind:N", title="Source"),
                              alt.Tooltip("Units:Q", title="Units")]))
    return _base_config(chart, theme)


def plan_chart(lines: list[dict[str, Any]], theme: str, limit: int = 15) -> alt.Chart:
    """Per item with a need or a purchase: quantity the plan buys (bars) against the quantity needed (tick)."""
    rows = sorted((ln for ln in lines if ln["effective_qty"] or ln["need_qty"]), key=lambda ln: ln["priority"])[:limit]
    df = pd.DataFrame([{"Item": ln["sku"], "To buy": ln["effective_qty"], "Needed": ln["need_qty"],
                        "Urgency": ln["urgency"]} for ln in rows])
    rec, est = DATA_KINDS["recommendation"], DATA_KINDS["estimate"]
    y = alt.Y("Item:N", sort=[r["Item"] for r in df.to_dict("records")], title="Item (highest priority first)")
    bars = (alt.Chart(df).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, color=rec.colors[theme], height={"band": 0.6})
            .encode(x=alt.X("To buy:Q", title="Units"), y=y,
                    tooltip=["Item", alt.Tooltip("To buy:Q", title="Recommended units"),
                             alt.Tooltip("Needed:Q", title="Units needed for target"), "Urgency"]))
    ticks = (alt.Chart(df).mark_tick(color=est.colors[theme], thickness=3, size=18)
             .encode(x="Needed:Q", y=y, tooltip=["Item", alt.Tooltip("Needed:Q", title="Units needed for target")]))
    return _base_config(bars + ticks, theme, height=max(120, 34 * len(rows)))   # one readable row per item
