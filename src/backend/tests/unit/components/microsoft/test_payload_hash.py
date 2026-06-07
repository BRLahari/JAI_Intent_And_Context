from lfx.components.microsoft.connector_service.payload_hash import (
    compute_invoke_payload_hash,
    compute_payload_hash,
    normalize_payload_for_hash,
)


def test_payload_hash_is_deterministic_for_equivalent_dictionaries() -> None:
    first = {"subject": "Quarterly update", "message": {"body": "Hello", "importance": "normal"}}
    second = {"message": {"importance": "normal", "body": "Hello"}, "subject": "Quarterly update"}

    assert compute_payload_hash(first) == compute_payload_hash(second)


def test_invoke_payload_hash_uses_params_and_body_only() -> None:
    first_context = {"request_id": "request-one", "user_id": "user-one", "authorization": "Bearer first-token"}
    second_context = {"request_id": "request-two", "user_id": "user-two", "authorization": "Bearer second-token"}
    params = {"select": ["id", "subject"], "top": 5}
    body = {"message": {"importance": "normal", "body": "Hello"}, "subject": "Quarterly update"}

    assert normalize_payload_for_hash({"params": params, "body": body}) == {
        "body": {"message": {"body": "Hello", "importance": "normal"}, "subject": "Quarterly update"},
        "params": {"select": ["id", "subject"], "top": 5},
    }
    assert compute_invoke_payload_hash(params=params, body=body) == compute_invoke_payload_hash(
        params={"top": 5, "select": ["id", "subject"]},
        body={"subject": "Quarterly update", "message": {"body": "Hello", "importance": "normal"}},
    )
    assert compute_invoke_payload_hash(params=params, body=body) == compute_invoke_payload_hash(
        params=params,
        body=body,
    )
    assert first_context != second_context
