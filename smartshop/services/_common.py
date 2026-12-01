"""Helpers shared by services: turning low-level database errors into clear messages."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Any

from smartshop.core.errors import ConfirmationError, DuplicateError, NotFoundError, ValidationError


def require(record: dict[str, Any] | None, what: str, key: object) -> dict[str, Any]:
    if record is None:
        raise NotFoundError(f"{what} {key} does not exist.")
    return record


def confirm_matches(expected: str, typed: str | None, what: str) -> None:
    """Destructive actions require the user to type the exact name/SKU (case-insensitive)."""
    if (typed or "").strip().casefold() != expected.strip().casefold():
        raise ConfirmationError(f"Type the {what} '{expected}' exactly to confirm this permanent deletion.")


@contextmanager
def friendly_integrity_errors(field: str, duplicate_message: str):
    """Map constraint failures that slipped past validation to user-facing errors."""
    try:
        yield
    except sqlite3.IntegrityError as exc:
        msg = str(exc)
        if "UNIQUE" in msg:
            raise DuplicateError(field, duplicate_message) from exc
        if "FOREIGN KEY" in msg:
            raise ValidationError(field, "refers to a record that does not exist") from exc
        raise ValidationError(field, f"rejected by the database: {msg}") from exc


def changed_fields(before: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in updates.items() if before.get(k) != v}
