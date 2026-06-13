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


def test_component_index_microsoft_bundle_includes_connector_service_info() -> None:
    entries = _load_component_index_entries()

    assert "MicrosoftConnectorServiceInfo" in entries["microsoft"]


def test_component_index_microsoft_bundle_includes_stage_4b_components() -> None:
    entries = _load_component_index_entries()
    microsoft_components = set(entries["microsoft"])

    assert {"MicrosoftExcel", "MicrosoftOneDrive", "MicrosoftPlanner", "MicrosoftToDo"} <= microsoft_components


def test_unimplemented_application_folders_are_not_user_facing_components() -> None:
    entries = _load_component_index_entries()
    microsoft_components = set(entries["microsoft"])

    assert not any(component.startswith("MicrosoftPowerPoint") for component in microsoft_components)
    assert not any(component in {"PowerPoint", "Excel", "OneDrive", "SharePoint"} for component in microsoft_components)
