"""DEMO / REAL / TEST databases are kept apart by paths, by the recorded mode, and by refusal."""

from pathlib import Path

import pytest

from smartshop import config
from smartshop.config import AppPaths, DataMode
from smartshop.core.errors import (DatabaseError, DatabaseExistsError, DatabaseNotFoundError,
                                   ModeMismatchError, UnsafePathError)
from smartshop.db.connection import open_connection
from smartshop.db.database import create_database, open_database, read_mode


def test_each_mode_has_its_own_folder_and_file(paths):
    demo, real = paths.db_path(DataMode.DEMO), paths.db_path(DataMode.REAL)
    assert demo != real
    assert demo.parent.name == "demo" and real.parent.name == "real"
    assert paths.backup_dir(DataMode.DEMO) != paths.backup_dir(DataMode.REAL)


def test_test_mode_has_no_fixed_location(paths):
    with pytest.raises(ValueError):
        paths.db_path(DataMode.TEST)


def test_data_dir_configurable_by_environment(monkeypatch, tmp_path):
    monkeypatch.setenv(config.DATA_DIR_ENV_VAR, str(tmp_path / "elsewhere"))
    assert AppPaths.from_env().data_dir == (tmp_path / "elsewhere").resolve()
    monkeypatch.delenv(config.DATA_DIR_ENV_VAR)
    assert AppPaths.from_env().data_dir == config.DEFAULT_DATA_DIR


def test_tests_never_see_the_project_data_folder(paths):
    assert AppPaths.from_env().data_dir != config.DEFAULT_DATA_DIR
    assert not paths.data_dir.resolve().is_relative_to(config.DEFAULT_DATA_DIR.resolve())


@pytest.mark.parametrize("mode", [DataMode.DEMO, DataMode.REAL])
def test_create_records_mode_in_the_database(paths, mode):
    db = create_database(paths.db_path(mode), mode, paths)
    with open_connection(db) as c:
        assert read_mode(c) == mode.value


def test_opening_demo_as_real_is_refused(paths):
    create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths)
    # even if someone copies the demo file into the real folder, its recorded mode gives it away
    real_path = paths.db_path(DataMode.REAL)
    real_path.parent.mkdir(parents=True)
    real_path.write_bytes(paths.db_path(DataMode.DEMO).read_bytes())
    with pytest.raises(ModeMismatchError, match="DEMO database but was opened in REAL mode"):
        with open_database(real_path, DataMode.REAL, paths):
            pass


def test_opening_real_as_demo_is_refused(paths):
    create_database(paths.db_path(DataMode.REAL), DataMode.REAL, paths)
    demo_path = paths.db_path(DataMode.DEMO)
    demo_path.parent.mkdir(parents=True)
    demo_path.write_bytes(paths.db_path(DataMode.REAL).read_bytes())
    with pytest.raises(ModeMismatchError):
        with open_database(demo_path, DataMode.DEMO, paths):
            pass


def test_mode_specific_paths_enforced(paths, tmp_path):
    with pytest.raises(UnsafePathError):
        create_database(paths.mode_dir(DataMode.REAL) / "x.db", DataMode.DEMO, paths)
    with pytest.raises(UnsafePathError):
        create_database(tmp_path / "loose.db", DataMode.REAL, paths)
    with pytest.raises(UnsafePathError):
        create_database(paths.mode_dir(DataMode.REAL) / "t.db", DataMode.TEST, paths)


def test_existing_database_is_never_overwritten(paths):
    db = create_database(paths.db_path(DataMode.DEMO), DataMode.DEMO, paths)
    with open_connection(db) as c:
        c.execute("INSERT INTO category (name) VALUES ('Keep me')")
    with pytest.raises(DatabaseExistsError):
        create_database(db, DataMode.DEMO, paths)
    with open_connection(db) as c:
        assert c.execute("SELECT name FROM category").fetchone()[0] == "Keep me"


def test_missing_database_reported_clearly(paths, tmp_path):
    with pytest.raises(DatabaseNotFoundError, match="Create it first"):
        with open_database(tmp_path / "nope.db", DataMode.TEST, paths):
            pass


def test_foreign_sqlite_file_is_refused(paths, tmp_path):
    import sqlite3
    other = tmp_path / "other.db"
    c = sqlite3.connect(other)
    c.execute("CREATE TABLE something (x)")
    c.close()
    with pytest.raises(DatabaseError, match="not a Smart Demand database"):
        with open_database(other, DataMode.TEST, paths):
            pass


def test_open_database_closes_connection(test_db, paths):
    import sqlite3
    with open_database(test_db, DataMode.TEST, paths) as c:
        assert read_mode(c) == "TEST"
    with pytest.raises(sqlite3.ProgrammingError):
        c.execute("SELECT 1")
