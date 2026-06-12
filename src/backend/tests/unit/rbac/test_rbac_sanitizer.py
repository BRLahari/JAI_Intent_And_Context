"""Tests for RBAC recursive sanitization helpers."""

from __future__ import annotations

import copy

from rbac.backend.services.sanitizer import (
    SENSITIVE_MASK,
    sanitize_for_cross_user_read,
    sanitize_for_distribution_copy,
)


def test_cross_user_read_sanitizes_nested_workflow_data_without_mutating_input() -> None:
    workflow_data = {
        "nodes": [
            {
                "id": "OpenAI-1",
                "data": {
                    "node": {"template": {"openai_api_key": {"value": "sk-live"}, "model_name": "gpt-4o"}},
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
                    "node": {"template": {"openai_api_key": SENSITIVE_MASK, "model_name": "gpt-4o"}},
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
            "api_key": {"value": "secret-api-key", "type": "str"},
            "credentials": {"username": "demo", "password": "secret-password"},
            "headers": {"authorization": "Bearer abc", "content-type": "application/json"},
            "metadata": {"display_name": "OpenAI"},
        }
    }

    sanitized = sanitize_for_distribution_copy(node_template)

    assert sanitized == {
        "template": {
            "api_key": None,
            "credentials": None,
            "headers": {"authorization": None, "content-type": "application/json"},
            "metadata": {"display_name": "OpenAI"},
        }
    }
    assert node_template["template"]["api_key"] == {"value": "secret-api-key", "type": "str"}
    assert node_template["template"]["credentials"] == {"username": "demo", "password": "secret-password"}


def test_sanitizes_messages_and_logs_with_exact_and_suffix_sensitive_keys() -> None:
    messages_and_logs = {
        "messages": [
            {"role": "user", "content": "hello", "auth_token": "token-1"},
            {"role": "assistant", "content": "done", "tool_api_key": "tool-key"},
        ],
        "logs": [
            {"event": "request", "bearer": "bearer-token", "headers": {"api-key": "header-key"}},
            {"event": "response", "session_token": "session-token", "trace_secret": "trace-secret"},
        ],
    }

    sanitized = sanitize_for_cross_user_read(messages_and_logs)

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
