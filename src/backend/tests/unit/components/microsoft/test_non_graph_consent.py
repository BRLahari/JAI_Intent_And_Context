"""Consent for a non-Graph resource has to be requestable.

The scope catalog listed ``Workspace.Read.All``, ``Fabric.Read.All`` and
``user_impersonation`` in one flat tuple beside ``Mail.Read``, as though all four were
Microsoft Graph permissions. Three things were wrong with that, each of which alone makes
consent fail:

* A bare permission name is resolved against Graph. Power BI's and Dataverse's are not
  Graph permissions, so Entra rejects the request.
* ``Fabric.Read.All`` is not a permission Fabric publishes at all. Every Fabric operation
  asked for one that cannot be granted.
* A single authorization cannot span resources, so a request covering Outlook *and* Power
  BI fails at the login page with an invalid-scope error naming nothing useful.

A bare name is also not unique -- Power BI and Fabric both publish ``Workspace.Read.All``
-- so the granted-scope check has to compare resource-qualified forms, while still
accepting the short form Entra sometimes echoes back.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.api_family import ApiFamily
from lfx.components.microsoft._shared.permissions import scope_satisfies, validate_required_scopes
from lfx.components.microsoft._shared.resources import FABRIC_RESOURCE, POWERBI_RESOURCE
from lfx.components.microsoft._shared.scopes import (
    APPROVED_MICROSOFT_SCOPE_SET,
    FABRIC_SCOPES,
    GRAPH_SCOPES,
    OIDC_SCOPES,
    resource_qualified_scope,
    unqualified_scope,
)
from lfx.components.microsoft.connector_service.registry import get_operation_spec

ENVIRONMENT = "https://contoso.crm.dynamics.com"


# --- qualification ------------------------------------------------------------------------


def test_a_power_bi_scope_carries_its_resource():
    assert (
        resource_qualified_scope(ApiFamily.POWERBI_REST, "Workspace.Read.All")
        == f"{POWERBI_RESOURCE}/Workspace.Read.All"
    )


def test_a_fabric_scope_carries_its_resource():
    assert resource_qualified_scope(ApiFamily.FABRIC_REST, "Item.Read.All") == f"{FABRIC_RESOURCE}/Item.Read.All"


def test_two_resources_publishing_the_same_name_stay_distinct():
    # This is the reason qualification is not cosmetic.
    assert resource_qualified_scope(ApiFamily.POWERBI_REST, "Workspace.Read.All") != resource_qualified_scope(
        ApiFamily.FABRIC_REST, "Workspace.Read.All"
    )


def test_a_dataverse_scope_is_scoped_to_the_environment():
    assert (
        resource_qualified_scope(ApiFamily.DATAVERSE_WEB_API, "user_impersonation", environment_url=ENVIRONMENT)
        == f"{ENVIRONMENT}/user_impersonation"
    )


def test_graph_scopes_are_left_exactly_as_they_are():
    # Qualifying these would change consent requests that work today.
    assert resource_qualified_scope(ApiFamily.MICROSOFT_GRAPH, "Mail.Read") == "Mail.Read"


@pytest.mark.parametrize("family", list(ApiFamily))
@pytest.mark.parametrize("base", ["offline_access", "openid", "profile", "email"])
def test_the_oidc_scopes_are_never_prefixed(family, base):
    # Owned by no API. Entra allows these alongside one resource's permissions, and
    # prefixing one invalidates the whole request.
    assert resource_qualified_scope(family, base, environment_url=ENVIRONMENT) == base


@pytest.mark.parametrize(
    "family",
    [ApiFamily.POWERBI_REST, ApiFamily.FABRIC_REST, ApiFamily.DATAVERSE_WEB_API],
)
def test_user_read_is_not_treated_as_an_oidc_scope(family):
    # This test previously asserted the opposite, which pinned a blocker: User.Read is a
    # Microsoft Graph permission, so passing it through unprefixed put a bare Graph scope
    # into a Power BI consent. Entra rejects a request spanning two resources outright
    # (AADSTS28000), so it defeated the whole point of qualifying scopes at all.
    assert "User.Read" not in OIDC_SCOPES
    assert resource_qualified_scope(family, "User.Read", environment_url=ENVIRONMENT) != "User.Read"


def test_user_read_is_still_a_graph_scope():
    assert resource_qualified_scope(ApiFamily.MICROSOFT_GRAPH, "User.Read") == "User.Read"
    assert "User.Read" in GRAPH_SCOPES


def test_dataverse_qualification_without_an_environment_is_refused():
    with pytest.raises(ValueError, match="environment URL"):
        resource_qualified_scope(ApiFamily.DATAVERSE_WEB_API, "user_impersonation")


# --- the invented Fabric permission --------------------------------------------------------


def test_fabric_no_longer_asks_for_a_permission_that_does_not_exist():
    assert "Fabric.Read.All" not in FABRIC_SCOPES
    assert "Fabric.ReadWrite.All" not in FABRIC_SCOPES
    assert "Fabric.Read.All" not in APPROVED_MICROSOFT_SCOPE_SET


@pytest.mark.parametrize(
    "operation",
    [
        "fabric.list_workspaces",
        "fabric.list_items",
        "fabric.get_item_definition",
        "fabric.run_pipeline",
        "fabric.get_operation_status",
        "fabric.query_warehouse",
    ],
)
def test_every_fabric_operation_requires_a_permission_fabric_publishes(operation):
    required = get_operation_spec(operation).required_scopes

    assert required
    assert set(required) <= set(FABRIC_SCOPES), operation


def test_running_a_pipeline_needs_execute_rather_than_read():
    assert get_operation_spec("fabric.run_pipeline").required_scopes == ("Item.Execute.All",)


# --- matching a stored grant ----------------------------------------------------------------


def test_a_qualified_grant_satisfies_a_bare_requirement():
    # Entra echoes non-Graph scopes back qualified in some responses. Without this a
    # correctly consented connection reports MISSING_PERMISSION for what it holds.
    assert scope_satisfies(f"{POWERBI_RESOURCE}/Workspace.Read.All", "Workspace.Read.All")


def test_a_bare_grant_still_satisfies_a_bare_requirement():
    assert scope_satisfies("Workspace.Read.All", "Workspace.Read.All")


def test_read_write_still_implies_read():
    assert scope_satisfies("Item.ReadWrite.All", "Item.Read.All")
    assert scope_satisfies("Workspace.ReadWrite.All", "Workspace.Read.All")


def test_read_does_not_imply_write():
    assert not scope_satisfies("Item.Read.All", "Item.ReadWrite.All")


def test_read_write_does_not_imply_execute():
    # Fabric lists Item.Execute.All as a sibling of Item.ReadWrite.All, not something it
    # subsumes. Claiming the implication let fabric.run_pipeline past the local preflight
    # on a connection without Execute -- and since that operation is WRITE_HIGH, the flow
    # consumed the user's one-shot confirmation token before Fabric refused the call.
    assert not scope_satisfies("Item.ReadWrite.All", "Item.Execute.All")


def test_running_a_pipeline_without_execute_is_refused_locally():
    from lfx.components.microsoft._shared.errors import MicrosoftConnectorError

    granted = [f"{FABRIC_RESOURCE}/Item.ReadWrite.All", f"{FABRIC_RESOURCE}/Workspace.Read.All"]

    with pytest.raises(MicrosoftConnectorError):
        validate_required_scopes(get_operation_spec("fabric.run_pipeline").required_scopes, granted)


def test_execute_alone_satisfies_running_a_pipeline():
    validate_required_scopes(
        get_operation_spec("fabric.run_pipeline").required_scopes,
        [f"{FABRIC_RESOURCE}/Item.Execute.All"],
    )


def test_a_power_bi_connection_passes_the_invoke_time_check():
    granted = [f"{POWERBI_RESOURCE}/{scope}" for scope in ("Workspace.Read.All", "Dataset.Read.All")]

    validate_required_scopes(get_operation_spec("powerbi.list_workspaces").required_scopes, granted)


def test_a_missing_permission_is_still_reported():
    from lfx.components.microsoft._shared.errors import MicrosoftConnectorError

    with pytest.raises(MicrosoftConnectorError):
        validate_required_scopes(("Dataset.ReadWrite.All",), [f"{POWERBI_RESOURCE}/Dataset.Read.All"])


def test_graph_scope_matching_is_unchanged():
    assert scope_satisfies("Files.ReadWrite.All", "Files.Read")
    assert not scope_satisfies("Mail.Read", "Mail.Send")


# --- unqualification -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("qualified", "bare"),
    [
        (f"{POWERBI_RESOURCE}/Report.Read.All", "Report.Read.All"),
        (f"{FABRIC_RESOURCE}/Item.Execute.All", "Item.Execute.All"),
        (f"{ENVIRONMENT}/user_impersonation", "user_impersonation"),
        ("Mail.Read", "Mail.Read"),
        ("offline_access", "offline_access"),
    ],
)
def test_a_stored_grant_reduces_to_its_permission_name(qualified, bare):
    assert unqualified_scope(qualified) == bare
