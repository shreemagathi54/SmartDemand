"""Theme palettes meet WCAG contrast; data kinds are distinguishable without colour; every text size exists."""

import re
from pathlib import Path

import pytest

from smartshop.ui import charts
from smartshop.ui.explanations import FLAG_ADVICE, FLAG_TITLE
from smartshop.ui.palette import (DATA_KINDS, PALETTES, TEXT_PAIRS, TEXT_SIZES, THEMES, contrast, resolve,
                                  theme_options)


def test_contrast_formula_known_values():
    assert contrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert contrast("#777777", "#FFFFFF") == pytest.approx(4.48, abs=0.01)    # the classic "just fails" grey


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("fg,bg", TEXT_PAIRS)
def test_text_contrast_at_least_4_5(theme, fg, bg):
    assert contrast(resolve(theme, fg), resolve(theme, bg)) >= 4.5


@pytest.mark.parametrize("theme", THEMES)
def test_graphics_contrast_at_least_3(theme):
    bg = PALETTES[theme]["backgroundColor"]
    for kind in DATA_KINDS.values():
        assert contrast(kind.colors[theme], bg) >= 3.0, kind.key
    assert contrast(PALETTES[theme]["primaryColor"], bg) >= 3.0           # focus rings, radio dots, sliders


def test_data_kinds_never_rely_on_colour_alone():
    symbols = [k.symbol for k in DATA_KINDS.values()]
    labels = [k.label for k in DATA_KINDS.values()]
    assert len(set(symbols)) == len(symbols) and len(set(labels)) == len(labels)
    assert DATA_KINDS["forecast"].dash, "forecast line must be dashed, unlike actual sales"


def test_four_text_sizes_and_both_themes_produce_options():
    assert list(TEXT_SIZES) == ["Small", "Normal", "Large", "Extra large"]
    assert sorted(TEXT_SIZES.values()) == list(TEXT_SIZES.values())
    for theme in THEMES:
        opts = theme_options(theme, "Large")
        assert opts["theme.base"] == theme.lower() and opts["theme.baseFontSize"] == 18


def test_every_forecast_flag_has_a_title_and_advice(project_root):
    src = (project_root / "smartshop" / "forecasting" / "quality.py").read_text() + \
          (project_root / "smartshop" / "services" / "forecast_service.py").read_text()
    codes = set(re.findall(r'Flag\("([A-Z_]+)"', src))
    assert codes and codes <= set(FLAG_TITLE) and codes <= set(FLAG_ADVICE), codes - set(FLAG_ADVICE)


def test_charts_state_units_and_use_kind_colours():
    hist = [{"month": "2026-08", "quantity": 5, "source": "TRANSACTIONS"},
            {"month": "2026-09", "quantity": 7, "source": "MONTHLY_TOTAL"}]
    spec = charts.history_forecast_chart(hist, [{"month": "2026-10", "quantity": 6.0, "low": 4, "high": 8}], "Light").to_dict()
    text = str(spec)
    assert "Units per month" in text and "Month" in text
    for k in ("actual", "owner_total", "forecast"):
        assert DATA_KINDS[k].colors["Light"] in text and DATA_KINDS[k].label in text
    assert "strokeDash" in text
    trend = str(charts.sales_trend_chart(hist, "Dark").to_dict())
    assert "Units sold per month (all items)" in trend
    plan = str(charts.plan_chart([{"priority": 1, "sku": "A", "effective_qty": 10, "need_qty": 12, "urgency": "HIGH"}],
                                 "Dark").to_dict())
    assert DATA_KINDS["recommendation"].colors["Dark"] in plan and "Units" in plan


def test_streamlit_only_imported_by_app_and_ui(project_root):
    offenders = []
    for path in (project_root / "smartshop").rglob("*.py"):
        rel = path.relative_to(project_root / "smartshop")
        if rel.parts[0] == "ui":
            continue
        if re.search(r"^\s*(import streamlit|from streamlit)", path.read_text(encoding="utf-8"), re.M):
            offenders.append(str(rel))
    assert offenders == []
