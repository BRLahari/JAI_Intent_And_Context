# ruff: noqa: S101
"""Step 2 sanitizer behavior tests."""

from __future__ import annotations

from rbac.backend.services.sanitizer import SENSITIVE_MASK, sanitize_for_cross_user_read, sanitize_for_distribution_copy


def test_cross_user_read_masks_sensitive_values_with_asterisks() -> None:
    payload = {"api_key": "sk-live", "nested": {"token": "tok", "safe": "visible"}, "items": [{"password": "pw"}]}

    sanitized = sanitize_for_cross_user_read(payload)

    assert sanitized == {
        "api_key": SENSITIVE_MASK,
        "nested": {"token": SENSITIVE_MASK, "safe": "visible"},
        "items": [{"password": SENSITIVE_MASK}],
    }
    assert payload["api_key"] == "sk-live"


def test_distribution_copy_clears_sensitive_values_to_null() -> None:
    payload = {"openai_api_key": "sk-live", "nested": {"private_key": "key", "safe": "visible"}}

    assert sanitize_for_distribution_copy(payload) == {
        "openai_api_key": None,
        "nested": {"private_key": None, "safe": "visible"},
    }
