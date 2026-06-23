import pytest
from lfx.components import WorkspaceMemoryProbe as TopLevelWorkspaceMemoryProbe
from lfx.components import workspace
from lfx.components.workspace import workspace_memory_probe
from lfx.components.workspace.workspace_memory_probe import WorkspaceMemoryProbe
from lfx.observability.workspace import workspace_observation_context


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
