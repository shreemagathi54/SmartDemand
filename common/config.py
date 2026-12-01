"""Paths and constants. No secrets, no mutable global state, no side effects on import.

Paths are held in an immutable `AppPaths` value that callers create and pass around
(Streamlit will keep one in session state). The data folder can be relocated with the
environment variable SMARTSHOP_DATA_DIR — tests use this to point at a temporary folder.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR: Path = PROJECT_ROOT / "data"
DATA_DIR_ENV_VAR = "SMARTSHOP_DATA_DIR"

MIN_PYTHON = (3, 11)                # pandas 3.x requires >= 3.11 (verified in Phase 0)
TESTED_PYTHON = ((3, 12), (3, 13))  # versions the test suite has actually run on
MIN_SQLITE = (3, 37, 0)             # STRICT tables need SQLite >= 3.37

DB_FILE_NAMES = {"DEMO": "shop_demo.db", "REAL": "shop.db"}
BACKUP_RETENTION = 10               # automatic backups kept per mode (manual ones are never pruned)


class DataMode(str, Enum):
    """The three data worlds that must never mix."""

    DEMO = "DEMO"
    REAL = "REAL"
    TEST = "TEST"  # tests use temporary files only; no fixed folder


@dataclass(frozen=True)
class AppPaths:
    """Where each mode keeps its database, backups and logs."""

    data_dir: Path

    @classmethod
    def from_env(cls) -> "AppPaths":
        override = os.environ.get(DATA_DIR_ENV_VAR)
        return cls(Path(override).expanduser().resolve() if override else DEFAULT_DATA_DIR)

    def mode_dir(self, mode: DataMode) -> Path:
        if mode is DataMode.TEST:
            raise ValueError("TEST mode uses temporary directories, never the data folder.")
        return self.data_dir / mode.value.lower()

    def db_path(self, mode: DataMode) -> Path:
        return self.mode_dir(mode) / DB_FILE_NAMES[mode.value]

    def backup_dir(self, mode: DataMode) -> Path:
        return self.mode_dir(mode) / "backups"

    def log_dir(self, mode: DataMode) -> Path:
        return self.mode_dir(mode) / "logs"

    def ensure_dirs(self, modes: tuple[DataMode, ...] = (DataMode.REAL,)) -> list[Path]:
        """Create the shop's data folder (data/real) with backups/ and logs/. Never deletes anything."""
        made = []
        for mode in modes:
            for d in (self.mode_dir(mode), self.backup_dir(mode), self.log_dir(mode)):
                d.mkdir(parents=True, exist_ok=True)
                made.append(d)
        return made


# Backwards-compatible helpers used by Phase 1 code.
DATA_DIR: Path = DEFAULT_DATA_DIR


def mode_dir(mode: DataMode, data_dir: Path = DEFAULT_DATA_DIR) -> Path:
    return AppPaths(data_dir).mode_dir(mode)


def ensure_data_dirs(data_dir: Path = DEFAULT_DATA_DIR) -> list[Path]:
    return AppPaths(data_dir).ensure_dirs()
