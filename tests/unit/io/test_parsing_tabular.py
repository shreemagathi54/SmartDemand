"""Raw file reading (stage 1) and cell parsers."""

from datetime import date, datetime

import pytest

from smartshop.core.errors import ValidationError
from smartshop.io import parsing as p
from smartshop.io import tabular as t


# ---------------------------------------------------------------- dates
@pytest.mark.parametrize("value, expected", [
    ("2026-03-05", date(2026, 3, 5)), ("05-03-2026", date(2026, 3, 5)), ("5/3/2026", date(2026, 3, 5)),
    ("05.03.2026", date(2026, 3, 5)), ("05-Mar-2026", date(2026, 3, 5)), ("2026-03-05 14:30:00", date(2026, 3, 5)),
    (datetime(2026, 3, 5, 9, 0), date(2026, 3, 5)), (date(2026, 3, 5), date(2026, 3, 5)),
    (46086, date(2026, 3, 5)),           # Excel serial number
])
def test_dates_accepted(value, expected):
    assert p.parse_date(value) == expected


@pytest.mark.parametrize("value, reason", [
    ("", "missing"), (None, "missing"), ("2026-02-30", "not a real calendar date"),
    ("08/31/2026", "not a real calendar date"),          # US month-first is not accepted
    ("yesterday", "not a recognised date"), (12.5, "not a date"), (5, "not a date"),
])
def test_dates_rejected(value, reason):
    with pytest.raises(ValueError, match=reason):
        p.parse_date(value)


@pytest.mark.parametrize("value, expected", [
    ("2026-03", "2026-03"), ("2026/3", "2026-03"), ("03-2026", "2026-03"), ("Mar-2026", "2026-03"),
    ("March 2026", "2026-03"), (datetime(2026, 3, 1), "2026-03"), ("2026-03-17", "2026-03"),
])
def test_months_accepted(value, expected):
    assert p.parse_month(value) == expected


@pytest.mark.parametrize("value", ["2026-13", "13-2026", "Mrz-2026", "", "soon"])
def test_months_rejected(value):
    with pytest.raises(ValueError):
        p.parse_month(value)


@pytest.mark.parametrize("value, allow_zero, expected", [
    ("12", False, 12), (12, False, 12), (12.0, False, 12), ("1,200", False, 1200), ("12.00", False, 12), ("0", True, 0),
])
def test_quantities_accepted(value, allow_zero, expected):
    assert p.parse_quantity(value, allow_zero) == expected


@pytest.mark.parametrize("value, allow_zero, reason", [
    ("2.5", False, "not a whole number"), (2.5, False, "not a whole number"), ("two", False, "not a number"),
    ("-3", False, "negative"), ("0", False, "at least 1"), ("", False, "missing"), (None, True, "missing"),
    (True, False, "whole number"), ("99999999", False, "unrealistically large"),
])
def test_quantities_rejected(value, allow_zero, reason):
    with pytest.raises(ValueError, match=reason):
        p.parse_quantity(value, allow_zero)


def test_prices():
    assert p.parse_optional_price_paise("10.50") == 1050
    assert p.parse_optional_price_paise("₹1,250") == 125000
    assert p.parse_optional_price_paise("") is None
    for bad in ("abc", "-1", "1.005"):
        with pytest.raises(ValueError):
            p.parse_optional_price_paise(bad)


# ---------------------------------------------------------------- reading files
def test_csv_keeps_raw_values_and_row_numbers():
    table = t.read_csv(b"\xef\xbb\xbfsku,date,quantity\n\nGP-1, 2026-01-05 ,3\n,,\nGP-2,2026-01-06,4\n")
    assert table.headers == ["sku", "date", "quantity"]
    assert [r.row_number for r in table.rows] == [3, 5]       # blank lines skipped, numbering kept
    assert table.rows[0].values == {"sku": "GP-1", "date": " 2026-01-05 ", "quantity": "3"}   # untouched
    assert table.blank_rows_skipped == 2


def test_csv_cp1252_and_semicolons():
    table = t.read_csv("sku;note\nGP-1;café\n".encode("cp1252"))
    assert table.rows[0].values == {"sku": "GP-1", "note": "café"}


def test_csv_tamil_text_utf8():
    table = t.read_csv("sku,name\nNB-1,ரூல்டு நோட்டு\n".encode("utf-8"))
    assert table.rows[0].values["name"] == "ரூல்டு நோட்டு"


@pytest.mark.parametrize("data, msg", [
    (b"", "empty"), (b"\n\n  \n", "empty"), (b",,\n  ,\n", "empty"), (b"sku,SKU\nA,B\n", "more than once"),
])
def test_csv_structural_problems(data, msg):
    with pytest.raises(ValidationError, match=msg):
        t.read_csv(data)


def test_extra_cells_beyond_headers_are_kept_for_reporting():
    table = t.read_csv(b"sku,quantity\nGP-1,3,surprise\n")
    assert table.rows[0].values["__extra__"] == ["surprise"]


def test_size_limit():
    with pytest.raises(ValidationError, match="larger than"):
        t.read_csv(b"x" * (t.MAX_FILE_BYTES + 1))


def test_xlsx_roundtrip_types():
    data = t.write_xlsx(["sku", "date", "quantity"], [["GP-1", date(2026, 3, 5), 4]])
    table = t.read_xlsx(data)
    row = table.rows[0].values
    assert row["sku"] == "GP-1" and row["quantity"] == 4
    assert p.parse_date(row["date"]) == date(2026, 3, 5)      # Excel gives a real datetime


def test_bad_xlsx_and_unsupported_types():
    with pytest.raises(ValidationError, match="not a readable Excel"):
        t.read_xlsx(b"PK\x03\x04 definitely not a workbook")
    with pytest.raises(ValidationError, match="old .xls format"):
        t.read_table("sales.xls", b"x")
    with pytest.raises(ValidationError, match="unsupported"):
        t.read_table("sales.pdf", b"x")


def test_export_neutralises_formula_injection():
    data = t.write_csv(["name"], [["=HYPERLINK(\"http://x\")"], ["+1"], ["normal"]])
    text = data.decode("utf-8-sig")
    assert "'=HYPERLINK" in text and "'+1" in text and "\r\nnormal" in text
