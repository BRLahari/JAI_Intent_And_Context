"""Confirmation contracts for high-risk Microsoft connector operations."""

from enum import Enum


class ConfirmationStatus(str, Enum):
    """Stable status values for operation confirmations."""

    PENDING = "pending"
    APPROVED = "approved"
    EXPIRED = "expired"
    CONSUMED = "consumed"
    REJECTED = "rejected"
