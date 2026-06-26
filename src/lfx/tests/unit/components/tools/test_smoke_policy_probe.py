from __future__ import annotations

import json
from pathlib import Path

import pytest
from lfx.components.tools.smoke_policy_probe import SmokePolicyProbe
from lfx.extension.migration.rewrite import migrate_flow_payload

COMPONENT_INDEX_PATH = Path(__file__).parents[4] / "src" / "lfx" / "_assets" / "component_index.json"


def _payload(type_value: str) -> dict:
    return {
        "data": {
            "nodes": [
                {
                    "id": f"{type_value}-1",
                    "type": "genericNode",
                    "data": {"id": f"{type_value}-1", "type": type_value, "node": {"template": {}}},
                }
            ],
            "edges": [],
        }
    }


@pytest.mark.unit
def test_smoke_policy_probe_returns_deterministic_visible_result() -> None:
    component = SmokePolicyProbe()
    component.probe_input = "workspace-runtime"

    [result] = component.run_model()

    assert result.text == "Smoke Policy Probe OK: workspace-runtime"
    assert result.data == {
        "ok": True,
        "component": "smoke_policy_probe",
        "probe_input": "workspace-runtime",
        "result": "Smoke Policy Probe OK: workspace-runtime",
        "text": "Smoke Policy Probe OK: workspace-runtime",
    }
    assert component.status == "Smoke Policy Probe OK: workspace-runtime"


@pytest.mark.unit
def test_smoke_policy_probe_builds_deterministic_tool() -> None:
    tool = SmokePolicyProbe().build_tool()

    assert tool.name == "smoke_policy_probe"
    assert tool.invoke({"probe_input": "tool-runtime"}) == "Smoke Policy Probe OK: tool-runtime"


@pytest.mark.unit
def test_component_index_discovers_smoke_policy_probe() -> None:
    entries = dict(json.loads(COMPONENT_INDEX_PATH.read_text(encoding="utf-8"))["entries"])

    component = entries["tools"]["smoke_policy_probe"]

    assert component["display_name"] == "Smoke Policy Probe"
    assert component["metadata"]["module"] == "lfx.components.tools.smoke_policy_probe.SmokePolicyProbe"
    assert [output["selected"] for output in component["outputs"]] == ["JSON", "Tool"]


@pytest.mark.unit
@pytest.mark.parametrize("type_value", ["SmokePolicyProbe", "Smoke Policy Probe", "smoke_policy_probe"])
def test_smoke_policy_probe_flow_import_aliases_are_current_components(type_value: str) -> None:
    payload = _payload(type_value)

    report = migrate_flow_payload(payload)

    assert report.errors == []
    assert report.rewritten_count == 0
    assert report.records[0].outcome == "known_current_component"
    assert payload["data"]["nodes"][0]["data"]["type"] == type_value
