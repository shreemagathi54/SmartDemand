"""Chart builders (Altair, which ships with Streamlit). Each returns a chart object; pages decide where to show it.

Conventions (D-059): one y-axis with a title that states the unit; months on the x-axis; every data kind
keeps its colour, symbol and line style from palette.DATA_KINDS; tooltips on every mark; a legend whenever
two or more kinds are shown. Charts never compute business numbers — they draw what services return.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import altair as alt
import pandas as pd

from smartshop.ui.palette import DATA_KINDS, PALETTES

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
