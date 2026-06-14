from __future__ import annotations

import json
from pathlib import Path

COMPONENT_INDEX_PATH = Path(__file__).parents[4] / "src" / "lfx" / "_assets" / "component_index.json"


def _load_component_index_entries() -> dict[str, dict[str, object]]:
    component_index = json.loads(COMPONENT_INDEX_PATH.read_text(encoding="utf-8"))

    # The built index stores entries as [category, components] pairs so JSON
    # preserves deterministic category ordering for production startup.
    return dict(component_index["entries"])


def test_component_index_contains_top_level_microsoft_bundle() -> None:
    entries = _load_component_index_entries()

    assert "microsoft" in entries


def test_component_index_microsoft_bundle_has_one_visible_graph_connection() -> None:
    entries = _load_component_index_entries()

    microsoft_components = entries["microsoft"]

    assert list(microsoft_components).count("MicrosoftGraphConnection") == 1


def test_component_index_microsoft_bundle_excludes_connector_service_info_from_sidebar() -> None:
    entries = _load_component_index_entries()

    microsoft_components = entries["microsoft"]

    assert list(microsoft_components).count("MicrosoftConnectorServiceInfo") == 0


def test_component_index_microsoft_bundle_includes_stage_4b_components() -> None:
    entries = _load_component_index_entries()
    microsoft_components = set(entries["microsoft"])

    assert {"MicrosoftExcel", "MicrosoftOneDrive", "MicrosoftPlanner", "MicrosoftToDo"} <= microsoft_components


def test_microsoft_bundle_includes_powerpoint_component_only_under_bundle() -> None:
    entries = _load_component_index_entries()
    microsoft_components = set(entries["microsoft"])

    assert "MicrosoftPowerPoint" in microsoft_components
    assert not any(component in {"PowerPoint", "Excel", "OneDrive", "SharePoint"} for component in microsoft_components)


def test_microsoft_app_components_remain_in_single_top_level_bundle() -> None:
    entries = _load_component_index_entries()
    microsoft_app_components = {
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

    owning_categories = {
        component: category
        for category, components in entries.items()
        for component in components
        if component in microsoft_app_components
    }

    assert owning_categories == dict.fromkeys(microsoft_app_components, "microsoft")


def test_microsoft_graph_connection_index_metadata_matches_source_contract() -> None:
    entries = _load_component_index_entries()
    microsoft_graph_connection = entries["microsoft"]["MicrosoftGraphConnection"]
    connection_slot = microsoft_graph_connection["template"]["connection_slot"]

    assert microsoft_graph_connection["metadata"]["module"].endswith(
        "graph_connection.connector_service_info.MicrosoftGraphConnection"
    )
    assert connection_slot["type"] == "connect"
    assert connection_slot["name"] == "connection_slot"
