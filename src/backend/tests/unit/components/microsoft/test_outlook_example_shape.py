import json
from pathlib import Path
from typing import Any

EXPECTED_OUTLOOK_MESSAGE = {
    "message_id": "mock-message-001",
    "subject": "Quarterly planning",
    "from": {
        "email": "sender@example.invalid",
        "name": "Mock Sender",
    },
    "received_at": "2026-07-01T14:00:00Z",
    "body_preview": "Quarterly planning summary...",
}

RAW_GRAPH_MESSAGE_FIELDS = {"id", "receivedDateTime", "webLink", "emailAddress"}


def _repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    msg = f"Could not locate repository root from {__file__}"
    raise AssertionError(msg)


def _outlook_search_example() -> dict[str, Any]:
    path = _repo_root() / "src/lfx/src/lfx/components/microsoft/examples/invoke_outlook_search_emails.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _assert_raw_graph_fields_absent(value: Any, path: str = "$") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            assert key not in RAW_GRAPH_MESSAGE_FIELDS, f"Raw Graph field {key!r} found at {path}.{key}"
            _assert_raw_graph_fields_absent(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _assert_raw_graph_fields_absent(item, f"{path}[{index}]")


def test_outlook_search_emails_example_parses() -> None:
    assert isinstance(_outlook_search_example(), dict)


def test_outlook_search_emails_expected_response_uses_application_message_shape() -> None:
    example = _outlook_search_example()
    expected_response_shape = example["expected_response_shape"]

    assert expected_response_shape == {
        "ok": True,
        "service": "graph",
        "application": "outlook_mail",
        "operation": "outlook.search_emails",
        "api_family": "microsoft_graph",
        "risk_level": "read",
        "data": {"messages": [EXPECTED_OUTLOOK_MESSAGE], "next_link": None},
        "requires_confirmation": False,
        "confirmation": None,
        "audit_id": "audit_mock_outlook_search_001",
        "warnings": [],
        "error": None,
        "metadata": {"mock": True},
    }


def test_outlook_search_emails_message_shape_excludes_raw_graph_fields() -> None:
    example = _outlook_search_example()
    message = example["expected_response_shape"]["data"]["messages"][0]

    assert set(message) == {"message_id", "subject", "from", "received_at", "body_preview"}
    assert set(message["from"]) == {"email", "name"}
    _assert_raw_graph_fields_absent(message)
