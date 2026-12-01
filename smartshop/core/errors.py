"""Typed errors with messages a shop owner can act on."""

from __future__ import annotations


class SmartShopError(Exception):
    """Base class for all expected application errors."""


class ValidationError(SmartShopError):
    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


class DuplicateError(ValidationError):
    """The record already exists (also the result of a double-clicked form)."""


class NotFoundError(SmartShopError):
    pass


class HistoryExistsError(SmartShopError):
    """Deletion refused because other records (sales, purchases, …) depend on this one."""

    def __init__(self, message: str, dependants: dict[str, int]):
        super().__init__(message)
        self.dependants = dependants


class ConfirmationError(SmartShopError):
    """A destructive action was not confirmed correctly."""


class DatabaseError(SmartShopError):
    """Base class for database-layer problems."""


class DatabaseNotFoundError(DatabaseError):
    pass


class DatabaseExistsError(DatabaseError):
    pass


class ModeMismatchError(DatabaseError):
    """A DEMO database was opened as REAL (or similar). Prevents mixing data (D-004)."""


class UnsafePathError(DatabaseError):
    """A database path violates data separation (e.g. a TEST database inside data/real)."""


class SchemaTooNewError(DatabaseError):
    """The file was created by a newer version of the app."""


class MigrationError(DatabaseError):
    pass


class MigrationChecksumError(MigrationError):
    """An already-applied migration file was edited afterwards."""


class BackupError(DatabaseError):
    pass


class RestoreError(DatabaseError):
    pass


class DamagedDatabaseError(DatabaseError):
    """The database file exists but cannot be read as a database (damaged or not a database)."""
