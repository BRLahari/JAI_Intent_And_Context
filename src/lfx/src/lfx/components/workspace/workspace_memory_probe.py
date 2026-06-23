from __future__ import annotations

from collections import OrderedDict
from typing import ClassVar, Literal

from lfx.custom.custom_component.component import Component
from lfx.io import BoolInput, DropdownInput, MessageTextInput, Output
from lfx.observability.workspace import emit_memory_entry_nowait, get_workspace_observation_context
from lfx.schema.message import Message

MemoryOperation = Literal["store", "write", "update", "retrieve", "get", "recall", "delete", "clear"]
_WRITE_OPERATIONS = {"store", "write", "update"}
_READ_OPERATIONS = {"retrieve", "get", "recall"}
_CLEAR_OPERATIONS = {"delete", "clear"}
_VALID_SCOPES = {"run", "session", "user", "private", "sensitive", "restricted"}
_SCOPE_OPTIONS = ["run", "session", "user", "private", "sensitive", "restricted"]
_PRIVATE_SCOPES = {"private", "sensitive", "restricted"}
_RUN_SCOPES = {"run", *_PRIVATE_SCOPES}
_MAX_MEMORY_ENTRIES = 1024
_MAX_STORED_VALUE_LENGTH = 2000


class WorkspaceMemoryProbe(Component):
    display_name = "Workspace Memory Probe"
    description = "Stores, recalls, or clears a deterministic workspace memory probe value."
    icon = "Brain"
    name = "workspace_memory_probe"

    _workspace_memory_store: ClassVar[OrderedDict[tuple[str, str, str], str]] = OrderedDict()
    _fallback_memory_store: ClassVar[OrderedDict[tuple[str, str, str], str]] = OrderedDict()

    inputs = [
        MessageTextInput(
            name="memory_key",
            display_name="Memory Key",
            info="Key for the probe memory entry.",
            value="probe_key",
            tool_mode=True,
        ),
        MessageTextInput(
            name="memory_value",
            display_name="Memory Value",
            info="Value to store for write operations.",
            value="probe_value",
            tool_mode=True,
            trace_as_input=False,
            trace_as_metadata=False,
        ),
        DropdownInput(
            name="operation",
            display_name="Operation",
            options=["store", "write", "update", "retrieve", "get", "recall", "delete", "clear"],
            value="store",
            info="Memory operation to perform.",
            tool_mode=True,
        ),
        DropdownInput(
            name="scope",
            display_name="Scope",
            options=_SCOPE_OPTIONS,
            value="run",
            info="Workspace memory scope for the observation.",
            advanced=True,
        ),
        BoolInput(
            name="rollback_allowed",
            display_name="Rollback Allowed",
            info="Whether this memory operation can be rolled back.",
            value=False,
            advanced=True,
        ),
        MessageTextInput(
            name="reason",
            display_name="Reason",
            info="Safe reason metadata for this probe operation.",
            value="",
            advanced=True,
        ),
    ]

    outputs = [
        Output(display_name="Result", name="result", method="run_probe"),
    ]

    def _normalized_operation(self) -> MemoryOperation:
        operation = str(self.operation or "store").strip().lower()
        if operation in _WRITE_OPERATIONS | _READ_OPERATIONS | _CLEAR_OPERATIONS:
            return operation  # type: ignore[return-value]
        msg = f"Unsupported workspace memory operation: {self.operation}"
        raise ValueError(msg)

    def _normalized_scope(self) -> str:
        scope = str(self.scope or "run").strip().lower()
        if scope in _VALID_SCOPES:
            return scope
        msg = f"Unsupported workspace memory scope: {self.scope}"
        raise ValueError(msg)

    def _safe_metadata(self, operation: MemoryOperation, scope: str) -> dict[str, str | bool]:
        return {
            "component": self.name,
            "source": self.__class__.__name__,
            "operation": operation,
            "scope": scope,
            "rollback_allowed": bool(self.rollback_allowed),
        }

    def _workspace_context_key(self, scope: str) -> tuple[str, str] | None:
        context = get_workspace_observation_context()
        if context is None:
            return None

        if scope == "session":
            context_parts = (context.user_id, context.source_flow_id, context.session_id)
        elif scope == "user":
            context_parts = (scope, context.user_id)
        elif scope in _RUN_SCOPES:
            context_parts = (context.run_id, context.source_flow_id, context.user_id)
        else:
            context_parts = (
                context.run_id,
                context.session_id,
                context.message_id,
                context.source_flow_id,
                context.user_id,
            )

        context_key = ":".join(part for part in context_parts if part)
        if not context_key:
            return None
        return ("workspace", context_key)

    def _fallback_context_key(self) -> str:
        graph = getattr(self, "graph", None)
        user_id = getattr(self, "_user_id", None) or getattr(graph, "user_id", None) or "anonymous"
        context_parts = [str(user_id)]
        if graph is not None:
            context_parts.extend(
                str(part)
                for part in (getattr(graph, "flow_id", None), getattr(graph, "session_id", None))
                if part
            )
        session_id = getattr(self, "_session_id", None)
        if session_id:
            context_parts.append(str(session_id))
        context_parts.append(self.name)
        return ":".join(context_parts)

    @staticmethod
    def _stored_value(value: str) -> str:
        return value[:_MAX_STORED_VALUE_LENGTH]

    @staticmethod
    def _remember(store: OrderedDict, key: tuple, value: str) -> None:
        store[key] = WorkspaceMemoryProbe._stored_value(value)
        store.move_to_end(key)
        while len(store) > _MAX_MEMORY_ENTRIES:
            store.popitem(last=False)

    def _store_for_scope(self, scope: str) -> tuple[OrderedDict, tuple]:
        context_key = self._workspace_context_key(scope)
        if context_key is None:
            return self._fallback_memory_store, (self._fallback_context_key(), scope, str(self.memory_key or ""))
        return self._workspace_memory_store, (context_key[1], scope, str(self.memory_key or ""))

    def _emit_observation(self, operation: MemoryOperation, scope: str, observed_value: str | None) -> None:
        if operation in _READ_OPERATIONS:
            return
        emit_memory_entry_nowait(
            str(self.memory_key or ""),
            value=observed_value,
            scope=scope,
            operation="delete" if operation in _CLEAR_OPERATIONS else operation,
            source=self.name,
            reason=str(self.reason or "") or None,
            rollback_allowed=bool(self.rollback_allowed),
            metadata=self._safe_metadata(operation, scope),
        )

    def run_probe(self) -> Message:
        operation = self._normalized_operation()
        scope = self._normalized_scope()
        memory_key = str(self.memory_key or "")
        memory_value = str(self.memory_value or "")
        store, store_key = self._store_for_scope(scope)
        observed_value = memory_value

        if operation in _WRITE_OPERATIONS:
            self._remember(store, store_key, memory_value)
            if scope in _PRIVATE_SCOPES:
                text = f"MEM_STORED: {memory_key}"
            else:
                text = f"MEM_STORED: {memory_key}={memory_value}"
        elif operation in _READ_OPERATIONS:
            value = store.get(store_key, "")
            observed_value = None
            text = f"MEM_RECALLED: {memory_key}" if scope in _PRIVATE_SCOPES else f"MEM_RECALLED: {memory_key}={value}"
        else:
            observed_value = store.pop(store_key, "")
            text = f"MEM_CLEARED: {memory_key}"

        self._emit_observation(operation, scope, observed_value)
        self.status = text
        return Message(text=text)
