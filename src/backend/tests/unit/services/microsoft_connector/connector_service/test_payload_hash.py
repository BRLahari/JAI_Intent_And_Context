from datetime import datetime, timezone

from langflow.services.microsoft_connector.connector_service.payload_hash import (
    compute_payload_hash,
    normalize_payload_for_hash,
)


def test_payload_hash_is_deterministic_and_ignores_transient_secret_context() -> None:
    first = {
        "subject": "Quarterly update",
        "recipients": ["a@example.com", "b@example.com"],
        "request_id": "one",
        "context": {"trace_id": "trace-one", "access_token": "secret"},
    }
    second = {
        "context": {"access_token": "different", "trace_id": "trace-two"},
        "request_id": "two",
        "recipients": ["a@example.com", "b@example.com"],
        "subject": "Quarterly update",
    }

    assert compute_payload_hash(first) == compute_payload_hash(second)
    assert normalize_payload_for_hash(first) == {
        "context": {},
        "recipients": ["a@example.com", "b@example.com"],
        "subject": "Quarterly update",
    }


def test_payload_hash_preserves_list_order_and_normalizes_dates() -> None:
    timestamp = datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)

    assert compute_payload_hash({"items": [1, 2]}) != compute_payload_hash({"items": [2, 1]})
    assert normalize_payload_for_hash({"scheduled_for": timestamp}) == {"scheduled_for": timestamp.isoformat()}
