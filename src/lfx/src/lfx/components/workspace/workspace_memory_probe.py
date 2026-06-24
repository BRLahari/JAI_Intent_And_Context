from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from typing import ClassVar, Literal

from pydantic import BaseModel, Field, create_model

from lfx.base.langchain_utilities.model import LCToolComponent
from lfx.field_typing import Tool  # noqa: TC001 - Component introspection resolves return type hints at runtime.
from lfx.io import BoolInput, DropdownInput, MessageTextInput, Output
from lfx.observability.workspace import emit_memory_entry_nowait, get_workspace_observation_context
from lfx.schema.data import Data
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


class WorkspaceMemoryProbe(LCToolComponent):
    display_name = "Workspace Memory Probe"
    description = "Store, recall, update, or clear a deterministic workspace memory probe value."
    icon = "Brain"
    name = "workspace_memory_probe"

    _workspace_memory_store: ClassVar[OrderedDict[tuple[str, str, str], str]] = OrderedDict()
    _fallback_memory_store: ClassVar[OrderedDict[tuple[str, str, str], str]] = OrderedDict()
    _probe_result_cache: tuple[tuple[str, str, str, str, bool, str | None, str | None], Message] | None = None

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
            tool_mode=True,
        ),
        BoolInput(
            name="rollback_allowed",
            display_name="Rollback Allowed",
            info="Whether this memory operation can be rolled back.",
            value=False,
            advanced=True,
            tool_mode=True,
        ),
        MessageTextInput(
            name="reason",
            display_name="Reason",
            info="Safe reason metadata for this probe operation.",
            value="",
            advanced=True,
            tool_mode=True,
        ),
    ]

    outputs = [
        Output(name="api_run_model", display_name="JSON", method="run_model"),
        Output(name="api_build_tool", display_name="Tool", method="build_tool"),
        Output(display_name="Result", name="result", method="run_probe"),
    ]

    class WorkspaceMemoryProbeSchema(BaseModel):
        memory_key: str = Field(description="Key for the deterministic workspace memory probe value.")
        memory_value: str | None = Field(default=None, description="Value to store for write operations.")
        operation: MemoryOperation = Field(
            default="store",
            description="Memory operation: store/write/update/retrieve/get/recall/delete/clear.",
        )
        scope: Literal["run", "session", "user", "private", "sensitive", "restricted"] = Field(
            default="run",
            description="Workspace memory scope for this probe value.",
        )
        rollback_allowed: bool = Field(default=False, description="Whether this memory operation can be rolled back.")
        reason: str | None = Field(default=None, description="Safe reason metadata for this probe operation.")

    @staticmethod
    def _normalize_operation_value(operation_value: str | None) -> MemoryOperation:
        operation = str(operation_value or "store").strip().lower()
        if operation in _WRITE_OPERATIONS | _READ_OPERATIONS | _CLEAR_OPERATIONS:
            return operation  # type: ignore[return-value]
        msg = f"Unsupported workspace memory operation: {operation_value}"
        raise ValueError(msg)

    def _normalized_operation(self) -> MemoryOperation:
        return self._normalize_operation_value(getattr(self, "operation", "store"))

    @staticmethod
    def _normalize_scope_value(scope_value: str | None) -> str:
        scope = str(scope_value or "run").strip().lower()
        if scope in _VALID_SCOPES:
            return scope
        msg = f"Unsupported workspace memory scope: {scope_value}"
        raise ValueError(msg)

    def _normalized_scope(self) -> str:
        return self._normalize_scope_value(getattr(self, "scope", "run"))

    def _safe_metadata(self, operation: MemoryOperation, scope: str) -> dict[str, str | bool]:
        return {
            "component": self.name,
            "source": self.__class__.__name__,
            "operation": operation,
            "scope": scope,
            "rollback_allowed": bool(getattr(self, "rollback_allowed", False)),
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
                str(part) for part in (getattr(graph, "flow_id", None), getattr(graph, "session_id", None)) if part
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
        memory_key = str(getattr(self, "memory_key", "") or "")
        if context_key is None:
            return self._fallback_memory_store, (self._fallback_context_key(), scope, memory_key)
        return self._workspace_memory_store, (context_key[1], scope, memory_key)

    def _emit_observation(self, operation: MemoryOperation, scope: str, observed_value: str | None) -> None:
        if operation in _READ_OPERATIONS:
            return
        emit_memory_entry_nowait(
            str(getattr(self, "memory_key", "") or ""),
            value=observed_value,
            scope=scope,
            operation="delete" if operation in _CLEAR_OPERATIONS else operation,
            source=self.name,
            reason=str(getattr(self, "reason", "") or "") or None,
            rollback_allowed=bool(getattr(self, "rollback_allowed", False)),
            metadata=self._safe_metadata(operation, scope),
        )

    def _probe_cache_key(
        self, operation: MemoryOperation, scope: str, memory_key: str, memory_value: str
    ) -> tuple[str, str, str, str, bool, str | None, str | None]:
        context_key = self._workspace_context_key(scope)
        fallback_key = None if context_key is not None else self._fallback_context_key()
        return (
            operation,
            scope,
            memory_key,
            memory_value,
            bool(getattr(self, "rollback_allowed", False)),
            str(getattr(self, "reason", "") or "") or None,
            context_key[1] if context_key is not None else fallback_key,
        )

    def _cached_probe_result(
        self, cache_key: tuple[str, str, str, str, bool, str | None, str | None]
    ) -> Message | None:
        cached = self._probe_result_cache
        if cached is None:
            return None
        cached_key, cached_message = cached
        if cached_key != cache_key:
            return None
        self.status = cached_message.text
        return cached_message

    def _cache_probe_result(
        self, cache_key: tuple[str, str, str, str, bool, str | None, str | None], message: Message
    ) -> None:
        self._probe_result_cache = (cache_key, message)

    def run_probe(self) -> Message:
        operation = self._normalized_operation()
        scope = self._normalized_scope()
        memory_key = str(getattr(self, "memory_key", "") or "")
        memory_value = str(getattr(self, "memory_value", "") or "")
        cache_key = self._probe_cache_key(operation, scope, memory_key, memory_value)
        cached_result = self._cached_probe_result(cache_key)
        if cached_result is not None:
            return cached_result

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
        message = Message(text=text)
        self._cache_probe_result(cache_key, message)
        return message

    def run_model(self) -> list[Data]:
        result = self.run_probe()
        return [Data(data={"result": result.text, "component": self.name}, text=result.text)]

    def _configured_memory_value(self) -> str | None:
        value = getattr(self, "memory_value", None)
        if value is None:
            return None
        return str(value)

    def _configured_operation(self) -> MemoryOperation:
        return self._normalize_operation_value(getattr(self, "operation", "store"))

    def _configured_scope(self) -> str:
        return self._normalize_scope_value(getattr(self, "scope", "run"))

    def _configured_reason(self) -> str | None:
        reason = str(getattr(self, "reason", "") or "")
        return reason or None

    def _build_tool_schema(self) -> type[BaseModel]:
        return create_model(
            "WorkspaceMemoryProbeSchema",
            memory_key=(str, Field(description="Key for the deterministic workspace memory probe value.")),
            memory_value=(
                str | None,
                Field(default=None, description="Value to store for write operations."),
            ),
            operation=(
                MemoryOperation,
                Field(
                    default=self._configured_operation(),
                    description="Memory operation: store/write/update/retrieve/get/recall/delete/clear.",
                ),
            ),
            scope=(
                Literal["run", "session", "user", "private", "sensitive", "restricted"],
                Field(default=self._configured_scope(), description="Workspace memory scope for this probe value."),
            ),
            rollback_allowed=(
                bool,
                Field(
                    default=bool(getattr(self, "rollback_allowed", False)),
                    description="Whether this memory operation can be rolled back.",
                ),
            ),
            reason=(
                str | None,
                Field(default=self._configured_reason(), description="Safe reason metadata for this probe operation."),
            ),
            __base__=BaseModel,
        )

    def build_tool(self) -> Tool:
        from langchain_core.tools import StructuredTool

        return StructuredTool.from_function(
            name="workspace_memory_probe",
            description="Store, recall, update, or clear a deterministic workspace memory probe value.",
            func=self._run_tool,
            args_schema=self._build_tool_schema(),
            tags=["workspace_memory_probe"],
            metadata={
                "display_name": "workspace_memory_probe",
                "display_description": "Store, recall, update, or clear a deterministic workspace memory probe value.",
            },
        )

    async def _get_tools(self) -> list[Tool]:
        return [self.build_tool()]

    def _run_tool(
        self,
        memory_key: str,
        memory_value: str | None = None,
        operation: MemoryOperation | None = None,
        scope: str | None = None,
        rollback_allowed: bool | None = None,  # noqa: FBT001
        reason: str | None = None,
    ) -> str:
        component = deepcopy(self)
        return component.run_tool_on_isolated_component(
            memory_key=memory_key,
            memory_value=memory_value,
            operation=operation,
            scope=scope,
            rollback_allowed=rollback_allowed,
            reason=reason,
        )

    def run_tool_on_isolated_component(
        self,
        memory_key: str,
        memory_value: str | None = None,
        operation: MemoryOperation | None = None,
        scope: str | None = None,
        rollback_allowed: bool | None = None,  # noqa: FBT001
        reason: str | None = None,
    ) -> str:
        self.memory_key = memory_key
        self.memory_value = self._configured_memory_value() if memory_value is None else memory_value
        self.operation = (
            self._configured_operation() if operation is None else self._normalize_operation_value(operation)
        )
        self.scope = self._configured_scope() if scope is None else self._normalize_scope_value(scope)
        self.rollback_allowed = (
            bool(getattr(self, "rollback_allowed", False)) if rollback_allowed is None else rollback_allowed
        )
        self.reason = self._configured_reason() if reason is None else reason
        return self.run_probe().text
