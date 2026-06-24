import asyncio

import pytest
from lfx.components import WorkspaceMemoryProbe as TopLevelWorkspaceMemoryProbe
from lfx.components import workspace
from lfx.components.workspace import workspace_memory_probe
from lfx.components.workspace.workspace_memory_probe import WorkspaceMemoryProbe
from lfx.observability.workspace import (
    MemoryEntryObservation,
    set_workspace_observation_recorder,
    workspace_observation_context,
)


def _component(user_id: str | None = None, **kwargs):
    component = WorkspaceMemoryProbe(_user_id=user_id) if user_id else WorkspaceMemoryProbe()
    for key, value in {
        "memory_key": "alpha",
        "memory_value": "bravo",
        "operation": "store",
        "scope": "run",
        "rollback_allowed": True,
        "reason": "test probe",
        **kwargs,
    }.items():
        setattr(component, key, value)
    return component


def test_workspace_memory_probe_build_tool_has_stable_agent_name():
    tool = WorkspaceMemoryProbe().build_tool()

    assert tool.name == "workspace_memory_probe"
    assert tool.name != "custom_component"
    assert tool.description == "Store, recall, update, or clear a deterministic workspace memory probe value."


def test_workspace_memory_probe_build_tool_store_and_recall_are_visible():
    workspace_memory_probe.WorkspaceMemoryProbe._fallback_memory_store.clear()
    component = _component(user_id="tool-user")
    tool = component.build_tool()

    assert (
        tool.invoke(
            {
                "memory_key": "memory_smoke_code",
                "memory_value": "ORCHID-731",
                "operation": "store",
            }
        )
        == "MEM_STORED: memory_smoke_code=ORCHID-731"
    )
    assert (
        tool.invoke(
            {
                "memory_key": "memory_smoke_code",
                "operation": "recall",
            }
        )
        == "MEM_RECALLED: memory_smoke_code=ORCHID-731"
    )


def test_workspace_memory_probe_store_with_workspace_context_records_memory_entry():
    class FakeRecorder:
        def __init__(self):
            self.memory_entries = []

        async def record_guardrail_decision(self, context, observation):  # noqa: ARG002
            msg = "unexpected guardrail observation"
            raise AssertionError(msg)

        async def record_evidence_source(self, context, observation):  # noqa: ARG002
            msg = "unexpected evidence observation"
            raise AssertionError(msg)

        async def record_memory_entry(self, context, observation):
            self.memory_entries.append((context, observation))

    async def run_probe_with_recorder():
        recorder = FakeRecorder()

        async with set_workspace_observation_recorder(recorder):
            with workspace_observation_context(run_id="run-one", message_id="message-one", user_id="user-one"):
                result = _component(operation="store", memory_key="alpha", memory_value="bravo").run_probe()

            # emit_memory_entry_nowait schedules on the running loop. Yield once so the fake recorder runs.
            await asyncio.sleep(0)

        return result, recorder

    result, recorder = asyncio.run(run_probe_with_recorder())

    assert result.text == "MEM_STORED: alpha=bravo"
    assert len(recorder.memory_entries) == 1
    _, observation = recorder.memory_entries[0]
    assert isinstance(observation, MemoryEntryObservation)
    assert observation.key == "alpha"
    assert observation.value == "bravo"
    assert observation.scope == "run"
    assert observation.operation == "store"
    assert observation.source == "workspace_memory_probe"


def test_workspace_memory_probe_without_workspace_context_does_not_raise():
    workspace_memory_probe.WorkspaceMemoryProbe._fallback_memory_store.clear()
    component = _component(operation="store", memory_key="alpha", memory_value="bravo")

    assert component.build_tool().invoke({"memory_key": "alpha", "memory_value": "bravo"}) == "MEM_STORED: alpha=bravo"


def test_workspace_memory_probe_run_model_and_result_share_probe_execution(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    component = _component(operation="store", memory_key="alpha", memory_value="bravo")

    [data] = component.run_model()
    result = component.run_probe()

    assert data.text == "MEM_STORED: alpha=bravo"
    assert result.text == "MEM_STORED: alpha=bravo"
    assert len(calls) == 1


def test_workspace_memory_probe_run_model_and_result_share_clear_result(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    component = _component(operation="store", memory_key="alpha", memory_value="bravo")
    component.run_probe()
    calls.clear()
    component.operation = "clear"

    [data] = component.run_model()
    result = component.run_probe()

    assert data.text == "MEM_CLEARED: alpha"
    assert result.text == "MEM_CLEARED: alpha"
    assert len(calls) == 1
    assert calls[0][1]["operation"] == "delete"
    assert calls[0][1]["value"] == "bravo"


def test_workspace_memory_probe_to_toolkit_uses_real_probe_tool():
    [tool] = asyncio.run(_component().to_toolkit())

    assert tool.name == "workspace_memory_probe"
    assert tool.name != "run_model"
    assert tool.name != "build_tool"
    assert tool.name != "custom_component"
    assert (
        tool.invoke({"memory_key": "alpha", "memory_value": "bravo", "operation": "store"}) == "MEM_STORED: alpha=bravo"
    )


def test_workspace_memory_probe_tool_invocation_does_not_mutate_configured_component():
    component = _component(
        memory_key="configured-key",
        memory_value="configured-value",
        operation="store",
        scope="private",
        rollback_allowed=True,
        reason="configured reason",
    )
    tool = component.build_tool()

    assert (
        tool.invoke({"memory_key": "call-key", "memory_value": "call-value", "scope": "run"})
        == "MEM_STORED: call-key=call-value"
    )
    assert component.memory_key == "configured-key"
    assert component.memory_value == "configured-value"
    assert component.operation == "store"
    assert component.scope == "private"
    assert component.rollback_allowed is True
    assert component.reason == "configured reason"


def test_workspace_memory_probe_tool_uses_configured_optional_defaults_when_args_are_omitted():
    workspace_memory_probe.WorkspaceMemoryProbe._fallback_memory_store.clear()
    component = _component(
        user_id="default-user",
        memory_value="configured-secret",
        operation="store",
        scope="private",
        rollback_allowed=True,
        reason="configured reason",
    )
    tool = component.build_tool()

    assert tool.args_schema.model_fields["memory_value"].default is None
    assert tool.args_schema.model_fields["scope"].default == "private"
    assert tool.args_schema.model_fields["rollback_allowed"].default is True
    assert tool.invoke({"memory_key": "alpha"}) == "MEM_STORED: alpha"

    recall_tool = _component(user_id="default-user", operation="recall", scope="private").build_tool()
    assert recall_tool.invoke({"memory_key": "alpha"}) == "MEM_RECALLED: alpha"


def test_workspace_memory_probe_preserves_legacy_result_output_handle():
    outputs_by_name = {output.name: output for output in WorkspaceMemoryProbe.outputs}

    assert outputs_by_name["api_run_model"].method == "run_model"
    assert outputs_by_name["api_build_tool"].method == "build_tool"
    assert outputs_by_name["result"].method == "run_probe"


def test_workspace_memory_probe_is_available_from_top_level_components():
    assert workspace.WorkspaceMemoryProbe is WorkspaceMemoryProbe
    assert TopLevelWorkspaceMemoryProbe is WorkspaceMemoryProbe


def test_workspace_memory_probe_store_emits_safe_observation(monkeypatch):
    calls = []

    def fake_emit(*args, **kwargs):
        calls.append((args, kwargs))
        return False

    monkeypatch.setattr("lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait", fake_emit)

    result = _component(operation="store", memory_key="alpha", memory_value="bravo").run_probe()

    assert result.text == "MEM_STORED: alpha=bravo"
    assert calls == [
        (
            ("alpha",),
            {
                "value": "bravo",
                "scope": "run",
                "operation": "store",
                "source": "workspace_memory_probe",
                "reason": "test probe",
                "rollback_allowed": True,
                "metadata": {
                    "component": "workspace_memory_probe",
                    "source": "WorkspaceMemoryProbe",
                    "operation": "store",
                    "scope": "run",
                    "rollback_allowed": True,
                },
            },
        )
    ]


def test_workspace_memory_probe_recall_alias_returns_stored_value_without_emitting(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        lambda *a, **k: calls.append((a, k)),
    )
    component = _component(operation="write", memory_key="alpha", memory_value="charlie")

    component.run_probe()
    calls.clear()
    component.operation = "recall"
    component.memory_value = "ignored"
    result = component.run_probe()

    assert result.text == "MEM_RECALLED: alpha=charlie"
    assert calls == []


def test_workspace_memory_probe_run_memory_is_scoped_by_workspace_context(monkeypatch):
    def fake_emit(*args, **kwargs):  # noqa: ARG001
        return False

    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        fake_emit,
    )

    with workspace_observation_context(run_id="run-one", message_id="message-one", user_id="user-one"):
        _component(operation="store", memory_key="alpha", memory_value="run-one-value").run_probe()

    with workspace_observation_context(run_id="run-one", message_id="message-two", user_id="user-one"):
        result = _component(operation="get", memory_key="alpha").run_probe()

    assert result.text == "MEM_RECALLED: alpha=run-one-value"

    with workspace_observation_context(run_id="run-two", message_id="message-one", user_id="user-one"):
        result = _component(operation="recall", memory_key="alpha").run_probe()

    assert result.text == "MEM_RECALLED: alpha="


def test_workspace_memory_probe_session_scope_survives_new_message(monkeypatch):
    def fake_emit(*args, **kwargs):  # noqa: ARG001
        return False

    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        fake_emit,
    )

    with workspace_observation_context(
        run_id="run-one",
        session_id="session-one",
        message_id="message-one",
        source_flow_id="flow-one",
        user_id="user-one",
    ):
        _component(operation="store", scope="session", memory_key="alpha", memory_value="session-value").run_probe()

    with workspace_observation_context(
        run_id="run-two",
        session_id="session-one",
        message_id="message-two",
        source_flow_id="flow-one",
        user_id="user-one",
    ):
        result = _component(operation="recall", scope="session", memory_key="alpha").run_probe()

    assert result.text == "MEM_RECALLED: alpha=session-value"


def test_workspace_memory_probe_rejects_tenant_scope_until_trusted_tenant_context_exists(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )

    with pytest.raises(ValueError, match="Unsupported workspace memory scope"):
        _component(operation="store", scope="tenant", memory_key="alpha", memory_value="tenant-value").run_probe()
    assert calls == []


def test_workspace_memory_probe_private_store_and_recall_outputs_redact_value(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    component = _component(operation="store", scope="private", memory_key="alpha", memory_value="secret")

    result = component.run_probe()

    assert result.text == "MEM_STORED: alpha"
    assert calls[0][1]["value"] == "secret"
    assert calls[0][1]["metadata"]["scope"] == "private"

    component.operation = "recall"
    assert component.run_probe().text == "MEM_RECALLED: alpha"


def test_workspace_memory_probe_memory_value_input_is_not_traced():
    memory_value_input = next(input_ for input_ in WorkspaceMemoryProbe.inputs if input_.name == "memory_value")

    assert memory_value_input.trace_as_input is False
    assert memory_value_input.trace_as_metadata is False


def test_workspace_memory_probe_truncates_retained_values(monkeypatch):
    monkeypatch.setattr("lfx.components.workspace.workspace_memory_probe._MAX_STORED_VALUE_LENGTH", 4)

    def fake_emit(*args, **kwargs):  # noqa: ARG001
        return False

    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        fake_emit,
    )
    component = _component(operation="store", memory_key="alpha", memory_value="abcdef")

    component.run_probe()
    component.operation = "recall"

    assert component.run_probe().text == "MEM_RECALLED: alpha=abcd"


def test_workspace_memory_probe_fallback_store_survives_separate_tool_calls(monkeypatch):
    def fake_emit(*args, **kwargs):  # noqa: ARG001
        return False

    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        fake_emit,
    )
    workspace_memory_probe.WorkspaceMemoryProbe._fallback_memory_store.clear()

    _component(user_id="user-one", operation="store", memory_key="alpha", memory_value="local-value").run_probe()

    other_user_component = _component(
        user_id="user-two", operation="recall", memory_key="alpha", memory_value="ignored"
    )
    assert other_user_component.run_probe().text == "MEM_RECALLED: alpha="

    recall_component = _component(user_id="user-one", operation="recall", memory_key="alpha", memory_value="ignored")
    assert recall_component.run_probe().text == "MEM_RECALLED: alpha=local-value"


def test_workspace_memory_probe_rejects_invalid_scope_before_emitting(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )

    component = _component(scope=" conversation ")

    with pytest.raises(ValueError, match="Unsupported workspace memory scope"):
        component.run_probe()
    assert calls == []


def test_workspace_memory_probe_bounds_workspace_store(monkeypatch):
    monkeypatch.setattr("lfx.components.workspace.workspace_memory_probe._MAX_MEMORY_ENTRIES", 2)

    def fake_emit(*args, **kwargs):  # noqa: ARG001
        return False

    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        fake_emit,
    )
    workspace_memory_probe.WorkspaceMemoryProbe._workspace_memory_store.clear()

    with workspace_observation_context(run_id="bounded-run", message_id="bounded-message", user_id="user-one"):
        for key in ("one", "two", "three"):
            _component(operation="store", memory_key=key, memory_value=key).run_probe()
        assert _component(operation="recall", memory_key="one").run_probe().text == "MEM_RECALLED: one="
        assert _component(operation="recall", memory_key="two").run_probe().text == "MEM_RECALLED: two=two"
        assert _component(operation="recall", memory_key="three").run_probe().text == "MEM_RECALLED: three=three"


def test_workspace_memory_probe_clear_emits_deleted_value(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "lfx.components.workspace.workspace_memory_probe.emit_memory_entry_nowait",
        lambda *a, **k: calls.append((a, k)),
    )
    component = _component(operation="store", memory_key="alpha", memory_value="secret")

    component.run_probe()
    calls.clear()
    component.operation = "clear"
    component.memory_value = "replacement-is-not-used"
    result = component.run_probe()

    assert result.text == "MEM_CLEARED: alpha"
    assert calls[0][1]["operation"] == "delete"
    assert calls[0][1]["value"] == "secret"
    assert calls[0][1]["metadata"] == {
        "component": "workspace_memory_probe",
        "source": "WorkspaceMemoryProbe",
        "operation": "clear",
        "scope": "run",
        "rollback_allowed": True,
    }
