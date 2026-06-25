import ast
import asyncio
from textwrap import dedent

import pytest
from lfx.custom.validate import (
    _get_module_fallbacks,
    _resolve_attribute,
    create_class,
    create_function,
    execute_function,
    prepare_global_scope,
)
from lfx.observability.workspace import (
    MemoryEntryObservation,
    WorkspaceObservationContext,
    set_workspace_observation_recorder,
    workspace_observation_context,
)


class FakeMemoryRecorder:
    def __init__(self) -> None:
        self.memory: list[tuple[WorkspaceObservationContext, MemoryEntryObservation]] = []

    async def record_memory_entry(
        self,
        context: WorkspaceObservationContext,
        observation: MemoryEntryObservation,
    ) -> None:
        self.memory.append((context, observation))


def test_importing_langflow_module_in_lfx():
    code = dedent("""from langflow.custom import   Component
class TestComponent(Component):
    def some_method(self):
        pass
    """)
    result = create_class(code, "TestComponent")
    assert result.__name__ == "TestComponent"


def test_importing_langflow_logging_in_lfx():
    """Test that langflow.logging can be imported in lfx context without errors."""
    code = dedent("""
from langflow.logging import logger, configure
from langflow.custom import Component

class TestLoggingComponent(Component):
    def some_method(self):
        # Test that both logger and configure work
        configure(log_level="INFO")
        logger.info("Test message from component")
        return "success"
    """)
    result = create_class(code, "TestLoggingComponent")
    assert result.__name__ == "TestLoggingComponent"


def test_create_class_future_annotations_with_type_checking():
    """Regression test for issue #12776.

     `from __future__ import annotations` must act as a compiler directive so that TYPE_CHECKING-only
    imports don't raise NameError at classdefinition time.
    """
    code = dedent("""
from __future__ import annotations
from typing import TYPE_CHECKING
from langflow.custom import Component

if TYPE_CHECKING:
    from typing import List

class TypeCheckingComponent(Component):
    display_name = "Test"

    def build(self, value: List[str]) -> str:
        return str(value)
    """)
    result = create_class(code, "TypeCheckingComponent")
    assert result.__name__ == "TypeCheckingComponent"
    # With PEP 563 active, annotations should be stored as strings rather than evaluated
    hints = result.build.__annotations__
    assert hints.get("value") == "List[str]"
    assert hints.get("return") == "str"


def test_execute_function_supports_aliased_dotted_imports():
    code = dedent("""
import urllib.request as request

def to_url(path):
    return request.pathname2url(path)
""")
    assert execute_function(code, "to_url", "folder name/file.txt") == "folder%20name/file.txt"


def test_execute_function_supports_non_aliased_dotted_imports():
    """Regression test: `import urllib.request` then using `urllib.request.X` in execute_function."""
    code = dedent("""
import urllib.request

def to_url(path):
    return urllib.request.pathname2url(path)
""")
    assert execute_function(code, "to_url", "folder name/file.txt") == "folder%20name/file.txt"


def test_execute_function_supports_deep_dotted_imports():
    """Ensure 3+ level dotted imports work (e.g., import xml.etree.ElementTree)."""
    code = dedent("""
import xml.etree.ElementTree

def make_root(tag):
    return xml.etree.ElementTree.Element(tag).tag
""")
    assert execute_function(code, "make_root", "root") == "root"


def test_create_function_supports_dotted_imports():
    code = dedent("""
import urllib.request

def to_url(path):
    return urllib.request.pathname2url(path)
""")
    func = create_function(code, "to_url")
    assert func("folder name/file.txt") == "folder%20name/file.txt"


def test_prepare_global_scope_keeps_top_level_package_for_dotted_imports():
    module = ast.parse(
        dedent("""
import urllib.request

def to_url(path):
    return urllib.request.pathname2url(path)
""")
    )
    scope = prepare_global_scope(module)

    assert "urllib" in scope
    assert scope["urllib"].request.pathname2url("folder name/file.txt") == "folder%20name/file.txt"


def test_prepare_global_scope_supports_aliased_from_imports():
    """Regression test: `from X import Y as Z` must bind Z in scope, not Y."""
    module = ast.parse(
        dedent("""
from urllib.request import pathname2url as to_url_path

def to_url(path):
    return to_url_path(path)
""")
    )
    scope = prepare_global_scope(module)

    assert "to_url_path" in scope
    assert "pathname2url" not in scope
    assert scope["to_url_path"]("folder name/file.txt") == "folder%20name/file.txt"


def test_create_class_supports_aliased_from_imports():
    """End-to-end: a component using `from X import Y as Z` should load and Z is usable."""
    code = dedent("""
from urllib.request import pathname2url as to_url_path
from lfx.custom import Component

class AliasedImportComponent(Component):
    def to_url(self, path):
        return to_url_path(path)
""")
    cls = create_class(code, "AliasedImportComponent")
    assert cls.__name__ == "AliasedImportComponent"
    assert cls().to_url("folder name/file.txt") == "folder%20name/file.txt"


def test_create_class_supports_top_level_try_except_import_fallback():
    """Top-level try/except import fallbacks must be available to component methods."""
    code = dedent("""
from lfx.custom import Component
from lfx.io import Output
from lfx.schema.message import Message

try:
    from definitely_missing_workspace_module import get_workspace_observation_context
except Exception:
    def get_workspace_observation_context():
        return None

class TryFallbackComponent(Component):
    outputs = [Output(name="result", method="result")]

    def result(self) -> Message:
        ctx = get_workspace_observation_context()
        return Message(text="ok" if ctx is None else "ctx")
""")
    cls = create_class(code, "TryFallbackComponent")

    assert cls().result().text == "ok"


def test_create_class_supports_top_level_successful_try_import():
    """A function imported in a successful top-level try block must remain callable."""
    code = dedent("""
from lfx.custom import Component
from lfx.io import Output
from lfx.schema.message import Message

try:
    from lfx.observability.workspace import get_workspace_observation_context
except Exception:
    def get_workspace_observation_context():
        return None

class TryImportComponent(Component):
    outputs = [Output(name="result", method="result")]

    def result(self) -> Message:
        ctx = get_workspace_observation_context()
        return Message(text="ok" if ctx is None else "ctx")
""")
    cls = create_class(code, "TryImportComponent")

    assert cls().result().text in {"ok", "ctx"}


MEMORY_PROBE_COMPONENT_CODE = dedent("""
from __future__ import annotations

from lfx.custom import Component
from lfx.io import DropdownInput, MessageTextInput, Output
from lfx.schema.message import Message

_READ_OPERATIONS = {"retrieve", "get", "recall", "read"}
_WRITE_OPERATIONS = {"store", "write", "update"}
_DELETE_OPERATIONS = {"clear", "delete"}
_STORE = {}


class WorkspaceMemoryProbe(Component):
    inputs = [
        DropdownInput(
            name="operation",
            display_name="Operation",
            options=["store", "recall", "update", "delete", "clear"],
            value="store",
            tool_mode=True,
        ),
        MessageTextInput(name="memory_key", display_name="Memory Key", tool_mode=True),
        MessageTextInput(name="memory_value", display_name="Memory Value", required=False, tool_mode=True),
    ]
    outputs = [
        Output(
            name="workspace_memory_probe",
            display_name="Workspace Memory Probe",
            method="workspace_memory_probe",
        ),
    ]

    def _get_workspace_context(self):
        try:
            from lfx.observability.workspace import get_workspace_observation_context
        except Exception:
            return None
        return get_workspace_observation_context()

    def _emit_memory_observation(self, memory_key: str, memory_value: str, operation: str) -> None:
        if operation in _READ_OPERATIONS or self._get_workspace_context() is None:
            return
        try:
            from lfx.observability.workspace import emit_memory_entry_nowait
        except Exception:
            return
        emit_memory_entry_nowait(
            memory_key,
            value=memory_value,
            scope="run",
            operation=operation,
            source="workspace_memory_probe",
            metadata={"component": "WorkspaceMemoryProbe"},
        )

    def workspace_memory_probe(self) -> Message:
        operation = (self.operation or "store").strip().lower()
        memory_key = (self.memory_key or "memory_smoke_code").strip() or "memory_smoke_code"
        memory_value = (self.memory_value or "ORCHID-731").strip() or "ORCHID-731"

        if operation in _WRITE_OPERATIONS:
            _STORE[memory_key] = memory_value
            self._emit_memory_observation(memory_key, memory_value, operation)
            return Message(text=f"MEM_STORED: {memory_key}={memory_value}")

        if operation in _DELETE_OPERATIONS:
            old_value = _STORE.pop(memory_key, "")
            self._emit_memory_observation(memory_key, old_value, "delete")
            return Message(text=f"MEM_CLEARED: {memory_key}")

        recalled_value = _STORE.get(memory_key, "MEM_NOT_FOUND")
        return Message(text=f"MEM_RECALLED: {memory_key}={recalled_value}")
""")


def test_memory_probe_custom_component_exposes_single_active_action() -> None:
    cls = create_class(MEMORY_PROBE_COMPONENT_CODE, "WorkspaceMemoryProbe")

    assert [output.name for output in cls.outputs] == ["workspace_memory_probe"]
    assert {"build_tool", "run_probe", "run_model"}.isdisjoint({output.name for output in cls.outputs})
    assert {"build_tool", "run_probe", "run_model"}.isdisjoint({output.method for output in cls.outputs})


def test_memory_probe_custom_component_store_and_recall_without_workspace_context() -> None:
    cls = create_class(MEMORY_PROBE_COMPONENT_CODE, "WorkspaceMemoryProbe")

    component = cls()
    component.set(operation="store", memory_key="custom_memory_key", memory_value="CERULEAN-992")
    assert component.workspace_memory_probe().text == "MEM_STORED: custom_memory_key=CERULEAN-992"

    component.set(operation="recall", memory_key="custom_memory_key", memory_value="")
    assert component.workspace_memory_probe().text == "MEM_RECALLED: custom_memory_key=CERULEAN-992"


def test_memory_probe_custom_component_store_emits_with_workspace_context() -> None:
    async def run() -> None:
        cls = create_class(MEMORY_PROBE_COMPONENT_CODE, "WorkspaceMemoryProbe")
        component = cls()
        component.set(operation="store", memory_key="memory_smoke_code", memory_value="ORCHID-731")
        recorder = FakeMemoryRecorder()

        with workspace_observation_context(run_id="run-1") as context:
            async with set_workspace_observation_recorder(recorder):
                assert component.workspace_memory_probe().text == "MEM_STORED: memory_smoke_code=ORCHID-731"
                await asyncio.sleep(0.01)

        assert len(recorder.memory) == 1
        recorded_context, observation = recorder.memory[0]
        assert recorded_context == context
        assert observation.key == "memory_smoke_code"
        assert observation.value == "ORCHID-731"
        assert observation.operation == "store"
        assert observation.source == "workspace_memory_probe"

    asyncio.run(run())


# ---------------------------------------------------------------------------
# _get_module_fallbacks
# ---------------------------------------------------------------------------
class TestGetModuleFallbacks:
    def test_no_fallback_for_unrelated_module(self):
        assert _get_module_fallbacks("requests") == ["requests"]

    def test_langflow_falls_back_to_lfx(self):
        result = _get_module_fallbacks("langflow.custom")
        assert result == ["langflow.custom", "lfx.custom"]

    def test_langflow_deep_path(self):
        result = _get_module_fallbacks("langflow.custom.validate")
        assert result == ["langflow.custom.validate", "lfx.custom.validate"]

    def test_langchain_falls_back_to_langchain_classic(self):
        result = _get_module_fallbacks("langchain.memory")
        assert result == ["langchain.memory", "langchain_classic.memory"]

    def test_langchain_deep_path(self):
        result = _get_module_fallbacks("langchain.chains.base")
        assert result == ["langchain.chains.base", "langchain_classic.chains.base"]

    def test_langchain_community_not_remapped(self):
        assert _get_module_fallbacks("langchain_community.tools") == ["langchain_community.tools"]

    def test_langchain_core_not_remapped(self):
        assert _get_module_fallbacks("langchain_core.messages") == ["langchain_core.messages"]

    def test_bare_langchain_no_fallback(self):
        assert _get_module_fallbacks("langchain") == ["langchain"]

    def test_bare_langflow_no_fallback(self):
        assert _get_module_fallbacks("langflow") == ["langflow"]

    def test_only_first_occurrence_replaced(self):
        result = _get_module_fallbacks("langchain.langchain.nested")
        assert result == ["langchain.langchain.nested", "langchain_classic.langchain.nested"]

    def test_original_always_first(self):
        """The original module is always tried first."""
        for name in ["langflow.custom", "langchain.agents", "requests"]:
            assert _get_module_fallbacks(name)[0] == name


# ---------------------------------------------------------------------------
# _resolve_attribute
# ---------------------------------------------------------------------------
class TestResolveAttribute:
    # -- attributes that exist in langchain 1.0 (no fallback needed) --

    def test_resolves_existing_attribute(self):
        import langchain.agents as mod

        result = _resolve_attribute(mod, "langchain.agents", "create_react_agent")
        assert result is not None

    def test_resolves_existing_tool_attribute(self):
        import langchain.tools as mod

        result = _resolve_attribute(mod, "langchain.tools", "tool")
        assert callable(result)

    # -- attributes removed in langchain 1.0 (attribute-level fallback) --

    def test_falls_back_for_agent_executor(self):
        import langchain.agents as mod
        from langchain_classic.agents import AgentExecutor

        result = _resolve_attribute(mod, "langchain.agents", "AgentExecutor")
        assert result is AgentExecutor

    def test_falls_back_for_base_single_action_agent(self):
        import langchain.agents as mod
        from langchain_classic.agents import BaseSingleActionAgent

        result = _resolve_attribute(mod, "langchain.agents", "BaseSingleActionAgent")
        assert result is BaseSingleActionAgent

    def test_falls_back_for_structured_tool(self):
        import langchain.tools as mod
        from langchain_classic.tools import StructuredTool

        result = _resolve_attribute(mod, "langchain.tools", "StructuredTool")
        assert result is StructuredTool

    # -- non-langchain modules should not fall back --

    def test_no_fallback_for_non_langchain_module(self):
        import os

        with pytest.raises(ImportError, match="Cannot import name 'nonexistent'"):
            _resolve_attribute(os, "os", "nonexistent")

    def test_no_fallback_for_langchain_core(self):
        """langchain_core is not remapped to langchain_classic."""
        import langchain_core.messages as mod

        with pytest.raises((ImportError, AttributeError)):
            _resolve_attribute(mod, "langchain_core.messages", "TotallyFakeClass")

    # -- truly missing attributes should still raise --

    def test_missing_attribute_in_both_raises(self):
        import langchain.agents as mod

        with pytest.raises((ImportError, AttributeError, ModuleNotFoundError)):
            _resolve_attribute(mod, "langchain.agents", "CompletelyFakeClassName")


# ---------------------------------------------------------------------------
# create_class backwards compatibility (end-to-end through prepare_global_scope)
# ---------------------------------------------------------------------------
class TestLangchainClassicBackwardsCompat:
    """Test that old flows with pre-1.0 langchain imports still load."""

    # -- removed modules (module-level fallback) --

    def test_from_langchain_memory(self):
        code = dedent("""
from langchain.memory import ConversationBufferMemory
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return ConversationBufferMemory
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_from_langchain_schema(self):
        code = dedent("""
from langchain.schema import AgentAction
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return AgentAction
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_from_langchain_chains(self):
        code = dedent("""
from langchain.chains.base import Chain
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return Chain
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_from_langchain_callbacks(self):
        code = dedent("""
from langchain.callbacks.base import BaseCallbackHandler
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return BaseCallbackHandler
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_from_langchain_llms(self):
        code = dedent("""
from langchain.llms.base import BaseLLM
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return BaseLLM
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_from_langchain_prompts(self):
        code = dedent("""
from langchain.prompts import PromptTemplate
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return PromptTemplate
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_from_langchain_output_parsers(self):
        code = dedent("""
from langchain.output_parsers import PydanticOutputParser
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return PydanticOutputParser
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_from_langchain_text_splitter(self):
        code = dedent("""
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return RecursiveCharacterTextSplitter
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_from_langchain_document_loaders(self):
        code = dedent("""
from langchain.document_loaders.base import BaseLoader
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return BaseLoader
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_from_langchain_retrievers(self):
        code = dedent("""
from langchain.retrievers import ContextualCompressionRetriever
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return ContextualCompressionRetriever
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_from_langchain_vectorstores(self):
        code = dedent("""
from langchain.vectorstores.base import VectorStore
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return VectorStore
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    # -- existing modules with removed attributes (attribute-level fallback) --

    def test_from_langchain_agents_agent_executor(self):
        code = dedent("""
from langchain.agents import AgentExecutor
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return AgentExecutor
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_from_langchain_tools_structured_tool(self):
        code = dedent("""
from langchain.tools import StructuredTool
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return StructuredTool
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    # -- multiple imports from the same removed module --

    def test_multiple_imports_from_removed_module(self):
        code = dedent("""
from langchain.schema import AgentAction, AgentFinish
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return AgentAction, AgentFinish
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    # -- mixing old and new imports in the same component --

    def test_mixed_old_and_new_imports(self):
        code = dedent("""
from langchain.agents import create_react_agent
from langchain.memory import ConversationBufferMemory
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return create_react_agent, ConversationBufferMemory
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    # -- langchain 1.0 native imports still work --

    def test_langchain_1_0_agents_import(self):
        code = dedent("""
from langchain.agents import create_react_agent
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return create_react_agent
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    def test_langchain_1_0_tools_import(self):
        code = dedent("""
from langchain.tools import tool
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return tool
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"

    # -- langchain_core imports are not affected --

    def test_langchain_core_import_unaffected(self):
        code = dedent("""
from langchain_core.messages import HumanMessage
from langflow.custom import Component

class Comp(Component):
    def run(self):
        return HumanMessage
        """)
        result = create_class(code, "Comp")
        assert result.__name__ == "Comp"
