"""Sales import: preview, validation report, conflicts, duplicates, rollback, export round trip."""

from datetime import date
from pathlib import Path

import pytest

from smartshop.db.database import create_database
from smartshop.db.connection import connect
from smartshop.config import DataMode
from smartshop.io import tabular
from smartshop.services import import_service as imp
from smartshop.services import sales_export as exp
from smartshop.services import sales_service as sales
from smartshop.services.import_service import MT, TX, ImportBlockedError
from tests.unit.services.conftest import count

TODAY = date(2026, 10, 12)
FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sales"


def fixture(name: str) -> bytes:
    return (FIX / name).read_bytes()


def series(conn, variant=None):
    return [(r["sku"], r["month"], r["quantity"], r["source"]) for r in sales.monthly_series(conn, variant)]


def issues_by_row(pv):
    out = {}
    for i in pv.issues:
        out.setdefault(i.row_number, []).append((i.severity, i.column))
    return out


# ---------------------------------------------------------------- valid imports
def test_valid_transactions_csv_preview_then_commit(conn, shop):
    pv = imp.preview_import(conn, TX, "aug.csv", fixture("transactions_valid.csv"), today=TODAY)
    assert pv.errors == [] and pv.can_commit and len(pv.rows) == 4
    assert pv.column_map == {"sku": "sku", "date": "date", "quantity": "quantity", "unit_price": "unit_price"}
    assert count(conn, "sales_transaction") == 0                     # preview writes nothing
    res = imp.commit_import(conn, TX, "aug.csv", fixture("transactions_valid.csv"), today=TODAY)
    assert (res.inserted, res.replaced) == (4, 0)
    assert series(conn) == [("GP-BLK-05", "2026-08", 6, "TRANSACTIONS"),
                            ("GP-BLU-05", "2026-08", 6, "TRANSACTIONS"), ("GP-BLU-05", "2026-09", 3, "TRANSACTIONS")]
    rows = conn.execute("SELECT source_row, import_batch_id, unit_price_paise FROM sales_transaction ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [(2, res.batch_id, 1000), (3, res.batch_id, None),
                                        (4, res.batch_id, 1050), (5, res.batch_id, 1000)]   # source preserved
    assert conn.execute("SELECT action FROM audit_log WHERE entity = 'import_batch'").fetchone()[0] == "IMPORT"


def test_aliases_and_semicolon_csv(conn, shop):
    pv = imp.preview_import(conn, TX, "pos.csv", fixture("transactions_semicolon_aliases.csv"), today=TODAY)
    assert pv.column_map == {"sku": "Item Code", "date": "Bill Date", "quantity": "Qty", "unit_price": None}
    assert pv.can_commit and len(pv.rows) == 2


def test_valid_monthly_csv(conn, shop):
    imp.commit_import(conn, MT, "totals.csv", fixture("monthly_valid.csv"), today=TODAY)
    assert series(conn) == [("GP-BLK-05", "2026-07", 0, "MONTHLY_TOTAL"),
                            ("GP-BLU-05", "2026-05", 40, "MONTHLY_TOTAL"), ("GP-BLU-05", "2026-06", 38, "MONTHLY_TOTAL")]


@pytest.mark.parametrize("encoding, note", [("utf-8-sig", "UTF-8 with BOM (Excel 'CSV UTF-8')"),
                                            ("cp1252", "Excel 'CSV (Comma delimited)' on Windows")])
def test_excel_saved_csv_encodings_through_the_import_service(conn, shop, encoding, note):
    """ACCEPTANCE P4 (Phase 10): BOM and Windows-1252 files go through the whole import, not just the parser."""
    text = ("SKU,Sale Date,Qty,Rate,Remarks\r\nGP-BLU-05,03/08/2026,4,10.50,café order\r\n"
            "GP-BLK-05,04/08/2026,2,9,naïve\r\n")                    # é/ï: byte 0xE9/0xEF is invalid UTF-8
    data = text.encode(encoding)
    assert (encoding == "cp1252") == (b"\xe9" in data)
    pv = imp.preview_import(conn, TX, "excel.csv", data, today=TODAY)
    assert pv.can_commit and pv.column_map["sku"] == "SKU", (note, [i.message for i in pv.errors])
    assert imp.commit_import(conn, TX, "excel.csv", data, today=TODAY).inserted == 2
    assert series(conn) == [("GP-BLK-05", "2026-08", 2, "TRANSACTIONS"), ("GP-BLU-05", "2026-08", 4, "TRANSACTIONS")]


def test_excel_import_with_real_dates(conn, shop):
    data = tabular.write_xlsx(["SKU", "Sale Date", "Qty"], [["GP-BLU-05", date(2026, 8, 3), 4],
                                                            ["GP-BLK-05", date(2026, 8, 4), 2.0]])
    res = imp.commit_import(conn, TX, "aug.xlsx", data, today=TODAY)
    assert res.inserted == 2
    assert series(conn) == [("GP-BLK-05", "2026-08", 2, "TRANSACTIONS"), ("GP-BLU-05", "2026-08", 4, "TRANSACTIONS")]


def test_explicit_column_mapping(conn, shop):
    data = b"code,day,sold\nGP-BLU-05,2026-08-03,4\n"
    pv = imp.preview_import(conn, TX, "x.csv", data, today=TODAY)
    assert not pv.can_commit and {i.column for i in pv.errors} == {"Sale date", "Quantity"}  # "code" is a SKU alias
    cmap = {"sku": "code", "date": "day", "quantity": "sold", "unit_price": None}
    assert imp.preview_import(conn, TX, "x.csv", data, column_map=cmap, today=TODAY).can_commit


# ---------------------------------------------------------------- malformed files
def test_malformed_rows_reported_individually_and_nothing_saved(conn, shop):
    data = fixture("transactions_malformed.csv")
    pv = imp.preview_import(conn, TX, "bad.csv", data, today=TODAY)
    rows = issues_by_row(pv)
    expected = {3: "SKU", 4: "Sale date", 5: "Quantity", 6: "Quantity", 7: "Quantity", 8: "Quantity", 9: "SKU",
                10: "Sale date", 11: "Sale date", 12: "Sale date", 13: "Unit price"}
    for row, column in expected.items():
        assert ("ERROR", column) in rows[row], (row, rows.get(row))
    assert 2 not in rows and 15 not in rows                       # the two good rows
    assert pv.blank_rows_skipped == 1 and len(pv.rows) == 2 and not pv.can_commit
    with pytest.raises(ImportBlockedError, match="11 error"):
        imp.commit_import(conn, TX, "bad.csv", data, today=TODAY)
    assert count(conn, "sales_transaction") == 0 and count(conn, "import_batch") == 0


def test_error_report_is_readable_csv(conn, shop):
    pv = imp.preview_import(conn, TX, "bad.csv", fixture("transactions_malformed.csv"), today=TODAY)
    report = tabular.read_csv(imp.issues_report_csv(pv))
    assert report.headers == ["Row", "Severity", "Column", "Problem", "Value in file"]
    first = report.rows[0].values
    assert first["Row"] == "3" and first["Column"] == "SKU" and "NO-SUCH-SKU" in first["Problem"]
    assert any(r.values["Value in file"] == "two" for r in report.rows)


def test_missing_columns_give_guidance(conn, shop):
    pv = imp.preview_import(conn, TX, "x.csv", fixture("transactions_missing_columns.csv"), today=TODAY)
    msgs = " ".join(i.message for i in pv.errors)
    assert "required column not found" in msgs and "'sku'" in msgs and "'date'" in msgs and "'qty'" in msgs
    assert all(i.row_number is None for i in pv.errors)


@pytest.mark.parametrize("name, data, msg", [
    ("empty.csv", b"", "empty"), ("header_only.csv", b"sku,date,quantity\n", "no data rows"),
    ("broken.xlsx", b"not a zip", "not a readable Excel"), ("old.xls", b"x", "old .xls"),
])
def test_unreadable_files(conn, shop, name, data, msg):
    pv = imp.preview_import(conn, TX, name, data, today=TODAY)
    assert not pv.can_commit and msg in pv.errors[0].message


def test_mapping_same_column_twice_rejected(conn, shop):
    cmap = {"sku": "sku", "date": "date", "quantity": "date", "unit_price": None}
    pv = imp.preview_import(conn, TX, "v.csv", fixture("transactions_valid.csv"), column_map=cmap, today=TODAY)
    assert any("more than one field" in i.message for i in pv.errors)


# ---------------------------------------------------------------- duplicates
def test_same_file_cannot_be_imported_twice_even_renamed(conn, shop):
    data = fixture("transactions_valid.csv")
    imp.commit_import(conn, TX, "aug.csv", data, today=TODAY)
    pv = imp.preview_import(conn, TX, "aug_copy.csv", data, today=TODAY)
    assert "already imported" in pv.errors[0].message and "aug.csv" in pv.errors[0].message
    with pytest.raises(ImportBlockedError):
        imp.commit_import(conn, TX, "aug_copy.csv", data, today=TODAY)
    assert count(conn, "sales_transaction") == 4


def test_duplicate_month_in_file_is_an_error(conn, shop):
    pv = imp.preview_import(conn, MT, "d.csv", fixture("monthly_duplicate_month.csv"), today=TODAY)
    [err] = pv.errors
    assert err.row_number == 3 and "also appears on row 2" in err.message


def test_repeated_transaction_row_is_a_warning_needing_consent(conn, shop):
    data = fixture("transactions_repeated_row.csv")
    pv = imp.preview_import(conn, TX, "r.csv", data, today=TODAY)
    assert pv.errors == [] and len(pv.warnings) == 1 and "identical to row 2" in pv.warnings[0].message
    with pytest.raises(ImportBlockedError, match="warning"):
        imp.commit_import(conn, TX, "r.csv", data, today=TODAY)
    assert count(conn, "sales_transaction") == 0
    imp.commit_import(conn, TX, "r.csv", data, accept_warnings=True, today=TODAY)
    assert series(conn) == [("GP-BLU-05", "2026-08", 8, "TRANSACTIONS")]


def test_overlap_with_saved_sales_warns(conn, shop):
    sales.add_transaction(conn, shop["blue"], "2026-08-03", 4, today=TODAY)
    pv = imp.preview_import(conn, TX, "v.csv", fixture("transactions_valid.csv"), today=TODAY)
    assert any(w.row_number == 2 and "already saved" in w.message for w in pv.warnings)


# ---------------------------------------------------------------- conflicting source modes
def test_transactions_into_month_with_total_rejected(conn, shop):
    sales.set_monthly_total(conn, shop["blue"], "2026-08", 90, today=TODAY)
    pv = imp.preview_import(conn, TX, "v.csv", fixture("transactions_valid.csv"), today=TODAY)
    conflict_rows = {i.row_number for i in pv.errors}
    assert conflict_rows == {2, 3}                              # the two GP-BLU-05 August rows
    assert "already has a monthly total of 90" in pv.errors[0].message
    assert series(conn, shop["blue"]) == [("GP-BLU-05", "2026-08", 90, "MONTHLY_TOTAL")]


def test_totals_into_month_with_transactions_rejected(conn, shop):
    sales.add_transaction(conn, shop["blue"], "2026-05-10", 7, today=TODAY)
    pv = imp.preview_import(conn, MT, "t.csv", fixture("monthly_valid.csv"), today=TODAY)
    [err] = pv.errors
    assert err.row_number == 2 and "already has 1 dated sale(s) totalling 7" in err.message


def test_existing_totals_need_explicit_replace(conn, shop):
    sales.set_monthly_total(conn, shop["blue"], "2026-05", 35, today=TODAY)
    data = fixture("monthly_valid.csv")
    pv = imp.preview_import(conn, MT, "t.csv", data, today=TODAY)
    assert "already has a saved total of 35" in pv.errors[0].message
    pv2 = imp.preview_import(conn, MT, "t.csv", data, replace_existing_totals=True, today=TODAY)
    assert pv2.errors == [] and "will REPLACE the saved total 35 with 40" in pv2.warnings[0].message
    res = imp.commit_import(conn, MT, "t.csv", data, replace_existing_totals=True, accept_warnings=True, today=TODAY)
    assert (res.inserted, res.replaced) == (2, 1)
    assert ("GP-BLU-05", "2026-05", 40, "MONTHLY_TOTAL") in series(conn)
    ev = conn.execute("SELECT before_json FROM audit_log WHERE action = 'REPLACE_BY_IMPORT'").fetchone()[0]
    assert '"quantity": 35' in ev                               # old value kept in the audit trail


def test_future_and_current_month(conn, shop):
    data = b"sku,month,quantity\nGP-BLU-05,2026-11,5\nGP-BLU-05,2026-10,5\n"
    pv = imp.preview_import(conn, MT, "f.csv", data, today=TODAY)
    assert [(i.row_number, i.severity) for i in pv.issues] == [(2, "ERROR"), (3, "WARNING")]


def test_discontinued_variant_import_warns(conn, shop):
    from smartshop.services import catalogue_service as cat
    cat.set_variant_status(conn, shop["black"], "DISCONTINUED", "dropped")
    pv = imp.preview_import(conn, TX, "v.csv", fixture("transactions_valid.csv"), today=TODAY)
    assert any(w.row_number == 4 and "discontinued" in w.message for w in pv.warnings)


# ---------------------------------------------------------------- rollback
def test_failure_midway_rolls_back_everything(conn, shop, monkeypatch):
    from smartshop.db.repositories import sales as repo
    real_insert, calls = repo.insert_transaction, {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 3:
            raise RuntimeError("disk unplugged")
        return real_insert(*args, **kwargs)
    monkeypatch.setattr(repo, "insert_transaction", flaky)
    audit_before = count(conn, "audit_log")
    with pytest.raises(RuntimeError):
        imp.commit_import(conn, TX, "aug.csv", fixture("transactions_valid.csv"), today=TODAY)
    assert count(conn, "sales_transaction") == 0
    assert count(conn, "import_batch") == 0                    # so the file can be imported again later
    assert count(conn, "audit_log") == audit_before
    monkeypatch.setattr(repo, "insert_transaction", real_insert)
    assert imp.commit_import(conn, TX, "aug.csv", fixture("transactions_valid.csv"), today=TODAY).inserted == 4


def test_commit_revalidates_against_current_data(conn, shop):
    """A preview made earlier must not be trusted if the data changed before saving."""
    data = fixture("transactions_valid.csv")
    assert imp.preview_import(conn, TX, "v.csv", data, today=TODAY).can_commit
    sales.set_monthly_total(conn, shop["blue"], "2026-09", 30, today=TODAY)        # changed meanwhile
    with pytest.raises(ImportBlockedError):
        imp.commit_import(conn, TX, "v.csv", data, today=TODAY)
    assert count(conn, "sales_transaction") == 0


# ---------------------------------------------------------------- export round trips
def _fresh_db_with_same_catalogue(tmp_path, paths, name):
    from smartshop.services import catalogue_service as cat
    db = create_database(tmp_path / name, DataMode.TEST, paths)
    c = connect(db)
    pens = cat.create_category(c, "Pens")
    gel = cat.create_product(c, pens, "Gel pen")
    cat.create_variant(c, gel, "GP-BLU-05", "Blue 0.5 mm", 0.01)
    cat.create_variant(c, gel, "GP-BLK-05", "Black 0.5 mm", 0.01)
    return c


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_transactions_export_round_trip(conn, shop, tmp_path, paths, fmt):
    imp.commit_import(conn, TX, "aug.csv", fixture("transactions_valid.csv"), today=TODAY)
    sales.add_transaction(conn, shop["black"], "2026-09-20", 2, unit_price_paise=1050, today=TODAY)
    name, data = exp.export_transactions(conn, fmt)
    assert name.endswith(fmt)
    other = _fresh_db_with_same_catalogue(tmp_path, paths, f"rt_{fmt}.db")
    try:
        imp.commit_import(other, TX, name, data, today=TODAY)
        assert series(other) == series(conn)
        prices = lambda c: sorted(r[0] for r in c.execute("SELECT unit_price_paise FROM sales_transaction "  # noqa: E731
                                                          "WHERE unit_price_paise IS NOT NULL"))
        assert prices(other) == prices(conn)
    finally:
        other.close()


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_monthly_totals_export_round_trip(conn, shop, tmp_path, paths, fmt):
    imp.commit_import(conn, MT, "t.csv", fixture("monthly_valid.csv"), today=TODAY)
    name, data = exp.export_monthly_totals(conn, fmt)
    other = _fresh_db_with_same_catalogue(tmp_path, paths, f"rtm_{fmt}.db")
    try:
        imp.commit_import(other, MT, name, data, today=TODAY)
        assert series(other) == series(conn)
    finally:
        other.close()


def test_series_export_shows_source_and_excludes_voided(conn, shop):
    r = sales.add_transaction(conn, shop["blue"], "2026-08-01", 3, today=TODAY)
    sales.add_transaction(conn, shop["blue"], "2026-08-02", 4, today=TODAY)
    sales.void_transaction(conn, r.transaction_id, "duplicate bill")
    sales.set_monthly_total(conn, shop["black"], "2026-08", 11, today=TODAY)
    _, data = exp.export_monthly_series(conn, "csv")
    rows = [r.values for r in tabular.read_csv(data).rows]
    assert [(r["sku"], r["quantity"], r["source_mode"]) for r in rows] == [
        ("GP-BLK-05", "11", "Monthly total"), ("GP-BLU-05", "4", "Dated sales (summed)")]
    _, with_voided = exp.export_transactions(conn, "csv", include_voided=True)
    assert "duplicate bill" in with_voided.decode("utf-8-sig")


def test_templates_are_importable(conn, shop):
    for kind in (TX, MT):
        for fmt in ("csv", "xlsx"):
            pv = imp.preview_import(conn, kind, f"template.{fmt}", imp.template(kind, fmt), today=TODAY)
            assert pv.can_commit, (kind, fmt, pv.issues)
