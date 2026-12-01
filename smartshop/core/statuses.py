"""Status codes stored in the database and the labels shown to people (single source).

The variant code PAUSED is shown as "Temporarily Unavailable" (DECISION_LOG D-030): the
stored code predates the label and renaming it would require rebuilding a referenced table.
"""

from __future__ import annotations

VARIANT_STATUS_LABELS: dict[str, str] = {
    "ACTIVE": "Active",
    "PAUSED": "Temporarily Unavailable",
    "DISCONTINUED": "Discontinued",
}
VARIANT_STATUSES = frozenset(VARIANT_STATUS_LABELS)
LABEL_TO_VARIANT_STATUS = {label: code for code, label in VARIANT_STATUS_LABELS.items()}

PURCHASE_STATUS_LABELS: dict[str, str] = {"ORDERED": "Ordered", "RECEIVED": "Received", "CANCELLED": "Cancelled"}

MOVEMENT_KIND_LABELS: dict[str, str] = {
    "OPENING": "Opening stock",
    "SALE": "Sale",
    "PURCHASE_RECEIPT": "Purchase received",
    "ADJUSTMENT": "Manual adjustment",
    "RECONCILIATION": "Stock-count correction",
}


def variant_status_label(code: str) -> str:
    return VARIANT_STATUS_LABELS.get(code, code)
