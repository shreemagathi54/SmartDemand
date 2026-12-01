"""Upload data page (start here): one Excel workbook in, every other page filled from it.

Streamlit runs this file as the page; the functions above the last block draw its parts.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from common import ui as state
from common.core import format_inr, SmartShopError
from common.files import month_label
from common.ui import page_header, reset_selections
from dashboard import logic as ds
from data_upload import logic as up


# ================================================================== upload screens

def render_how_it_works() -> None:
    st.markdown("#### How it works")
    c = st.columns(3)
    c[0].markdown("**① Get the Excel file**  \nDownload the blank template, or the sample file to see a filled-in "
                  "example. It has three sheets: **Shop**, **Items** and **Sales**.")
    c[1].markdown("**② Fill it in**  \nOne row per item (stock, supplier, price) and your past sales — monthly "
                  "totals or one row per sale. Instructions are inside the file.")
    c[2].markdown("**③ Upload it here**  \nThe app checks every row, then builds the Dashboard, forecasts and a "
                  "purchase plan automatically. Nothing is saved until the check passes.")
    d1, d2, _ = st.columns([1, 1, 1])
    d1.download_button("Download blank template (.xlsx)", up.workbook(sample=False), "shop_data_template.xlsx",
                       type="primary", icon=":material/download:", width="stretch")
    d2.download_button("Download sample file to try", up.workbook(sample=True), "shop_data_sample.xlsx",
                       icon=":material/science:", width="stretch",
                       help="A made-up stationery shop with 10 items and 18 months of sales. Upload it unchanged "
                            "to see what every page looks like.")


def render_current(conn) -> None:
    """What the app built from the last uploaded file, with a link to each page."""
    src = up.current_source(state.get_paths())
    o = ds.overview(conn)
    st.success(f"Your shop is loaded from **{src['file'] or 'data entered by hand'}**"
               + (f" (uploaded {src['loaded_at']})" if src and src["loaded_at"] else "")
               + f": **{o['items']['active']} active items**.", icon=":material/check_circle:")
    st.markdown("#### What the app generated from your file")
    fc, plan, counts = o["forecast"], o["plan"], o["counts"]
    if src and not src["sales_rows"]:
        st.warning("**Your file had no sales figures**, so there are no forecasts or purchase suggestions yet — "
                   "only the item list. Add past sales to the file (item code, month, quantity sold) and upload it "
                   "again, or type them in on **Sales Data**.", icon=":material/warning:")
    cards = [
        ("dashboard/page.py", "Dashboard",
         f"{len(o['attention'])} item(s) need attention now ({counts[ds.OUT_OF_STOCK]} out of stock, "
         f"{counts[ds.BELOW_SAFETY]} below safety stock, {counts[ds.SHORT_NEXT_MONTH]} may run short next month)."),
        ("predictions/page.py", "Predictions",
         f"Forecast #{fc['run_id']}: the next 3 months from {month_label(fc['as_of_month'])} for every item — "
         f"{fc['tested']} checked against past months, {fc['untested']} with too little history to check, "
         f"{fc['no_data']} with no sales at all." if fc else "No forecast yet."),
        ("stock_optimizer/page.py", "Stock Optimizer",
         f"Purchase plan #{plan['run_id']}: buy {plan['buying']} item(s) for about {format_inr(plan['spend_paise'])}"
         + (f"; {plan['unmet']} item(s) could not be fully covered." if plan["unmet"] else ".")
         if plan else "No purchase plan: no item has a supplier and price on the Items sheet."),
        ("sales_data/page.py", "Sales Data", "Every sales figure from your Sales sheet, month by month, with charts."),
        ("reports/page.py", "Reports", "Excel/CSV downloads of everything above, plus backups."),
    ]
    for path, title, text in cards:
        a, b = st.columns([1, 3], vertical_alignment="center")
        a.page_link(path, label=title, icon=":material/arrow_forward:")
        b.write(text)


def render_upload() -> None:
    has_data = up.has_shop_data(state.get_paths())
    st.markdown("#### " + ("Upload a new file" if has_data else "Upload your shop's Excel file"))
    upload = st.file_uploader("Choose your Excel workbook (.xlsx) or a CSV file", type=["xlsx", "xlsm", "csv"],
                              key="shop_upload",
                              help="Any layout works if it has a header row with recognisable column names "
                                   "(e.g. Item name / SKU, Current stock, Month, Quantity sold).")
    if upload is None:
        return
    with st.spinner("Checking every sheet and row…"):
        parsed = up.read_workbook(upload.getvalue(), file_name=upload.name)

    st.markdown("**Step 1 — Check the file** (nothing is saved yet)")
    m = st.columns(5)
    m[0].metric("Items", len(parsed.items))
    m[1].metric("Suppliers", len(parsed.suppliers))
    m[2].metric("Sales rows", len(parsed.sales))
    months = parsed.months
    m[3].metric("Months of sales", len(months),
                help=f"{month_label(months[0])} to {month_label(months[-1])}" if months else None)
    m[4].metric("Problems", len(parsed.errors), delta=f"{len(parsed.warnings)} warning(s)" if parsed.warnings else None,
                delta_color="off")
    if parsed.found:
        st.markdown("**What the app found in your file:**\n" + "\n".join(f"- {f}" for f in parsed.found))
    if parsed.issues:
        st.dataframe(pd.DataFrame([{"Type": i.severity, "Sheet": i.sheet, "Row": i.row or "", "Column": i.column,
                                    "What is wrong": i.message} for i in parsed.issues]),
                     hide_index=True, width="stretch",
                     column_config={"What is wrong": st.column_config.TextColumn(width="large")})
    if parsed.errors:
        st.error("Please fix the **errors** listed above in Excel and upload the file again. Row numbers are the row "
                 "numbers you see in Excel. Nothing has been changed.", icon=":material/block:")
        return
    if parsed.notes:
        st.info("**What the app will assume:**\n" + "\n".join(f"- {n}" for n in parsed.notes), icon=":material/info:")
    with st.expander("Preview what was read from the file"):
        st.dataframe(pd.DataFrame([{"SKU": i.sku, "Item": f"{i.name} / {i.variant}", "Category": i.category,
                                    "Stock": i.stock, "Safety stock": i.safety, "Supplier": i.supplier or "—",
                                    "Unit cost": format_inr(i.cost_paise), "Pack size": i.pack} for i in parsed.items]),
                     hide_index=True, width="stretch")
        st.dataframe(pd.DataFrame([{"SKU": s.sku, "Month": s.month, "Date": s.day or "(monthly total)",
                                    "Quantity": s.quantity} for s in parsed.sales[:300]]),
                     hide_index=True, width="stretch")

    st.markdown("**Step 2 — Build the shop from this file**")
    st.caption("The app will save the items and sales, forecast the next 3 months for every item, and make a "
               "purchase plan. This takes a few seconds.")
    sure = True
    if has_data:
        sure = st.checkbox("Replace the shop's current data with this file (the current data is saved as a backup "
                           "first, and can be restored on Reports → Backup & restore)", key="upload_replace_ok")
    if not st.button("Build my shop from this file", type="primary", disabled=not sure, icon=":material/rocket_launch:"):
        return
    with st.status("Building your shop…", expanded=True) as status:
        try:
            result = up.build_shop(parsed, upload.name, state.get_paths(), progress=st.write)
        except SmartShopError as exc:
            status.update(label="Nothing was changed", state="error")
            st.error(f"{exc}  \nFix this in the file and upload it again. Your current data was not touched.")
            return
        status.update(label="Done — your shop is ready", state="complete")
    reset_selections()          # old selections point at records of the replaced database
    state.flash(f"Built from {upload.name}: {result.items} items, {result.sales_rows} sales rows over "
                f"{len(result.months)} month(s), forecast #{result.forecast.run_id}"
                + (f" and purchase plan #{result.plan.run_id}." if result.plan else "."))
    st.rerun()


# ================================================================== the page
if __name__ == "__main__":
    page_header("Upload data", "start here: one Excel file with your items and past sales builds every other page")
    if up.has_shop_data(state.get_paths()):
        with state.shop_connection() as conn:
            render_current(conn)
        st.divider()
        render_upload()
        st.divider()
        with st.expander("Need the template again?"):
            render_how_it_works()
    else:
        render_how_it_works()
        st.divider()
        render_upload()
