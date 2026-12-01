"""The worked example in docs/FORECASTING.md must be exactly what the engine produces today."""

from smartshop.reporting.forecast_example import EXAMPLE_SALES, worked_example_markdown


def test_doc_matches_engine(project_root):
    doc = (project_root / "docs" / "FORECASTING.md").read_text(encoding="utf-8")
    block = doc.split("<!-- worked-example:start -->\n")[1].split("<!-- worked-example:end -->")[0]
    assert block == worked_example_markdown(), "Run: python scripts/forecast_example.py --write"


def test_example_hand_checks():
    text = worked_example_markdown()
    assert sum(EXAMPLE_SALES.values()) == 761 and "761 / 12" in text           # MEAN working
    assert "(66 + 64 + 69) / 3" in text and "66.33" in text                      # MA3 working
    assert "median = 62, MAD = median|y − median| = 5.5" in text                # outlier working
    assert "| 1–4 (2025-10…2026-01) | 1 | 54.33 | 58 | -3.67 |" in text         # (48+55+60)/3 vs Feb 58
    assert "synthetic" in text
