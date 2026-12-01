"""Start-up (preflight) checks: Python version, required packages, project folders.

Pure, testable functions return CheckResult objects. Run `python -m common.preflight` to print them
(start_app.bat does this before starting the app).
"""

from __future__ import annotations

import os
import re
import sqlite3
import sys
import tempfile
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from common import config


PASS, WARN, FAIL = "PASS", "WARN", "FAIL"

# Folders that must exist in a correct installation (relative to the project root).
REQUIRED_DIRS = (
    "common",
    "common/migrations",
    "common/scl",
    "dashboard",
    "sales_data",
    "predictions",
    "stock_optimizer",
    "shop_settings",
    "reports",
    "tests",
)

_REQ_LINE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*==\s*([A-Za-z0-9_.\-+]+)\s*(?:#.*)?$")


@dataclass(frozen=True)
class CheckResult:
    status: str  # PASS / WARN / FAIL
    name: str
    message: str


def check_python_version(version: tuple[int, ...] | None = None) -> CheckResult:
    v = tuple(version or sys.version_info[:3])
    shown = ".".join(str(p) for p in v)
    if v[:2] < config.MIN_PYTHON:
        need = ".".join(map(str, config.MIN_PYTHON))
        return CheckResult(FAIL, "Python version",
                           f"Python {shown} is too old; install Python {need} or newer (3.12 recommended).")
    if v[:2] not in config.TESTED_PYTHON:
        return CheckResult(WARN, "Python version",
                           f"Python {shown} should work but has not been tested; 3.12 is recommended.")
    return CheckResult(PASS, "Python version", f"Python {shown}")


def check_sqlite_version(version: str | None = None) -> CheckResult:
    """STRICT tables (type-checked columns) need SQLite >= 3.37."""
    shown = version or sqlite3.sqlite_version
    parts = tuple(int(p) for p in shown.split(".")[:3])
    if parts < config.MIN_SQLITE:
        need = ".".join(map(str, config.MIN_SQLITE))
        return CheckResult(FAIL, "SQLite version",
                           f"SQLite {shown} is too old; need {need}+. Install a newer Python (3.12 recommended).")
    return CheckResult(PASS, "SQLite version", f"SQLite {shown}")


def read_pinned_requirements(path: Path) -> dict[str, str]:
    """Parse `name==version` lines. Raises ValueError on an unpinned or malformed line."""
    pins: dict[str, str] = {}
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("-r "):
            continue
        m = _REQ_LINE.match(line)
        if not m:
            raise ValueError(f"{path.name} line {lineno}: '{line}' is not pinned as name==version")
        pins[m.group(1)] = m.group(2)
    return pins


def check_packages(pins: dict[str, str], version_lookup=metadata.version) -> list[CheckResult]:
    """Missing package -> FAIL; installed with a different version -> WARN."""
    results = []
    for name, wanted in pins.items():
        try:
            found = version_lookup(name)
        except metadata.PackageNotFoundError:
            results.append(CheckResult(FAIL, f"package {name}",
                                       f"not installed; run: python -m pip install -r requirements.txt"))
            continue
        if found != wanted:
            results.append(CheckResult(WARN, f"package {name}",
                                       f"version {found} installed, {wanted} expected (pinned)"))
        else:
            results.append(CheckResult(PASS, f"package {name}", found))
    return results


def check_directories(root: Path = config.PROJECT_ROOT) -> list[CheckResult]:
    missing = [d for d in REQUIRED_DIRS if not (root / d).is_dir()]
    if missing:
        return [CheckResult(FAIL, "project folders",
                            "missing: " + ", ".join(missing) + " — the installation is incomplete; re-extract the ZIP.")]
    return [CheckResult(PASS, "project folders", f"{len(REQUIRED_DIRS)} required folders present")]


def check_data_dir_writable(data_dir: Path = config.DATA_DIR) -> CheckResult:
    """Create data folders if needed and prove we can write a file there."""
    try:
        config.ensure_data_dirs(data_dir)
        fd, tmp = tempfile.mkstemp(dir=data_dir, prefix=".write_test_")
        os.close(fd)
        os.remove(tmp)
    except OSError as exc:
        return CheckResult(FAIL, "data folder", f"cannot write to {data_dir}: {exc}")
    return CheckResult(PASS, "data folder", f"writable: {data_dir}")


def run_all(root: Path = config.PROJECT_ROOT) -> list[CheckResult]:
    results = [check_python_version(), check_sqlite_version()]
    try:
        pins = read_pinned_requirements(root / "requirements.txt")
        results.extend(check_packages(pins))
    except (OSError, ValueError) as exc:
        results.append(CheckResult(FAIL, "requirements.txt", str(exc)))
    results.extend(check_directories(root))
    results.append(check_data_dir_writable(root / "data"))
    return results


def overall_status(results: list[CheckResult]) -> str:
    statuses = {r.status for r in results}
    return FAIL if FAIL in statuses else WARN if WARN in statuses else PASS


def main() -> int:
    from common import APP_NAME, __version__
    print(f"{APP_NAME} v{__version__} — preflight checks")
    results = run_all()
    for r in results:
        print(f"  [{r.status}] {r.name}: {r.message}")
    status = overall_status(results)
    print(f"Overall: {status}")
    return 1 if status == FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
