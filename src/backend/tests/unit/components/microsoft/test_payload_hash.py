from langflow.services.microsoft_connector.connector_service.payload_hash import (
    compute_payload_hash,
    normalize_payload_for_hash,
)


def test_payload_hash_is_deterministic_for_equivalent_dictionaries() -> None:
    first = {"subject": "Quarterly update", "message": {"body": "Hello", "importance": "normal"}}
    second = {"message": {"importance": "normal", "body": "Hello"}, "subject": "Quarterly update"}

    assert compute_payload_hash(first) == compute_payload_hash(second)


def test_payload_hash_ignores_context_fields() -> None:
    first = {
        "subject": "Quarterly update",
        "request_id": "request-one",
        "caller_context": {"user_id": "user-one"},
        "context": {"trace_id": "trace-one", "authorization": "Bearer first-token"},
    }
    second = {
        "subject": "Quarterly update",
        "request_id": "request-two",
        "caller_context": {"user_id": "user-two"},
        "context": {"trace_id": "trace-two", "authorization": "Bearer second-token"},
    }

    assert normalize_payload_for_hash(first) == {"context": {}, "subject": "Quarterly update"}
    assert compute_payload_hash(first) == compute_payload_hash(second)
