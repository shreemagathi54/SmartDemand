"""Preflight checks: each failure path produces a FAIL/WARN with a fix message."""

from importlib import metadata

import pytest

from smartshop import config, preflight
from smartshop.preflight import FAIL, PASS, WARN


def test_python_too_old_fails():
    r = preflight.check_python_version((3, 10, 12))
    assert r.status == FAIL and "too old" in r.message


def test_python_tested_version_passes():
    assert preflight.check_python_version((3, 12, 13)).status == PASS


def test_python_untested_newer_version_warns():
    assert preflight.check_python_version((3, 14, 0)).status == WARN


def test_parse_pins_and_reject_unpinned(tmp_path):
    good = tmp_path / "good.txt"
    good.write_text("# comment\n\nnumpy==2.5.3  # note\npandas==3.0.5\n", encoding="utf-8")
    assert preflight.read_pinned_requirements(good) == {"numpy": "2.5.3", "pandas": "3.0.5"}
    bad = tmp_path / "bad.txt"
    bad.write_text("numpy>=2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 1"):
        preflight.read_pinned_requirements(bad)


def test_package_missing_fails_and_mismatch_warns():
    def lookup(name):
        if name == "ghost":
            raise metadata.PackageNotFoundError(name)
        return "1.0"
    results = {r.name: r.status for r in preflight.check_packages({"ghost": "1.0", "old": "2.0", "ok": "1.0"}, lookup)}
    assert results == {"package ghost": FAIL, "package old": WARN, "package ok": PASS}


def test_missing_directories_fail(tmp_path):
    [r] = preflight.check_directories(tmp_path)
    assert r.status == FAIL and "smartshop/db" in r.message


def test_data_dir_check_creates_mode_folders_in_temp_dir(tmp_path):
    r = preflight.check_data_dir_writable(tmp_path / "data")
    assert r.status == PASS
    assert (tmp_path / "data" / "demo" / "backups").is_dir()
    assert (tmp_path / "data" / "real" / "logs").is_dir()


def test_test_mode_has_no_fixed_data_folder():
    with pytest.raises(ValueError):
        config.mode_dir(config.DataMode.TEST)


def test_overall_status_precedence():
    mk = lambda s: preflight.CheckResult(s, "x", "")
    assert preflight.overall_status([mk(PASS), mk(WARN)]) == WARN
    assert preflight.overall_status([mk(WARN), mk(FAIL)]) == FAIL
    assert preflight.overall_status([mk(PASS)]) == PASS


def test_sqlite_too_old_fails_and_current_passes():
    assert preflight.check_sqlite_version("3.31.1").status == FAIL
    assert preflight.check_sqlite_version("3.37.0").status == PASS
    assert preflight.check_sqlite_version().status == PASS  # the SQLite bundled with this Python
