"""Persistence-backed confirmation and audit helpers for the Microsoft connector."""

from .audit import create_audit_event, list_audit_events, mark_audit_failure, mark_audit_success
from .confirmations import (
    approve_confirmation,
    consume_confirmation,
    create_confirmation,
    get_confirmation,
    validate_confirmation_for_invoke,
)
from .payload_hash import compute_payload_hash, normalize_payload_for_hash
from .policy import (
    ConfirmationPolicyDecision,
    consume_confirmation_after_invoke,
    validate_confirmation_policy_for_invoke,
)

__all__ = [
    "ConfirmationPolicyDecision",
    "approve_confirmation",
    "compute_payload_hash",
    "consume_confirmation",
    "consume_confirmation_after_invoke",
    "create_audit_event",
    "create_confirmation",
    "get_confirmation",
    "list_audit_events",
    "mark_audit_failure",
    "mark_audit_success",
    "normalize_payload_for_hash",
    "validate_confirmation_for_invoke",
    "validate_confirmation_policy_for_invoke",
]
