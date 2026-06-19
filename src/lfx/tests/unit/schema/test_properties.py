from lfx.schema.properties import Properties


def test_usage_includes_tool_usage_can_be_assigned_and_serialized() -> None:
    properties = Properties()

    properties.usage_includes_tool_usage = True

    assert properties.usage_includes_tool_usage is True
    assert properties.model_dump()["usage_includes_tool_usage"] is True
