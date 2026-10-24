from lfx.schema.properties import Properties


def test_usage_includes_tool_usage_can_be_assigned_and_serialized() -> None:
    properties = Properties()

    properties.usage_includes_tool_usage = True

    assert properties.usage_includes_tool_usage is True
    assert properties.model_dump()["usage_includes_tool_usage"] is True


def test_redacted_usage_counts_are_unavailable():
    """Persisted shared messages remain readable after credential redaction."""
    properties = Properties.model_validate(
        {"usage": {"input_tokens": "[REDACTED]", "output_tokens": "[REDACTED]", "total_tokens": "[REDACTED]"}}
    )
    assert properties.usage is not None
    assert properties.usage.model_dump() == {"input_tokens": None, "output_tokens": None, "total_tokens": None}


def test_redacted_usage_preserves_known_counts():
    properties = Properties.model_validate({"usage": {"input_tokens": 100, "output_tokens": "[REDACTED]"}})
    assert properties.usage.input_tokens == 100
    assert properties.usage.output_tokens is None


def test_arbitrary_invalid_usage_is_not_silently_accepted():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Properties.model_validate({"usage": {"total_tokens": "not-a-count"}})
