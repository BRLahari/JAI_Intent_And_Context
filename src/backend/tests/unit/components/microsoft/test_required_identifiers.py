"""A missing identifier must be refused here, not turned into a "None" URL.

Every adapter builds paths by interpolating caller-supplied ids, and Python renders a
missing one as the literal string "None" -- ``/workspaces/None/items``, ``/reports/None``,
``/accounts(None)``. Microsoft answers those with a bare 400 or 404 naming nothing, so a
model that simply forgot an argument gets an error neither it nor the person reading the
transcript can act on. Sixteen operations across the three non-Graph adapters did this.

Found by driving Fabric live: ``fabric.list_items`` without a workspace id returned an
opaque 400, which is indistinguishable from a real Fabric rejection.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service.adapters.dataverse import _DATAVERSE_OPERATIONS
from lfx.components.microsoft.connector_service.adapters.fabric import _FABRIC_OPERATIONS
from lfx.components.microsoft.connector_service.adapters.powerbi import _POWERBI_OPERATIONS

ALL_OPERATIONS = {**_POWERBI_OPERATIONS, **_FABRIC_OPERATIONS, **_DATAVERSE_OPERATIONS}

# Operations whose path carries no caller-supplied identifier, so there is nothing to
# guard. Two kinds:
#   * the list entry points, which *produce* the identifiers everything else consumes;
#   * the Dynamics creates, which post to a fixed entity set (/leads, /incidents, /tasks).
#     Their required fields are body values, which Dataverse itself validates -- they
#     cannot produce a "None" URL.
NO_PATH_IDENTIFIER = {
    "powerbi.list_workspaces",
    "powerbi.list_reports",
    "powerbi.list_datasets",
    "fabric.list_workspaces",
    "dynamics.create_lead",
    "dynamics.create_case",
    "dynamics.add_activity",
}


@pytest.mark.parametrize("operation", sorted(ALL_OPERATIONS))
def test_no_operation_ever_builds_a_none_segment(operation):
    """Either the call is refused, or the path it builds is addressable."""
    try:
        path = ALL_OPERATIONS[operation].build_request({}).path
    except MicrosoftConnectorError:
        return  # refused, which is the point

    assert "None" not in path, f"{operation} built {path}"
    assert "//" not in path.replace("://", ""), f"{operation} built {path}"


@pytest.mark.parametrize("operation", sorted(set(ALL_OPERATIONS) - NO_PATH_IDENTIFIER))
def test_an_operation_needing_an_identifier_says_which_one(operation):
    with pytest.raises(MicrosoftConnectorError) as caught:
        ALL_OPERATIONS[operation].build_request({})

    error = caught.value
    assert error.code == MicrosoftErrorCode.INVALID_INPUT.value
    # The message must name the operation the caller actually asked for -- an earlier
    # version of this fix reported remove_record's failure as update_record's.
    assert operation in error.message, error.message
    assert error.details.get("missing_field"), error.details


@pytest.mark.parametrize("operation", sorted(NO_PATH_IDENTIFIER))
def test_an_operation_with_a_fixed_path_needs_nothing(operation):
    # The list entry points must stay callable with an empty body; requiring anything here
    # would make the identifiers every other operation depends on unreachable.
    assert ALL_OPERATIONS[operation].build_request({}).path


@pytest.mark.parametrize(
    ("operation", "hint"),
    [
        ("fabric.list_items", "fabric.list_workspaces"),
        ("fabric.get_item_definition", "fabric.list_workspaces"),
        ("fabric.run_pipeline", "fabric.list_workspaces"),
        ("fabric.get_operation_status", "fabric.run_pipeline"),
        ("powerbi.query_dataset", "powerbi.list_datasets"),
        ("powerbi.refresh_dataset", "powerbi.list_datasets"),
        ("powerbi.get_report_metadata", "powerbi.list_reports"),
        ("dynamics.get_account_summary", "dataverse.query_table"),
    ],
)
def test_the_error_names_the_call_that_produces_the_identifier(operation, hint):
    # Without this the model knows only that something is missing, not how to obtain it.
    with pytest.raises(MicrosoftConnectorError) as caught:
        ALL_OPERATIONS[operation].build_request({})

    assert hint in caught.value.message


def test_dataverse_explains_the_plural_entity_set_naming():
    # The single most likely mistake: sending "account" instead of "accounts".
    with pytest.raises(MicrosoftConnectorError) as caught:
        ALL_OPERATIONS["dataverse.query_table"].build_request({})

    assert "accounts" in caught.value.message


@pytest.mark.parametrize("blank", [None, ""])
def test_a_blank_identifier_is_treated_as_missing(blank):
    with pytest.raises(MicrosoftConnectorError):
        ALL_OPERATIONS["fabric.list_items"].build_request({"workspace_id": blank})


def test_a_supplied_identifier_builds_the_real_path():
    request = ALL_OPERATIONS["fabric.list_items"].build_request({"workspace_id": "d41d2645-4cd3-4120-b4a8"})

    assert request.path == "/workspaces/d41d2645-4cd3-4120-b4a8/items"
