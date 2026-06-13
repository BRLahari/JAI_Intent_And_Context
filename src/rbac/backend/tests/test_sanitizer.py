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


def test_sanitizes_sensitive_langflow_input_objects_before_recursing_fields() -> None:
    payload = {
        "nodes": [
            {
                "data": {
                    "node": {
                        "template": {
                            "secret_input": {
                                "name": "OPENAI_API_KEY",
                                "display_name": "OpenAI API Key",
                                "value": "sk-nested",
                                "password": True,
                                "load_from_db": True,
                                "advanced": False,
                            },
                            "suffix_secret": {
                                "name": "provider_token",
                                "value": "token-nested",
                                "password": False,
                                "info": "Token used by the provider",
                            },
                            "plain_input": {
                                "name": "plain_input",
                                "value": "visible",
                                "password": False,
                            },
                        }
                    }
                }
            }
        ],
        "metadata": {"items": [{"name": "api-key", "value": "metadata-secret", "password": False}]},
    }
    original = copy.deepcopy(payload)

    masked = sanitize_for_cross_user_read(payload)
    nulled = sanitize_for_distribution_copy(payload)

    masked_template = masked["nodes"][0]["data"]["node"]["template"]
    nulled_template = nulled["nodes"][0]["data"]["node"]["template"]
    assert masked_template["secret_input"] == {
        "name": "OPENAI_API_KEY",
        "display_name": "OpenAI API Key",
        "value": SENSITIVE_MASK,
        "password": True,
        "load_from_db": True,
        "advanced": False,
    }
    assert nulled_template["secret_input"] == {
        "name": "OPENAI_API_KEY",
        "display_name": "OpenAI API Key",
        "value": None,
        "password": True,
        "load_from_db": True,
        "advanced": False,
    }
    assert masked_template["suffix_secret"]["value"] == SENSITIVE_MASK
    assert nulled_template["suffix_secret"]["value"] is None
    assert masked_template["plain_input"]["value"] == "visible"
    assert nulled_template["plain_input"]["value"] == "visible"
    assert masked["metadata"]["items"][0] == {"name": "api-key", "value": SENSITIVE_MASK, "password": False}
    assert nulled["metadata"]["items"][0] == {"name": "api-key", "value": None, "password": False}
    assert payload == original


def test_nested_sensitive_input_objects_use_all_supported_metadata_identifiers() -> None:
    payload = {
        "data": {
            "node": {
                "template": {
                    "password_flag": {"name": "OPENAI_API_KEY", "value": "sk-live", "password": True},
                    "password_type": {"type": "password", "value": "secret"},
                    "field_name_key": {"field_name": "ANTHROPIC_API_KEY", "value": "anthropic-secret"},
                    "custom_token": {"key": "CUSTOM_TOKEN", "value": "custom-token"},
                    "custom_secret_id": {"id": "CUSTOM_SECRET", "value": "custom-secret"},
                    "display_api_key": {"display_name": "PROVIDER_API_KEY", "value": "provider-secret"},
                    "plain": {"name": "plain", "value": "visible", "password": False},
                    "nested_list": [
                        {"field_name": "NESTED_API_KEY", "value": "nested-key"},
                        (
                            {"key": "NESTED_TOKEN", "value": "nested-token"},
                            {"name": "safe", "value": "visible"},
                        ),
                    ],
                }
            }
        }
    }

    masked = sanitize_for_cross_user_read(payload)
    nulled = sanitize_for_distribution_copy(payload)

    masked_template = masked["data"]["node"]["template"]
    nulled_template = nulled["data"]["node"]["template"]

    for input_name in (
        "password_flag",
        "password_type",
        "field_name_key",
        "custom_token",
        "custom_secret_id",
        "display_api_key",
    ):
        assert masked_template[input_name]["value"] == SENSITIVE_MASK
        assert nulled_template[input_name]["value"] is None

    assert masked_template["plain"]["value"] == "visible"
    assert nulled_template["plain"]["value"] == "visible"
    assert masked_template["nested_list"][0]["value"] == SENSITIVE_MASK
    assert nulled_template["nested_list"][0]["value"] is None
    assert masked_template["nested_list"][1][0]["value"] == SENSITIVE_MASK
    assert nulled_template["nested_list"][1][0]["value"] is None
    assert masked_template["nested_list"][1][1]["value"] == "visible"
    assert nulled_template["nested_list"][1][1]["value"] == "visible"


def test_distribution_copy_removes_secret_variable_bindings_from_langflow_field_objects() -> None:
    payload = {
        "name": "OPENAI_API_KEY",
        "display_name": "OpenAI API Key",
        "value": "sk-live",
        "password": True,
        "load_from_db": True,
        "variables": ["OPENAI_API_KEY"],
        "variable_reference": "OPENAI_API_KEY",
    }

    assert sanitize_for_cross_user_read(payload) == {
        "name": "OPENAI_API_KEY",
        "display_name": "OpenAI API Key",
        "value": SENSITIVE_MASK,
        "password": True,
        "load_from_db": True,
        "variables": ["OPENAI_API_KEY"],
        "variable_reference": "OPENAI_API_KEY",
    }
    assert sanitize_for_distribution_copy(payload) == {
        "name": "OPENAI_API_KEY",
        "display_name": "OpenAI API Key",
        "value": None,
        "password": True,
        "load_from_db": True,
    }
