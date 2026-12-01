"""Connection management, foreign keys, transactions and rollback."""

import sqlite3

import pytest

from smartshop.db.connection import connect, integrity_ok, open_connection, transaction


def test_foreign_keys_enabled_on_every_connection(test_db):
    for _ in range(3):
        with open_connection(test_db) as c:
            assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_rows_accessible_by_column_name(conn):
    row = conn.execute("SELECT 1 AS answer").fetchone()
    assert row["answer"] == 1


def test_open_connection_always_closes_even_on_error(test_db):
    with pytest.raises(RuntimeError):
        with open_connection(test_db) as c:
            raise RuntimeError("boom")
    with pytest.raises(sqlite3.ProgrammingError):
        c.execute("SELECT 1")


def test_transaction_commits(conn):
    with transaction(conn):
        conn.execute("INSERT INTO category (name) VALUES ('Paper')")
    assert conn.execute("SELECT COUNT(*) FROM category").fetchone()[0] == 1
    assert not conn.in_transaction


def test_transaction_rolls_back_everything_on_error(conn):
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(conn):
            conn.execute("INSERT INTO category (name) VALUES ('Paper')")
            conn.execute("INSERT INTO category (name) VALUES ('paper')")  # duplicate (NOCASE)
    assert conn.execute("SELECT COUNT(*) FROM category").fetchone()[0] == 0
    assert not conn.in_transaction


def test_rollback_on_non_database_exception(conn):
    with pytest.raises(ValueError):
        with transaction(conn):
            conn.execute("INSERT INTO category (name) VALUES ('Paper')")
            raise ValueError("validation failed after the insert")
    assert conn.execute("SELECT COUNT(*) FROM category").fetchone()[0] == 0


def test_nested_transaction_inner_failure_caught_keeps_outer_work(conn):
    with transaction(conn):
        conn.execute("INSERT INTO category (name) VALUES ('Outer')")
        with pytest.raises(sqlite3.IntegrityError):
            with transaction(conn):
                conn.execute("INSERT INTO category (name) VALUES ('Inner')")
                conn.execute("INSERT INTO category (name) VALUES ('OUTER')")  # duplicate
    names = [r[0] for r in conn.execute("SELECT name FROM category")]
    assert names == ["Outer"]


def test_nested_failure_propagating_rolls_back_outer_too(conn):
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(conn):
            conn.execute("INSERT INTO category (name) VALUES ('Outer')")
            with transaction(conn):
                conn.execute("INSERT INTO category (name) VALUES ('outer')")
    assert conn.execute("SELECT COUNT(*) FROM category").fetchone()[0] == 0


def test_strict_tables_reject_wrong_types(conn, seed):
    with pytest.raises(sqlite3.IntegrityError, match="cannot store TEXT value in INTEGER column"):
        conn.execute("INSERT INTO sales_transaction (variant_id, sale_date, quantity) VALUES (?, '2026-01-05', 'twelve')",
                     (seed["variant"],))


def test_integrity_check_ok_on_fresh_db(conn):
    assert integrity_ok(conn) == (True, "ok")


def test_connect_creates_no_transaction_implicitly(test_db):
    c = connect(test_db)
    try:
        c.execute("INSERT INTO category (name) VALUES ('Auto')")
        assert not c.in_transaction  # autocommit outside transaction(): no hidden open transaction
    finally:
        c.close()
