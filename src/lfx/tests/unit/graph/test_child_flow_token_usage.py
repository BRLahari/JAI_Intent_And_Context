# ruff: noqa: E402
import json
import sys
from collections.abc import AsyncIterator
from types import ModuleType, SimpleNamespace

import pytest

langflow_module = ModuleType("langflow")
langflow_helpers_module = ModuleType("langflow.helpers")
langflow_helpers_flow_module = ModuleType("langflow.helpers.flow")


async def _get_flow_by_id_or_name_stub(**_kwargs):
    return None


langflow_helpers_flow_module.get_flow_by_id_or_name = _get_flow_by_id_or_name_stub
sys.modules.setdefault("langflow", langflow_module)
sys.modules.setdefault("langflow.helpers", langflow_helpers_module)
sys.modules.setdefault("langflow.helpers.flow", langflow_helpers_flow_module)

from lfx.base.agents.agent import LCAgentComponent
from lfx.base.flow_processing.utils import (
    accumulate_token_usage_from_result_data,
    accumulate_token_usage_from_run_outputs,
    add_usage,
)
from lfx.base.tools.component_tool import ComponentToolkit
from lfx.base.tools.flow_tool import FlowTool
from lfx.base.tools.run_flow import RunFlowBaseComponent
from lfx.components.flow_controls.sub_flow import SubFlowComponent
from lfx.custom.custom_component.component import Component
from lfx.graph.schema import ResultData, RunOutputs
from lfx.schema.message import Message
from lfx.schema.properties import Usage
from lfx.template.field.base import Output


def _run_outputs(input_tokens: int, output_tokens: int, total_tokens: int | None = None):
    return [
        RunOutputs(
            outputs=[
                ResultData(
                    token_usage=Usage(
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        total_tokens=total_tokens if total_tokens is not None else input_tokens + output_tokens,
                    )
                )
            ]
        )
    ]


def _message_usage_run_outputs(input_tokens: int, output_tokens: int, total_tokens: int | None = None):
    message = Message(text="child output")
    message.properties.usage = Usage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens if total_tokens is not None else input_tokens + output_tokens,
    )
    return [RunOutputs(outputs=[ResultData(results=message, token_usage=None)])]


def test_accumulate_token_usage_from_result_data_reads_message_properties_usage():
    message = Message(text="child output")
    message.properties.usage = Usage(input_tokens=11, output_tokens=7, total_tokens=18)

    result = accumulate_token_usage_from_result_data(ResultData(results=message, token_usage=None))

    assert result == Usage(input_tokens=11, output_tokens=7, total_tokens=18)


def test_accumulate_token_usage_from_run_outputs_reads_chat_output_message_usage():
    run_outputs = [
        RunOutputs.model_construct(
            outputs=[
                ResultData.model_construct(
                    token_usage=None,
                    results=None,
                    messages=[
                        {
                            "message": "child output",
                            "type": "text",
                            "properties": {"usage": {"input_tokens": 8, "output_tokens": 4, "total_tokens": 12}},
                        }
                    ],
                )
            ]
        )
    ]

    result = accumulate_token_usage_from_run_outputs(run_outputs)

    assert result == Usage(input_tokens=8, output_tokens=4, total_tokens=12)


def test_run_flow_base_component_pre_run_setup_clears_accumulated_tool_usage():
    component = RunFlowBaseComponent.__new__(RunFlowBaseComponent)
    component._last_run_outputs = ["stale"]
    component._token_usage = Usage(input_tokens=1, output_tokens=1, total_tokens=2)
    component._accumulated_tool_token_usage = Usage(input_tokens=9, output_tokens=9, total_tokens=18)
    component._attributes = {}

    RunFlowBaseComponent._pre_run_setup(component)

    assert component._last_run_outputs is None
    assert component._token_usage is None
    assert component.get_accumulated_token_usage() is None


@pytest.mark.asyncio
async def test_run_flow_base_component_sets_child_token_usage(monkeypatch):
    async def fake_run_flow(**_kwargs):
        return _run_outputs(10, 5)

    component = RunFlowBaseComponent.__new__(RunFlowBaseComponent)
    component.flow_name_selected = "Child"
    component.flow_id_selected = "flow-id"
    component.session_id = "session-id"
    component.user_id = "user-id"
    component._cached_flow_updated_at = None
    component.get_graph = lambda **_kwargs: SimpleNamespace()
    component._build_flow_tweak_data = dict
    component._build_inputs = lambda _tweaks: []

    monkeypatch.setattr("lfx.base.tools.run_flow.run_flow", fake_run_flow)

    result = await RunFlowBaseComponent._run_flow_with_cached_graph(component, user_id="user-id")

    assert result
    assert component._token_usage == Usage(input_tokens=10, output_tokens=5, total_tokens=15)


    RunFlowBaseComponent._pre_run_setup(component)

    assert component._last_run_outputs is None
    assert component._token_usage is None
    assert component.get_accumulated_token_usage() is None


@pytest.mark.asyncio
async def test_run_flow_base_component_sets_child_token_usage_from_chat_output_message(monkeypatch):
    async def fake_run_flow(**_kwargs):
        return _message_usage_run_outputs(12, 9)

    component = RunFlowBaseComponent.__new__(RunFlowBaseComponent)
    component.flow_name_selected = "Child"
    component.flow_id_selected = "flow-id"
    component.session_id = "session-id"
    component.user_id = "user-id"
    component._cached_flow_updated_at = None
    component.get_graph = lambda **_kwargs: SimpleNamespace()
    component._build_flow_tweak_data = dict
    component._build_inputs = lambda _tweaks: []

    monkeypatch.setattr("lfx.base.tools.run_flow.run_flow", fake_run_flow)

    await RunFlowBaseComponent._run_flow_with_cached_graph(component, user_id="user-id")

    assert component._token_usage == Usage(input_tokens=12, output_tokens=9, total_tokens=21)


@pytest.mark.asyncio
async def test_sub_flow_component_sets_child_token_usage():
    async def fake_run_flow(**_kwargs):
        return _run_outputs(4, 6)

    component = SimpleNamespace(_attributes={"flow_name": "Child"}, run_flow=fake_run_flow)

    result = await SubFlowComponent.generate_results(component)

    assert result == []
    assert component._token_usage == Usage(input_tokens=4, output_tokens=6, total_tokens=10)


@pytest.mark.asyncio
async def test_sub_flow_component_sets_child_token_usage_from_chat_output_message():
    async def fake_run_flow(**_kwargs):
        return _message_usage_run_outputs(5, 9)

    component = SimpleNamespace(_attributes={"flow_name": "Child"}, run_flow=fake_run_flow)

    await SubFlowComponent.generate_results(component)

    assert component._token_usage == Usage(input_tokens=5, output_tokens=9, total_tokens=14)


@pytest.mark.asyncio
async def test_flow_tool_accumulates_child_token_usage_across_calls(monkeypatch):
    async def fake_run_flow(**_kwargs):
        return _run_outputs(2, 3)

    tool = FlowTool(name="child_flow", description="Child flow", inputs=[])
    monkeypatch.setattr("lfx.base.tools.flow_tool.run_flow", fake_run_flow)

    await tool._arun()
    await tool._arun()

    assert tool.get_accumulated_token_usage() == Usage(input_tokens=4, output_tokens=6, total_tokens=10)


@pytest.mark.asyncio
async def test_flow_tool_accumulates_child_token_usage_from_chat_output_message(monkeypatch):
    async def fake_run_flow(**_kwargs):
        return _message_usage_run_outputs(7, 8)

    tool = FlowTool(name="child_flow", description="Child flow", inputs=[])
    monkeypatch.setattr("lfx.base.tools.flow_tool.run_flow", fake_run_flow)

    await tool._arun()

    assert tool.get_accumulated_token_usage() == Usage(input_tokens=7, output_tokens=8, total_tokens=15)


@pytest.mark.asyncio
async def test_agent_reset_clears_legacy_flow_tool_usage_between_prompts(monkeypatch):
    async def fake_run_flow(**_kwargs):
        return _run_outputs(2, 3)

    tool = FlowTool(name="child_flow", description="Child flow", inputs=[])
    monkeypatch.setattr("lfx.base.tools.flow_tool.run_flow", fake_run_flow)

    await tool._arun()
    assert tool.get_accumulated_token_usage() == Usage(input_tokens=2, output_tokens=3, total_tokens=5)

    agent = LCAgentComponent.__new__(LCAgentComponent)
    agent.tools = [tool]
    LCAgentComponent._reset_tools_accumulated_token_usage(agent)
    assert tool.get_accumulated_token_usage() is None

    await tool._arun()
    assert tool.get_accumulated_token_usage() == Usage(input_tokens=2, output_tokens=3, total_tokens=5)


class FakeStructuredToolComponent:
    description = "fake run flow"
    inputs = []
    outputs = [Output(name="flow_outputs", display_name="Flow Outputs", method="run_child", tool_mode=True)]

    def __init__(self):
        self._token_usage = None
        self._accumulated_tool_token_usage = None
        self._current_output = ""
        self._event_manager = None

    def get_id(self):
        return "fake-component"

    def get_event_manager(self):
        return self._event_manager

    def set_event_manager(self, event_manager):
        self._event_manager = event_manager

    def set_current_output(self, output_name):
        self._current_output = output_name

    def set(self, **_kwargs):
        return None

    def get_accumulated_token_usage(self):
        return self._accumulated_tool_token_usage

    def run_child(self):
        self._token_usage = Usage(input_tokens=6, output_tokens=7, total_tokens=13)
        return "child output"


def test_structured_tool_path_accumulates_copy_usage_on_original_component():
    component = FakeStructuredToolComponent()
    tool = ComponentToolkit(component=component).get_tools()[0]

    assert tool.invoke({}) == "child output"
    collector = tool._token_usage_collector

    assert collector is component
    assert component.get_accumulated_token_usage() == Usage(input_tokens=6, output_tokens=7, total_tokens=13)


def test_agent_resets_tool_and_metadata_collectors_before_run():
    reset_calls = []
    collector = SimpleNamespace(
        reset_accumulated_token_usage=lambda: reset_calls.append("metadata"),
        get_accumulated_token_usage=lambda: Usage(input_tokens=1, output_tokens=1, total_tokens=2),
    )
    tool = SimpleNamespace(
        metadata={},
        reset_accumulated_token_usage=lambda: reset_calls.append("tool"),
    )
    object.__setattr__(tool, "_token_usage_collector", collector)
    duplicate_tool = SimpleNamespace(metadata={})
    object.__setattr__(duplicate_tool, "_token_usage_collector", collector)
    agent = LCAgentComponent.__new__(LCAgentComponent)
    agent.tools = [tool, duplicate_tool]

    LCAgentComponent._reset_tools_accumulated_token_usage(agent)

    assert reset_calls == ["tool", "metadata"]


class NormalStructuredToolComponent(Component):
    display_name = "Normal Tool"
    description = "normal structured tool"
    inputs = []
    outputs = [Output(name="normal_output", display_name="Normal Output", method="run_child", tool_mode=True)]

    def run_child(self):
        self._token_usage = Usage(input_tokens=4, output_tokens=6, total_tokens=10)
        return "normal child output"


def test_normal_component_subclass_initializes_base_state_and_toolkit():
    component = NormalStructuredToolComponent()

    assert component.get_id()
    assert "normal_output" in component.get_outputs_map()
    assert component.get_accumulated_token_usage() is None
    assert ComponentToolkit(component=component).get_tools()


def test_component_accumulate_tool_token_usage_preserves_total_only_usage():
    component = NormalStructuredToolComponent()

    component.accumulate_tool_token_usage(Usage(input_tokens=None, output_tokens=None, total_tokens=42))
    component.accumulate_tool_token_usage(Usage(input_tokens=3, output_tokens=4, total_tokens=None))

    assert component.get_accumulated_token_usage() == Usage(input_tokens=3, output_tokens=4, total_tokens=49)


def test_structured_tool_private_collector_is_attached():
    component = NormalStructuredToolComponent()
    tool = ComponentToolkit(component=component).get_tools()[0]

    assert tool._token_usage_collector is component


def test_agent_collects_structured_tool_usage_from_private_collector():
    component = NormalStructuredToolComponent()
    tool = ComponentToolkit(component=component).get_tools()[0]

    assert tool.invoke({}) == "normal child output"

    agent = LCAgentComponent.__new__(LCAgentComponent)
    agent.tools = [tool]
    assert LCAgentComponent._get_tools_accumulated_token_usage(agent) == Usage(
        input_tokens=4,
        output_tokens=6,
        total_tokens=10,
    )


def test_structured_tool_metadata_does_not_contain_token_usage_collector():
    component = NormalStructuredToolComponent()
    tool = ComponentToolkit(component=component).get_tools()[0]

    assert "token_usage_collector" not in (tool.metadata or {})
    json.dumps(tool.metadata or {})


def test_agent_resets_private_collector_before_run():
    component = NormalStructuredToolComponent()
    tool = ComponentToolkit(component=component).get_tools()[0]

    tool.invoke({})
    assert component.get_accumulated_token_usage() == Usage(input_tokens=4, output_tokens=6, total_tokens=10)

    agent = LCAgentComponent.__new__(LCAgentComponent)
    agent.tools = [tool]

    LCAgentComponent._reset_tools_accumulated_token_usage(agent)

    assert component.get_accumulated_token_usage() is None


def test_agent_reset_prevents_structured_tool_usage_from_previous_prompt_being_counted():
    component = NormalStructuredToolComponent()
    tool = ComponentToolkit(component=component).get_tools()[0]
    agent = LCAgentComponent.__new__(LCAgentComponent)
    agent.tools = [tool]

    tool.invoke({})
    first_usage = add_usage(
        Usage(input_tokens=1, output_tokens=1, total_tokens=2),
        LCAgentComponent._get_tools_accumulated_token_usage(agent),
    )
    assert first_usage == Usage(input_tokens=5, output_tokens=7, total_tokens=12)

    LCAgentComponent._reset_tools_accumulated_token_usage(agent)
    second_usage = add_usage(
        Usage(input_tokens=1, output_tokens=1, total_tokens=2),
        LCAgentComponent._get_tools_accumulated_token_usage(agent),
    )

    assert second_usage == Usage(input_tokens=1, output_tokens=1, total_tokens=2)


def test_agent_combines_llm_legacy_flow_tool_and_structured_tool_token_usage():
    component = LCAgentComponent.__new__(LCAgentComponent)
    structured_collector = SimpleNamespace(
        get_accumulated_token_usage=lambda: Usage(input_tokens=3, output_tokens=4, total_tokens=7)
    )
    legacy_tool = SimpleNamespace(
        get_accumulated_token_usage=lambda: Usage(input_tokens=2, output_tokens=5, total_tokens=7)
    )
    structured_tool = SimpleNamespace(metadata={})
    object.__setattr__(structured_tool, "_token_usage_collector", structured_collector)
    component.tools = [legacy_tool, structured_tool]

    usage_data = add_usage(
        Usage(input_tokens=10, output_tokens=5, total_tokens=15),
        LCAgentComponent._get_tools_accumulated_token_usage(component),
    )

    assert usage_data == Usage(input_tokens=15, output_tokens=14, total_tokens=29)


async def _empty_event_stream() -> AsyncIterator[dict]:
    if False:
        yield {}


@pytest.mark.asyncio
async def test_lc_agent_run_agent_marks_usage_when_tool_usage_is_merged(monkeypatch):
    result = Message(text="done")
    component = LCAgentComponent.__new__(LCAgentComponent)
    component.tools = [
        SimpleNamespace(get_accumulated_token_usage=lambda: Usage(input_tokens=3, output_tokens=4, total_tokens=7))
    ]
    component._event_manager = None
    component._session_id = "session-a"
    component.display_name = "Agent"
    component.log = []
    component.send_message = lambda *_args, **_kwargs: None

    monkeypatch.setattr(component, "_get_shared_callbacks", list)
    monkeypatch.setattr(
        "lfx.base.agents.agent.TokenUsageCallbackHandler",
        lambda: SimpleNamespace(get_usage=lambda: Usage(input_tokens=10, output_tokens=5, total_tokens=15)),
    )

    async def _process_agent_events(*_args, **_kwargs):
        return result

    monkeypatch.setattr("lfx.base.agents.agent.process_agent_events", _process_agent_events)
    runnable = SimpleNamespace(astream_events=lambda *_args, **_kwargs: _empty_event_stream())

    output = await LCAgentComponent.run_agent(component, runnable)

    assert output.properties.usage == Usage(input_tokens=13, output_tokens=9, total_tokens=22)
    assert output.properties.usage_includes_tool_usage is True


@pytest.mark.asyncio
async def test_lc_agent_run_agent_does_not_mark_llm_only_usage(monkeypatch):
    result = Message(text="done")
    component = LCAgentComponent.__new__(LCAgentComponent)
    component.tools = []
    component._event_manager = None
    component._session_id = "session-a"
    component.display_name = "Agent"
    component.log = []
    component.send_message = lambda *_args, **_kwargs: None

    monkeypatch.setattr(component, "_get_shared_callbacks", list)
    monkeypatch.setattr(
        "lfx.base.agents.agent.TokenUsageCallbackHandler",
        lambda: SimpleNamespace(get_usage=lambda: Usage(input_tokens=10, output_tokens=5, total_tokens=15)),
    )

    async def _process_agent_events(*_args, **_kwargs):
        return result

    monkeypatch.setattr("lfx.base.agents.agent.process_agent_events", _process_agent_events)
    runnable = SimpleNamespace(astream_events=lambda *_args, **_kwargs: _empty_event_stream())

    output = await LCAgentComponent.run_agent(component, runnable)

    assert output.properties.usage == Usage(input_tokens=10, output_tokens=5, total_tokens=15)
    assert not getattr(output.properties, "usage_includes_tool_usage", False)
