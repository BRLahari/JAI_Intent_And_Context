# ruff: noqa: S101
"""Step 2 sanitizer behavior tests."""

from __future__ import annotations

import copy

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
    payload = {"api_key": "sk", "nested": {"token": "tok", "safe": "visible"}}

    assert sanitize_for_distribution_copy(payload) == {
        "api_key": None,
        "nested": {"token": None, "safe": "visible"},
    }


def test_context_value_with_truthy_password_replaces_only_value() -> None:
    payload = {"name": "not_secret", "value": "secret-ish", "password": True, "load_from_db": True}

    assert sanitize_for_cross_user_read(payload) == {
        "name": "not_secret",
        "value": SENSITIVE_MASK,
        "password": True,
        "load_from_db": True,
    }
    assert sanitize_for_distribution_copy(payload) == {
        "name": "not_secret",
        "value": None,
        "password": True,
        "load_from_db": True,
    }


def test_context_value_with_sensitive_metadata_replaces_only_value() -> None:
    payload = {"name": "OPENAI_API_KEY", "value": "sk-live", "password": False, "load_from_db": False}

    assert sanitize_for_cross_user_read(payload) == {
        "name": "OPENAI_API_KEY",
        "value": SENSITIVE_MASK,
        "password": False,
        "load_from_db": False,
    }
    assert sanitize_for_distribution_copy(payload) == {
        "name": "OPENAI_API_KEY",
        "value": None,
        "password": False,
        "load_from_db": False,
    }


def test_value_key_is_not_globally_sanitized() -> None:
    payload = {"name": "plain_input", "value": "visible", "password": False}

    assert sanitize_for_cross_user_read(payload) == payload
    assert sanitize_for_cross_user_read(payload) is not payload


def test_langflow_node_template_context_preserves_metadata_and_masks_values() -> None:
    workflow = {
        "nodes": [
            {
                "data": {
                    "node": {
                        "template": {
                            "openai_api_key": {
                                "name": "OPENAI_API_KEY",
                                "display_name": "OpenAI API Key",
                                "value": "sk-live",
                                "password": False,
                                "load_from_db": True,
                            },
                            "plain": {"name": "plain", "value": "visible", "load_from_db": False},
                        }
                    }
                }
            }
        ]
    }
    original = copy.deepcopy(workflow)

    sanitized = sanitize_for_cross_user_read(workflow)

    assert sanitized["nodes"][0]["data"]["node"]["template"]["openai_api_key"] == {
        "name": "OPENAI_API_KEY",
        "display_name": "OpenAI API Key",
        "value": SENSITIVE_MASK,
        "password": False,
        "load_from_db": True,
    }
    assert sanitized["nodes"][0]["data"]["node"]["template"]["plain"] == {
        "name": "plain",
        "value": "visible",
        "load_from_db": False,
    }
    assert workflow == original
