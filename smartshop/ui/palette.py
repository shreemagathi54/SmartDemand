"""Colour palettes, text sizes and data-kind styles (pure data + WCAG contrast maths; no Streamlit).

Contrast targets (WCAG 2.1): normal text ≥ 4.5:1, chart marks and other graphics ≥ 3:1. They are
checked by tests/unit/ui/test_palette.py, so a colour change that hurts readability fails a test.
"""

from __future__ import annotations

from dataclasses import dataclass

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
# validated together (all pairs) for colour-blind separation (ΔE ≥ 8) and normal vision (ΔE ≥ 15) — D-059.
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
