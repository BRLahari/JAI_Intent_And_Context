"""A non-Graph consent has to learn its service from the flow.

The connect button sends only ``{flow_id, return_url}`` -- there is no field anywhere in
the UI for naming a service -- so ``requested_applications`` always arrives empty and every
consent was built for Microsoft Graph. Graph survives that because the tenant has already
admin-consented its permissions, but Power BI, Fabric and Dataverse cannot: their consent
must name their resource, and nothing was naming it. All 23 non-Graph operations were
therefore unreachable through the UI no matter how the token layer behaved.

The flow already knows. A slot exists to have components bound to it, so those components
are exactly the applications its connection needs to cover.

The inference is used *only* when it names no Graph application. That guard is what keeps
this from touching the working path -- a Graph consent succeeds today, and widening what it
asks for would change a flow that works for no benefit.
"""

from __future__ import annotations

import pytest
from langflow.api.v1.microsoft import _applications_wired_to_slot, _resolve_consent_applications

FLOW_ID = "e0c27537-988e-4b8f-9d4f-8f7e8b3d1a2c"


def node(operation: str, slot: str | None = None):
    template: dict = {"operation": {"value": operation}}
    if slot is not None:
        template["connection_slot"] = {"value": slot}
    return {"data": {"node": {"template": template}}}


class _Result:
    def __init__(self, value):
        self._value = value

    def first(self):
        return self._value


class _Session:
    """Minimal stand-in for the DbSession: the route only ever reads one Flow row."""

    def __init__(self, flow):
        self._flow = flow

    async def exec(self, _statement):
        return _Result(self._flow)


class _Flow:
    def __init__(self, nodes):
        self.data = {"nodes": nodes}


GRAPH_FLOW = [
    node("outlook.search_emails", "default"),
    node("calendar.list_events", "default"),
    node("teams.list_teams", "default"),
    node("excel.read_workbook", "default"),
]


async def test_a_power_bi_slot_names_power_bi():
    session = _Session(_Flow([*GRAPH_FLOW, node("powerbi.list_workspaces", "powerbi")]))

    assert await _applications_wired_to_slot(session, FLOW_ID, "powerbi") == ["powerbi"]


async def test_a_slot_only_sees_its_own_components():
    session = _Session(_Flow([*GRAPH_FLOW, node("powerbi.list_workspaces", "powerbi")]))

    assert "powerbi" not in await _applications_wired_to_slot(session, FLOW_ID, "default")


async def test_a_node_without_a_slot_field_counts_as_default():
    # Older nodes saved before the field was touched carry no connection_slot value.
    session = _Session(_Flow([node("calendar.list_events")]))

    assert await _applications_wired_to_slot(session, FLOW_ID, "default") == ["calendar"]


async def test_dataverse_and_dynamics_on_one_slot_are_both_named():
    session = _Session(_Flow([node("dataverse.query_table", "crm"), node("dynamics.get_account_summary", "crm")]))

    assert await _applications_wired_to_slot(session, FLOW_ID, "crm") == ["dataverse", "dynamics"]


async def test_duplicate_components_are_named_once():
    session = _Session(_Flow([node("powerbi.list_reports", "bi"), node("powerbi.query_dataset", "bi")]))

    assert await _applications_wired_to_slot(session, FLOW_ID, "bi") == ["powerbi"]


async def test_a_stale_operation_does_not_fail_the_whole_consent():
    # Failing here would cost the user every other component's scopes too.
    session = _Session(_Flow([node("powerbi.removed_long_ago", "bi"), node("powerbi.list_reports", "bi")]))

    assert await _applications_wired_to_slot(session, FLOW_ID, "bi") == ["powerbi"]


@pytest.mark.parametrize("flow", [None, _Flow(None), _Flow([])])
async def test_a_missing_or_empty_flow_infers_nothing(flow):
    assert await _applications_wired_to_slot(_Session(flow), FLOW_ID, "default") == []


# --- the guard that protects the working Graph path ---------------------------------------


async def test_a_graph_slot_is_left_exactly_as_it_was():
    # The nine working components all sit on `default`. Inferring for them would widen the
    # consent screen on a flow that already works.
    session = _Session(_Flow(GRAPH_FLOW))

    assert await _resolve_consent_applications(session, FLOW_ID, "default", []) == []


async def test_a_power_bi_slot_is_inferred():
    session = _Session(_Flow([node("powerbi.list_workspaces", "powerbi")]))

    assert await _resolve_consent_applications(session, FLOW_ID, "powerbi", []) == ["powerbi"]


async def test_a_slot_mixing_graph_and_power_bi_infers_nothing():
    # Ambiguous, and Entra could not grant it anyway -- leave it to the explicit path so
    # the caller gets the mixed-resource 400 rather than a silently narrowed consent.
    session = _Session(_Flow([node("calendar.list_events", "mixed"), node("powerbi.list_reports", "mixed")]))

    assert await _resolve_consent_applications(session, FLOW_ID, "mixed", []) == []


async def test_an_explicit_request_always_wins():
    session = _Session(_Flow([node("powerbi.list_workspaces", "powerbi")]))

    assert await _resolve_consent_applications(session, FLOW_ID, "powerbi", ["fabric"]) == ["fabric"]


async def test_an_explicit_request_wins_even_on_a_graph_slot():
    session = _Session(_Flow(GRAPH_FLOW))

    assert await _resolve_consent_applications(session, FLOW_ID, "default", ["calendar"]) == ["calendar"]


# --- defects found by adversarial review of this change ------------------------------------


@pytest.mark.parametrize("flow_id", ["not-a-uuid", "flow-123", "e0c27537", "  "])
async def test_a_non_uuid_flow_id_is_not_a_server_error(flow_id):
    """flow_id is an unconstrained string end-to-end, so parsing it must not raise.

    The inference introduced ``UUID(flow_id)`` with no guard, on the authorize path that
    all nine production Graph components use -- turning any non-UUID flow_id into a 500.
    The request model declares ``flow_id: str`` and the slot table stores it as one, so
    such requests are legitimate and simply have no flow to read.
    """
    assert await _applications_wired_to_slot(_Session(_Flow(GRAPH_FLOW)), flow_id, "default") == []


async def test_the_flow_read_is_scoped_to_its_owner():
    """Consent must never be shaped by a flow the caller does not own.

    Without the owner filter a user could pass someone else's flow_id and have that
    flow's nodes decide which applications -- and therefore which scopes -- are requested.
    """
    captured: dict = {}

    class _RecordingSession(_Session):
        async def exec(self, statement):
            captured["sql"] = str(statement)
            return await super().exec(statement)

    await _applications_wired_to_slot(_RecordingSession(_Flow(GRAPH_FLOW)), FLOW_ID, "default", "user-1")

    assert "user_id" in captured["sql"]


async def test_no_owner_still_reads_the_flow():
    # Internal callers that legitimately have no user context keep working.
    session = _Session(_Flow([node("powerbi.list_workspaces", "powerbi")]))

    assert await _applications_wired_to_slot(session, FLOW_ID, "powerbi") == ["powerbi"]


@pytest.mark.parametrize(
    "broken",
    [
        [None],
        ["not-a-node"],
        [{}],
        [{"data": None}],
        [{"data": {"node": None}}],
        [{"data": {"node": {"template": "not-a-dict"}}}],
        [{"data": {"node": {"template": {"operation": "not-a-dict"}}}}],
        [{"data": {"node": {"template": {"operation": {"value": 42}}}}}],
        [{"data": {"node": {"template": {"connection_slot": "bad", "operation": {"value": "calendar.list_events"}}}}}],
    ],
)
async def test_a_malformed_node_does_not_crash_the_consent(broken):
    # Hand-edited and partially-migrated flows contain nodes of every shape. One bad node
    # must not cost the user their entire consent request.
    assert isinstance(await _applications_wired_to_slot(_Session(_Flow(broken)), FLOW_ID, "default"), list)


async def test_a_good_node_survives_a_broken_neighbour():
    session = _Session(_Flow([None, {"data": {}}, node("powerbi.list_reports", "powerbi")]))

    assert await _applications_wired_to_slot(session, FLOW_ID, "powerbi") == ["powerbi"]


# --- tool-mode nodes carry no selected operation --------------------------------------------


def tool_mode_node(options: list[str], slot: str):
    """A node in tool mode: the agent picks the operation, so no value is stored."""
    return {
        "data": {
            "node": {
                "template": {
                    "connection_slot": {"value": slot},
                    "operation": {"value": "", "options": options},
                }
            }
        }
    }


DATAVERSE_OPTIONS = [
    "dataverse.query_table",
    "dataverse.get_record",
    "dataverse.create_record",
]
DYNAMICS_OPTIONS = ["dynamics.get_account_summary", "dynamics.create_lead"]


async def test_a_tool_mode_node_is_still_recognised():
    """Tool mode hides the operation field, so the selected value may be empty.

    Reading only that value made the slot look empty, so its consent silently fell back to
    Microsoft Graph -- the connection came back holding Graph scopes and every Dataverse
    call then failed. Observed on a real deployment; it passed in testing only because
    those nodes had been scripted in with an explicit operation.

    The options list is part of the component's declaration and is always present.
    """
    session = _Session(_Flow([tool_mode_node(DATAVERSE_OPTIONS, "crm")]))

    assert await _applications_wired_to_slot(session, FLOW_ID, "crm") == ["dataverse"]


async def test_a_tool_mode_slot_resolves_both_components():
    session = _Session(_Flow([tool_mode_node(DATAVERSE_OPTIONS, "crm"), tool_mode_node(DYNAMICS_OPTIONS, "crm")]))

    assert await _resolve_consent_applications(session, FLOW_ID, "crm", []) == ["dataverse", "dynamics"]


@pytest.mark.parametrize("missing", ["", None])
async def test_an_absent_operation_value_falls_back_to_the_options(missing):
    node_body = {
        "data": {
            "node": {
                "template": {
                    "connection_slot": {"value": "bi"},
                    "operation": {"value": missing, "options": ["powerbi.list_workspaces"]},
                }
            }
        }
    }

    assert await _applications_wired_to_slot(_Session(_Flow([node_body])), FLOW_ID, "bi") == ["powerbi"]


async def test_a_selected_operation_still_wins_over_the_options():
    # A node whose options have drifted is better described by what it is set to.
    node_body = {
        "data": {
            "node": {
                "template": {
                    "connection_slot": {"value": "bi"},
                    "operation": {"value": "fabric.list_workspaces", "options": ["powerbi.list_workspaces"]},
                }
            }
        }
    }

    assert await _applications_wired_to_slot(_Session(_Flow([node_body])), FLOW_ID, "bi") == ["fabric"]


async def test_a_node_with_neither_a_value_nor_options_is_skipped():
    node_body = {"data": {"node": {"template": {"connection_slot": {"value": "crm"}}}}}

    assert await _applications_wired_to_slot(_Session(_Flow([node_body])), FLOW_ID, "crm") == []


async def test_unknown_options_do_not_name_an_application():
    node_body = {
        "data": {
            "node": {
                "template": {
                    "connection_slot": {"value": "crm"},
                    "operation": {"value": "", "options": ["removed.operation", "also.gone"]},
                }
            }
        }
    }

    assert await _applications_wired_to_slot(_Session(_Flow([node_body])), FLOW_ID, "crm") == []


async def test_the_connection_node_itself_is_not_an_application():
    # The Graph Connection node has a slot but no operation field at all.
    connection_node = {"data": {"node": {"template": {"connection_slot": {"value": "crm"}}}}}
    session = _Session(_Flow([connection_node, tool_mode_node(DATAVERSE_OPTIONS, "crm")]))

    assert await _applications_wired_to_slot(session, FLOW_ID, "crm") == ["dataverse"]
