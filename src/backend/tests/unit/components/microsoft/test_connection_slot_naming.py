"""A flow must be able to hold more than one Microsoft connection.

Entra issues an access token for a single resource, so Graph, Power BI and Dataverse
cannot share a connection -- each needs its own, and each lives in its own slot. The
components that *consume* a connection have always exposed a slot field. The node that
*creates* one did not: its slot came from a ConnectionInput pinned to "default" with a
single option, drawn by a custom widget with no editable field.

So every connection node in a flow bound to "default", each one silently replacing the
last, and a second Microsoft service could not be connected through the UI at all. It only
worked in testing because the slot had been written straight into the flow JSON.

`slot_name` is that missing field. It is also read by the connection widget, so the
authorize request targets the same slot the runtime will use -- the two disagreeing is
what produces a connection that reports success while holding the wrong scopes.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft.graph_connection.connector_service_info import MicrosoftGraphConnection


def build(connection_slot, slot_name):
    component = MicrosoftGraphConnection()
    component.connection_slot = connection_slot
    component.slot_name = slot_name
    return component.build_connection().data


def test_the_node_exposes_a_slot_field():
    assert "slot_name" in [input_.name for input_ in MicrosoftGraphConnection.inputs]


def test_a_named_slot_is_used():
    assert build("default", "crm")["connection_slot"] == "crm"


@pytest.mark.parametrize("slot", ["crm", "powerbi", "fabric", "sales_crm"])
def test_any_slot_name_is_honoured(slot):
    assert build("default", slot)["connection_slot"] == slot


@pytest.mark.parametrize("blank", ["", "   ", None])
def test_an_unset_name_keeps_the_previous_behaviour(blank):
    # Existing flows have no slot_name at all; they must keep working unchanged.
    assert build("default", blank)["connection_slot"] == "default"


def test_a_missing_field_entirely_is_safe():
    # A node saved before this field existed.
    component = MicrosoftGraphConnection()
    component.connection_slot = "default"

    assert component.build_connection().data["connection_slot"] == "default"


def test_the_name_wins_over_an_unconnected_widget_value():
    """The widget's value is "default" until a connection is actually made.

    That is the whole failure: a fresh node cannot express which slot it is for, so it
    authorizes "default" and replaces whatever was there.
    """
    assert build("default", "crm")["connection_slot"] == "crm"


def test_a_connected_node_keeps_its_resolved_connection():
    connected = {"connection_slot": "powerbi", "connection_id": "mconn_abc123"}

    result = build(connected, "powerbi")

    assert result["connection_id"] == "mconn_abc123"
    assert result["connection_slot"] == "powerbi"


def test_the_name_corrects_a_stale_widget_slot():
    # If the two disagree the explicit name is authoritative: it is what the user typed,
    # and what the consent inference reads from the components on that slot.
    connected = {"connection_slot": "default", "connection_id": "mconn_abc123"}

    result = build(connected, "crm")

    assert result["connection_slot"] == "crm"
    assert result["connection_id"] == "mconn_abc123"


def test_the_slot_field_is_advanced():
    # It is deployment shape, not something most flows touch -- one connection on the
    # default slot stays the common case.
    slot_input = next(i for i in MicrosoftGraphConnection.inputs if i.name == "slot_name")

    assert slot_input.advanced is True


def test_the_field_explains_what_to_put_in_it():
    slot_input = next(i for i in MicrosoftGraphConnection.inputs if i.name == "slot_name")

    assert "powerbi" in slot_input.info
    assert "crm" in slot_input.info
