"""Tests for RBAC recursive sanitization helpers."""

from __future__ import annotations

import copy

import pytest

from rbac.backend.services.sanitizer import (
    SENSITIVE_MASK,
    sanitize_for_cross_user_read,
    sanitize_for_distribution_copy,
)


@pytest.mark.parametrize(
    ("payload", "masked", "nulled"),
    [
        ({"api_key": "sk"}, {"api_key": SENSITIVE_MASK}, {"api_key": None}),
        ({"nested": {"token": "tok"}}, {"nested": {"token": SENSITIVE_MASK}}, {"nested": {"token": None}}),
        (
            {"name": "OPENAI_API_KEY", "value": "sk-live", "password": True},
            {"name": "OPENAI_API_KEY", "value": SENSITIVE_MASK, "password": True},
            {"name": "OPENAI_API_KEY", "value": None, "password": True},
        ),
        (
            {"name": "not_secret", "value": "secret-ish", "password": True},
            {"name": "not_secret", "value": SENSITIVE_MASK, "password": True},
            {"name": "not_secret", "value": None, "password": True},
        ),
        (
            {"name": "OPENAI_API_KEY", "value": "sk-live", "password": False},
            {"name": "OPENAI_API_KEY", "value": SENSITIVE_MASK, "password": False},
            {"name": "OPENAI_API_KEY", "value": None, "password": False},
        ),
    ],
)
def test_sanitizes_required_sensitive_shapes_without_mutating_input(
    payload: dict[str, object], masked: dict[str, object], nulled: dict[str, object]
) -> None:
    original = copy.deepcopy(payload)

    assert sanitize_for_cross_user_read(payload) == masked
    assert sanitize_for_distribution_copy(payload) == nulled
    assert payload == original


def test_cross_user_read_sanitizes_nested_workflow_data_without_mutating_input() -> None:
    workflow_data = {
        "nodes": [
            {
                "id": "OpenAI-1",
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
                            "model_name": {"name": "model_name", "value": "gpt-4o", "load_from_db": False},
                        }
                    },
                    "private_key": "-----BEGIN PRIVATE KEY-----",
                },
            },
            {
                "id": "Anthropic-1",
                "data": {"config": {"anthropic_api_key": "anthropic-secret", "temperature": 0.2}},
            },
        ],
        "edges": [],
    }
    original = copy.deepcopy(workflow_data)

    sanitized = sanitize_for_cross_user_read(workflow_data)

    assert sanitized == {
        "nodes": [
            {
                "id": "OpenAI-1",
                "data": {
                    "node": {
                        "template": {
                            "openai_api_key": {
                                "name": "OPENAI_API_KEY",
                                "display_name": "OpenAI API Key",
                                "value": SENSITIVE_MASK,
                                "password": False,
                                "load_from_db": True,
                            },
                            "model_name": {"name": "model_name", "value": "gpt-4o", "load_from_db": False},
                        }
                    },
                    "private_key": SENSITIVE_MASK,
                },
            },
            {
                "id": "Anthropic-1",
                "data": {"config": {"anthropic_api_key": SENSITIVE_MASK, "temperature": 0.2}},
            },
        ],
        "edges": [],
    }
    assert workflow_data == original
    assert sanitized is not workflow_data
    assert sanitized["nodes"] is not workflow_data["nodes"]


def test_distribution_copy_clears_node_template_sensitive_values() -> None:
    node_template = {
        "template": {
            "api_key": {"name": "OPENAI_API_KEY", "value": "secret-api-key", "type": "str", "load_from_db": True},
            "credentials": {"username": "demo", "password": "secret-password"},
            "headers": {"authorization": "Bearer abc", "content-type": "application/json"},
            "metadata": {"display_name": "OpenAI"},
        }
    }

    sanitized = sanitize_for_distribution_copy(node_template)

    assert sanitized == {
        "template": {
            "api_key": {"name": "OPENAI_API_KEY", "value": None, "type": "str", "load_from_db": True},
            "credentials": None,
            "headers": {"authorization": None, "content-type": "application/json"},
            "metadata": {"display_name": "OpenAI"},
        }
    }
    assert node_template["template"]["api_key"] == {
        "name": "OPENAI_API_KEY",
        "value": "secret-api-key",
        "type": "str",
        "load_from_db": True,
    }
    assert node_template["template"]["credentials"] == {"username": "demo", "password": "secret-password"}


def test_sanitizes_messages_logs_history_and_variable_references() -> None:
    messages_logs_and_history = {
        "messages": [
            {"role": "user", "content": "hello", "auth_token": "token-1"},
            {"role": "assistant", "content": "done", "tool_api_key": "tool-key"},
        ],
        "logs": [
            {"event": "request", "bearer": "bearer-token", "headers": {"api-key": "header-key"}},
            {"event": "response", "session_token": "session-token", "trace_secret": "trace-secret"},
        ],
        "history": ({"name": "OPENAI_API_KEY", "value": "${OPENAI_API_KEY}", "password": False, "load_from_db": True},),
    }

    sanitized = sanitize_for_cross_user_read(messages_logs_and_history)

    assert sanitized["messages"][0] == {"role": "user", "content": "hello", "auth_token": SENSITIVE_MASK}
    assert sanitized["messages"][1] == {"role": "assistant", "content": "done", "tool_api_key": SENSITIVE_MASK}
    assert sanitized["logs"][0] == {
        "event": "request",
        "bearer": SENSITIVE_MASK,
        "headers": {"api-key": SENSITIVE_MASK},
    }
    assert sanitized["logs"][1] == {
        "event": "response",
        "session_token": SENSITIVE_MASK,
        "trace_secret": SENSITIVE_MASK,
    }
    assert sanitized["history"] == (
        {"name": "OPENAI_API_KEY", "value": SENSITIVE_MASK, "password": False, "load_from_db": True},
    )


def test_sanitizes_mixed_dict_list_and_tuple_structures_case_insensitively() -> None:
    mixed_value = {
        "items": [
            {"ACCESS-KEY": "access", "safe": [1, 2, {"api_token": "nested"}]},
            ("unchanged", {"bearer_token": "bearer", "safe_tokenish": "not-sensitive"}),
        ],
        "non_string_keys": {1: {"password": "numeric-parent-key"}},
    }

    sanitized = sanitize_for_distribution_copy(mixed_value)

    assert sanitized == {
        "items": [
            {"ACCESS-KEY": None, "safe": [1, 2, {"api_token": None}]},
            ("unchanged", {"bearer_token": None, "safe_tokenish": "not-sensitive"}),
        ],
        "non_string_keys": {1: {"password": None}},
    }
    assert isinstance(sanitized["items"][1], tuple)
    assert mixed_value["items"][0]["ACCESS-KEY"] == "access"
    assert mixed_value["items"][1][1]["bearer_token"] == "bearer"  # noqa: S105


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
