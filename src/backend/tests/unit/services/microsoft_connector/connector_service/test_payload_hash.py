from datetime import datetime, timezone

from langflow.services.microsoft_connector.connector_service.payload_hash import (
    compute_invoke_payload_hash,
    compute_payload_hash,
    normalize_payload_for_hash,
)


def test_invoke_payload_hash_is_deterministic_for_params_and_body_only() -> None:
    first_params = {"top": 10, "select": ["id", "subject"]}
    second_params = {"select": ["id", "subject"], "top": 10}
    first_body = {"subject": "Quarterly update", "message": {"body": "Hello", "importance": "normal"}}
    second_body = {"message": {"importance": "normal", "body": "Hello"}, "subject": "Quarterly update"}

    assert compute_invoke_payload_hash(params=first_params, body=first_body) == compute_invoke_payload_hash(
        params=second_params,
        body=second_body,
    )


def test_payload_hash_preserves_list_order_and_normalizes_dates() -> None:
    timestamp = datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)

    assert compute_payload_hash({"items": [1, 2]}) != compute_payload_hash({"items": [2, 1]})
    assert normalize_payload_for_hash({"scheduled_for": timestamp}) == {"scheduled_for": timestamp.isoformat()}
