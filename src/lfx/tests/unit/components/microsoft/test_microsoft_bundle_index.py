from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from lfx.components.microsoft.bookings import MicrosoftBookingsOperation
from lfx.components.microsoft.calendar.calendar import MicrosoftOutlookCalendar
from lfx.components.microsoft.dataverse import DataverseOperation
from lfx.components.microsoft.dynamics import Dynamics365Operation
from lfx.components.microsoft.excel.excel import MicrosoftExcel
from lfx.components.microsoft.fabric import MicrosoftFabricOperation
from lfx.components.microsoft.graph_connection.connector_service_info import MicrosoftConnectorServiceInfo
from lfx.components.microsoft.onedrive.onedrive import MicrosoftOneDrive
from lfx.components.microsoft.outlook_mail.outlook_mail import MicrosoftOutlookMail
from lfx.components.microsoft.planner.planner import MicrosoftPlanner
from lfx.components.microsoft.powerbi import MicrosoftPowerBIOperation
from lfx.components.microsoft.powerpoint.powerpoint import MicrosoftPowerPoint
from lfx.components.microsoft.sharepoint.sharepoint import MicrosoftSharePoint
from lfx.components.microsoft.teams.teams import MicrosoftTeams
from lfx.components.microsoft.todo.todo import MicrosoftToDo

COMPONENT_INDEX_PATH = Path(__file__).parents[4] / "src" / "lfx" / "_assets" / "component_index.json"

MICROSOFT_APP_COMPONENTS = {
    "MicrosoftOutlookMail",
    "MicrosoftOutlookCalendar",
    "MicrosoftSharePoint",
    "MicrosoftTeams",
    "MicrosoftExcel",
    "MicrosoftToDo",
    "MicrosoftOneDrive",
    "MicrosoftPlanner",
    "MicrosoftBookingsOperation",
    "MicrosoftPowerBIOperation",
    "MicrosoftFabricOperation",
    "MicrosoftDataverseOperation",
    "MicrosoftDynamics365Operation",
    "MicrosoftPowerPoint",
}

MICROSOFT_APP_COMPONENT_CLASSES = (
    MicrosoftOutlookMail,
    MicrosoftOutlookCalendar,
    MicrosoftSharePoint,
    MicrosoftTeams,
    MicrosoftExcel,
    MicrosoftToDo,
    MicrosoftOneDrive,
    MicrosoftPlanner,
    MicrosoftPowerPoint,
    MicrosoftBookingsOperation,
    MicrosoftPowerBIOperation,
    MicrosoftFabricOperation,
    DataverseOperation,
    Dynamics365Operation,
)

CONNECTOR_SERVICE_COMPONENT = "MicrosoftConnectorServiceInfo"
GRAPH_CONNECTION_COMPONENT = "MicrosoftGraphConnection"
COMPONENTS_WITH_DICT_INPUT_REGRESSION_COVERAGE = {
    "MicrosoftBookingsOperation",
    "MicrosoftDataverseOperation",
    "MicrosoftDynamics365Operation",
    "MicrosoftFabricOperation",
}


def _load_component_index_entries() -> dict[str, dict[str, dict[str, Any]]]:
    component_index = json.loads(COMPONENT_INDEX_PATH.read_text(encoding="utf-8"))

    # The built index stores entries as [category, components] pairs so JSON
    # preserves deterministic category ordering for production startup.
    return dict(component_index["entries"])


def _microsoft_components() -> dict[str, dict[str, Any]]:
    return _load_component_index_entries()["microsoft"]


def _embedded_code(component: dict[str, Any]) -> str:
    code = component["template"]["code"]["value"]
    assert isinstance(code, str)
    return code


def test_component_index_contains_top_level_microsoft_bundle() -> None:
    entries = _load_component_index_entries()

    assert "microsoft" in entries


def test_component_index_microsoft_bundle_has_one_visible_graph_connection() -> None:
    microsoft_components = _microsoft_components()
    visible_graph_connections = [
        component_name
        for component_name, component in microsoft_components.items()
        if component_name == GRAPH_CONNECTION_COMPONENT
        and not component.get("hidden", False)
        and not component.get("internal", False)
        and not component.get("legacy", False)
    ]

    assert visible_graph_connections == [GRAPH_CONNECTION_COMPONENT]


def test_component_index_microsoft_bundle_excludes_connector_service_info_from_sidebar() -> None:
    microsoft_components = _microsoft_components()

    assert CONNECTOR_SERVICE_COMPONENT not in microsoft_components


def test_microsoft_connector_service_info_source_remains_hidden_internal() -> None:
    assert MicrosoftConnectorServiceInfo.hidden is True
    assert MicrosoftConnectorServiceInfo.internal is True
    assert MicrosoftConnectorServiceInfo.legacy is True
    assert MicrosoftConnectorServiceInfo.replacement == [GRAPH_CONNECTION_COMPONENT]


def test_component_index_microsoft_bundle_includes_stage_4b_components() -> None:
    microsoft_components = set(_microsoft_components())

    assert {"MicrosoftExcel", "MicrosoftOneDrive", "MicrosoftPlanner", "MicrosoftToDo"} <= microsoft_components


def test_microsoft_bundle_includes_powerpoint_component_only_under_bundle() -> None:
    microsoft_components = set(_microsoft_components())

    assert "MicrosoftPowerPoint" in microsoft_components
    assert not any(component in {"PowerPoint", "Excel", "OneDrive", "SharePoint"} for component in microsoft_components)


def test_microsoft_app_components_remain_in_single_top_level_bundle() -> None:
    entries = _load_component_index_entries()

    owning_categories = {
        component: category
        for category, components in entries.items()
        for component in components
        if component in MICROSOFT_APP_COMPONENTS
    }

    assert owning_categories == dict.fromkeys(MICROSOFT_APP_COMPONENTS, "microsoft")


def test_microsoft_app_outputs_use_json_display_name() -> None:
    microsoft_components = _microsoft_components()

    for component_name in MICROSOFT_APP_COMPONENTS | {GRAPH_CONNECTION_COMPONENT}:
        outputs = microsoft_components[component_name]["outputs"]
        assert outputs, component_name
        assert {output["display_name"] for output in outputs} == {"JSON"}, component_name


def test_microsoft_app_connection_fields_match_sidebar_contract() -> None:
    microsoft_components = _microsoft_components()

    for component_name in MICROSOFT_APP_COMPONENTS:
        template = microsoft_components[component_name]["template"]
        assert "microsoft_connection" in template, component_name
        assert "connection_slot" in template, component_name

        microsoft_connection = template["microsoft_connection"]
        connection_slot = template["connection_slot"]

        assert microsoft_connection["display_name"] == "Microsoft Connection", component_name
        assert microsoft_connection["advanced"] is False, component_name
        assert microsoft_connection["show"] is True, component_name
        assert {"Data", "JSON"} & set(microsoft_connection["input_types"]), component_name
        assert connection_slot["advanced"] is True, component_name
        assert connection_slot["value"] == "default", component_name


def _input_by_name(component_class: type[Any]) -> dict[str, Any]:
    return {input_field.name: input_field for input_field in component_class.inputs}


def test_microsoft_app_connection_advanced_flags_match_source_inputs() -> None:
    microsoft_components = _microsoft_components()

    for component_class in MICROSOFT_APP_COMPONENT_CLASSES:
        component_name = component_class.name
        source_inputs = _input_by_name(component_class)
        template = microsoft_components[component_name]["template"]

        for field_name in ("microsoft_connection", "connection_slot"):
            source_advanced = source_inputs[field_name].advanced
            index_advanced = template[field_name]["advanced"]
            assert source_advanced == index_advanced, (component_name, field_name)


def test_microsoft_embedded_code_no_longer_uses_response_output_display_name() -> None:
    microsoft_components = _microsoft_components()

    for component_name in MICROSOFT_APP_COMPONENTS:
        code = _embedded_code(microsoft_components[component_name])
        assert 'Output(display_name="Response")' not in code, component_name


def test_microsoft_embedded_code_preserves_dict_input_default_values() -> None:
    microsoft_components = _microsoft_components()

    for component_name in COMPONENTS_WITH_DICT_INPUT_REGRESSION_COVERAGE:
        code = _embedded_code(microsoft_components[component_name])
        assert "DictInput(" in code, component_name
        assert "value={}" in code, component_name


def test_microsoft_stage_4b_components_render_from_sidebar_metadata_without_undefined_dict_values() -> None:
    microsoft_components = _microsoft_components()

    for component_name in COMPONENTS_WITH_DICT_INPUT_REGRESSION_COVERAGE:
        component = microsoft_components[component_name]
        template = component["template"]
        assert {output["display_name"] for output in component["outputs"]} == {"JSON"}, component_name
        assert template["microsoft_connection"]["advanced"] is False, component_name
        assert template["connection_slot"]["value"] == "default", component_name
        assert template["connection_slot"]["advanced"] is True, component_name
        assert template["params"]["value"] == {}, component_name
        assert template["body"]["value"] == {}, component_name
        assert template["confirmation"]["value"] == {}, component_name
        for field_name, field_template in template.items():
            if field_template.get("type") == "dict":
                assert field_template.get("value") == {}, (component_name, field_name)


def test_microsoft_stage_4b_legacy_connector_fields_are_not_visible() -> None:
    microsoft_components = _microsoft_components()

    for component_name in COMPONENTS_WITH_DICT_INPUT_REGRESSION_COVERAGE:
        template = microsoft_components[component_name]["template"]
        for field_name in ("connection_id", "internal_user_id", "connector_base_url", "use_mock_connector"):
            assert field_name not in template, (component_name, field_name)


def test_microsoft_graph_connection_index_metadata_matches_source_contract() -> None:
    microsoft_graph_connection = _microsoft_components()[GRAPH_CONNECTION_COMPONENT]
    template = microsoft_graph_connection["template"]
    connection_slot = template["connection_slot"]
    outputs = microsoft_graph_connection["outputs"]

    metadata = microsoft_graph_connection["metadata"]

    assert "microsoft_connection" not in template
    assert outputs
    assert {output["display_name"] for output in outputs} == {"JSON"}
    assert metadata["module"].endswith("graph_connection.connector_service_info.MicrosoftGraphConnection")
    assert metadata["frontend_renderer"] == "microsoft_graph_connection"
    assert metadata["connection_kind"] == "microsoft_graph"
    assert connection_slot["type"] == "connect"
    assert connection_slot["name"] == "connection_slot"
    assert connection_slot["advanced"] is False


def test_microsoft_embedded_app_code_uses_component_connector_helper() -> None:
    microsoft_components = _microsoft_components()

    for component_name in MICROSOFT_APP_COMPONENTS:
        code = _embedded_code(microsoft_components[component_name])
        assert "return build_connector_client(connection=connection, connection_slot=slot)" not in code, component_name
        assert "build_connector_client(" not in code, component_name
        assert "build_component_connector_client(" in code, component_name
