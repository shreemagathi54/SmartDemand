"""Money parsing/formatting and input validators."""

from datetime import date

import pytest

from smartshop.core import money, validation as v
from smartshop.core.errors import ValidationError


@pytest.mark.parametrize("text, paise", [
    ("8.50", 850), ("8.5", 850), ("₹1,250.75", 125075), ("Rs. 12", 1200), (0, 0), ("0.01", 1), ("8.500", 850),
])
def test_parse_rupees_valid(text, paise):
    assert money.parse_rupees("Cost", text) == paise


@pytest.mark.parametrize("text, msg", [
    ("", "enter an amount"), ("abc", "not a valid"), ("-5", "negative"), ("8.505", "2 decimal"),
    ("nan", "not a valid"), ("Infinity", "not a valid"), ("999999999999", "unrealistically large"),
])
def test_parse_rupees_invalid(text, msg):
    with pytest.raises(ValidationError, match=msg):
        money.parse_rupees("Cost", text)


def test_zero_can_be_disallowed():
    with pytest.raises(ValidationError, match="greater than zero"):
        money.parse_rupees("Cost", "0", allow_zero=False)


def test_floats_do_not_drift():
    assert money.parse_rupees("a", "0.10") + money.parse_rupees("b", "0.20") == 30


@pytest.mark.parametrize("text, bp", [("18", 1800), ("12.5%", 1250), ("0", 0), ("", 0), ("100", 10000)])
def test_parse_percent(text, bp):
    assert money.parse_percent_bp("GST", text) == bp


@pytest.mark.parametrize("text", ["-1", "100.01", "abc", "5.555"])
def test_parse_percent_invalid(text):
    with pytest.raises(ValidationError):
        money.parse_percent_bp("GST", text)


@pytest.mark.parametrize("paise, text", [
    (0, "₹0.00"), (5, "₹0.05"), (12345, "₹123.45"), (123456, "₹1,234.56"),
    (12345678, "₹1,23,456.78"), (1234567890, "₹1,23,45,678.90"), (-150, "-₹1.50"), (None, "—"),
])
def test_format_inr_indian_grouping(paise, text):
    assert money.format_inr(paise) == text


def test_gst_inclusive_rounds_half_up():
    assert money.gst_inclusive(850, 1800) == 1003      # 10.03
    assert money.gst_inclusive(10, 500) == 11          # 10.5 -> 11
    assert money.gst_inclusive(5, 500) == 5            # 5.25 -> 5


def test_text_trims_and_collapses_spaces():
    assert v.text("Name", "  Gel   pen ") == "Gel pen"
    with pytest.raises(ValidationError, match="cannot be blank"):
        v.text("Name", "   ")
    with pytest.raises(ValidationError, match="at most 5"):
        v.text("Name", "abcdef", max_len=5)


def test_sku_normalised_and_restricted():
    assert v.sku("SKU", " gp blu 05 ") == "GP-BLU-05"
    with pytest.raises(ValidationError, match="letters, digits"):
        v.sku("SKU", "GP#1")


@pytest.mark.parametrize("value", ["12.5", 12.5, "ten", True, None, "1e3"])
def test_integer_rejects_non_whole_numbers(value):
    with pytest.raises(ValidationError):
        v.integer("Qty", value)


def test_integer_bounds_and_strings():
    assert v.integer("Qty", " 1,200 ") == 1200
    assert v.integer("Qty", 7.0) == 7
    with pytest.raises(ValidationError, match="at least 0"):
        v.integer("Qty", -1, minimum=0)


def test_dates():
    assert v.iso_date("D", "2026-01-05") == "2026-01-05"
    with pytest.raises(ValidationError, match="not a valid date"):
        v.iso_date("D", "05/01/2026")
    with pytest.raises(ValidationError, match="future"):
        v.iso_date("D", "2026-12-01", today=date(2026, 10, 12))


def test_litres_from_dimensions():
    assert v.litres_from_cm(30, 20, 10) == 6.0      # 6000 cm³ = 6 L
    with pytest.raises(ValidationError):
        v.litres_from_cm(0, 20, 10)
