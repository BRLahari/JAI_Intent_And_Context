"""Contract tests for exposing Microsoft application components as agent tools.

These pin three properties that are easy to break silently:

1. The component actually produces a ``Tool``-typed output. Without a ``tool_mode``
   input there is no tool handle at all, so the component cannot be attached to an
   agent -- and nothing else in the suite would notice.
2. The generated argument schema contains only the operation and its arguments.
   This is the security-relevant one: the toolkit falls back to *every* input when a
   component declares no ``tool_mode`` inputs, which would hand the model the
   connection, the slot alias identifying whose mailbox it is, and the confirmation
   challenge for protected operations.
3. Tool names are unique. Every component's tool output resolves to the same method
   name by default, so several Microsoft components on one agent would present
   several identically named tools.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.tool_metadata import microsoft_tool_description, microsoft_tool_name
from lfx.components.microsoft.calendar.calendar import _CALENDAR_OPERATIONS, OutlookCalendarComponent
from lfx.components.microsoft.dataverse.dataverse import _DATAVERSE_OPERATIONS, DataverseOperation
from lfx.components.microsoft.dynamics.dynamics import _DYNAMICS_OPERATIONS, Dynamics365Operation
from lfx.components.microsoft.excel.excel import _OPERATIONS as EXCEL_OPERATIONS
from lfx.components.microsoft.excel.excel import ExcelComponent
from lfx.components.microsoft.fabric.fabric import _FABRIC_OPERATIONS, MicrosoftFabricOperation
from lfx.components.microsoft.onedrive.onedrive import _OPERATIONS as ONEDRIVE_OPERATIONS
from lfx.components.microsoft.onedrive.onedrive import OneDriveComponent
from lfx.components.microsoft.outlook_mail.outlook_mail import _OUTLOOK_OPERATIONS, OutlookMailComponent
from lfx.components.microsoft.planner.planner import _OPERATIONS as PLANNER_OPERATIONS
from lfx.components.microsoft.planner.planner import PlannerComponent
from lfx.components.microsoft.powerbi.powerbi import _POWERBI_OPERATIONS, MicrosoftPowerBIOperation
from lfx.components.microsoft.powerpoint.powerpoint import _OPERATIONS as POWERPOINT_OPERATIONS
from lfx.components.microsoft.powerpoint.powerpoint import PowerPointComponent
from lfx.components.microsoft.sharepoint.sharepoint import _OPERATIONS as SHAREPOINT_OPERATIONS
from lfx.components.microsoft.sharepoint.sharepoint import SharePointComponent
from lfx.components.microsoft.teams.teams import _OPERATIONS as TEAMS_OPERATIONS
from lfx.components.microsoft.teams.teams import MicrosoftTeamsComponent
from lfx.components.microsoft.todo.todo import _OPERATIONS as TODO_OPERATIONS
from lfx.components.microsoft.todo.todo import ToDoComponent

# The inputs an agent is allowed to fill. Anything else reaching the model's schema is a
# defect, so this is an exact set rather than a subset check.
EXPECTED_TOOL_ARGS = {"operation", "params", "body"}

# Inputs that must never become model-writable: the connection carries the resolved
# connection id, the slot decides whose account is acted on, and the confirmation is the
# approval token for protected operations.
FORBIDDEN_TOOL_ARGS = ("microsoft_connection", "connection_slot", "confirmation")

TOOL_COMPONENTS = [
    (OutlookMailComponent, "outlook_mail", _OUTLOOK_OPERATIONS),
    (OneDriveComponent, "onedrive", ONEDRIVE_OPERATIONS),
    (SharePointComponent, "sharepoint", SHAREPOINT_OPERATIONS),
    (PowerPointComponent, "powerpoint", POWERPOINT_OPERATIONS),
    (OutlookCalendarComponent, "calendar", _CALENDAR_OPERATIONS),
    (ExcelComponent, "excel", EXCEL_OPERATIONS),
    (PlannerComponent, "planner", PLANNER_OPERATIONS),
    (MicrosoftTeamsComponent, "teams", TEAMS_OPERATIONS),
    (ToDoComponent, "todo", TODO_OPERATIONS),
    # The four non-Graph applications. Power BI declared no tool_mode input at all, so it
    # had no tool handle; the other three tool_mode'd their per-field inputs but not
    # `operation`, which both widened the schema past this contract and left the model
    # unable to pick an operation.
    (MicrosoftPowerBIOperation, "powerbi", _POWERBI_OPERATIONS),
    (MicrosoftFabricOperation, "fabric", _FABRIC_OPERATIONS),
    (DataverseOperation, "dataverse", _DATAVERSE_OPERATIONS),
    (Dynamics365Operation, "dynamics", _DYNAMICS_OPERATIONS),
]
TOOL_COMPONENT_PARAMS = [pytest.param(*case, id=case[1]) for case in TOOL_COMPONENTS]


async def _build_tools(component_class):
    component = component_class()
    # _handle_tool_mode runs during the build, not construction, so a plain instance has
    # no tool output yet. Calling it directly is what the graph does before collecting outputs.
    component._handle_tool_mode()
    return component, await component.to_toolkit()


@pytest.mark.parametrize(("component_class", "expected_name", "operations"), TOOL_COMPONENT_PARAMS)
async def test_component_exposes_single_named_tool(component_class, expected_name, operations):
    component, tools = await _build_tools(component_class)

    assert "component_as_tool" in component._outputs_map
    assert component._outputs_map["component_as_tool"].types == ["Tool"]
    assert len(tools) == 1
    assert tools[0].name == expected_name
    assert operations  # guards against an empty constant silently passing the checks below


@pytest.mark.parametrize(("component_class", "expected_name", "_operations"), TOOL_COMPONENT_PARAMS)
async def test_tool_schema_exposes_only_operation_arguments(component_class, expected_name, _operations):
    _component, tools = await _build_tools(component_class)
    properties = tools[0].args_schema.model_json_schema()["properties"]

    assert set(properties) == EXPECTED_TOOL_ARGS
    for forbidden in FORBIDDEN_TOOL_ARGS:
        assert forbidden not in properties, f"{expected_name} exposes {forbidden} to the model"


@pytest.mark.parametrize(("component_class", "_expected_name", "operations"), TOOL_COMPONENT_PARAMS)
async def test_operation_argument_is_constrained_to_registered_operations(component_class, _expected_name, operations):
    _component, tools = await _build_tools(component_class)
    schema = tools[0].args_schema.model_json_schema()
    operation_schema = schema["properties"]["operation"]

    enum = operation_schema.get("enum")
    if enum is None:
        # Pydantic may express a Literal via a referenced enum definition instead of inline.
        definitions = schema.get("$defs", {})
        enum = next((d["enum"] for d in definitions.values() if "enum" in d), None)

    assert enum is not None, "operation must be constrained, not a free-form string"
    assert set(enum) == set(operations)


@pytest.mark.parametrize(("component_class", "expected_name", "operations"), TOOL_COMPONENT_PARAMS)
async def test_tool_description_documents_every_operation(component_class, expected_name, operations):
    _component, tools = await _build_tools(component_class)
    description = tools[0].description

    for operation in operations:
        assert operation in description, f"{operation} missing from the {expected_name} tool description"


async def test_tool_names_are_unique_across_components():
    names = []
    for component_class, _expected_name, _operations in TOOL_COMPONENTS:
        _component, tools = await _build_tools(component_class)
        names.append(tools[0].name)

    assert len(set(names)) == len(names), f"agent tool names collide: {names}"


def test_tool_name_is_normalised():
    assert microsoft_tool_name(" Outlook_Mail ") == "outlook_mail"
    assert microsoft_tool_name("share-point.files") == "share_point_files"


def test_description_lists_request_fields_and_flags_approval():
    description = microsoft_tool_description(["outlook.search_emails", "outlook.delete_email"])

    # Field names matter more than prose: they are what the model must put in `body`.
    assert "query, folder_id, top, select" in description
    assert "[needs approval]" in description
    assert "outlook.search_emails" in description


def test_description_skips_unknown_operations_without_failing():
    # A component naming an operation the registry does not know must not take down the
    # tool for every operation that *is* registered.
    description = microsoft_tool_description(["outlook.search_emails", "outlook.not_a_real_operation"])

    assert "outlook.search_emails" in description
    assert "not_a_real_operation" not in description


def test_description_is_empty_when_no_operations_resolve():
    assert microsoft_tool_description([]) == ""
    assert microsoft_tool_description(["totally.unknown"]) == ""
