"""Each Microsoft API family needs a token minted for its own resource.

Entra binds an access token to exactly one resource. The connector held one token per
connection and handed it to every adapter, so Power BI, Fabric and Dataverse were all
called with a Microsoft Graph token -- which ``api.powerbi.com`` and the others reject
with 401 regardless of which scopes it carries. That made all 23 non-Graph operations
unreachable in live mode, without any error naming the cause.

The Graph path is deliberately left alone: it works today by sending no ``scope`` on the
refresh grant, so ``resource_scope_for`` returns None for Graph and the request shape is
unchanged.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.api_family import ApiFamily
from lfx.components.microsoft._shared.resources import (
    FABRIC_RESOURCE,
    POWERBI_RESOURCE,
    resource_scope_for,
)
from lfx.components.microsoft.connector_service.registry import get_operation_spec

ENVIRONMENT = "https://contoso.crm.dynamics.com"


def test_graph_sends_no_scope_so_the_working_path_is_untouched():
    assert resource_scope_for(ApiFamily.MICROSOFT_GRAPH) is None


def test_power_bi_asks_for_its_own_audience():
    assert resource_scope_for(ApiFamily.POWERBI_REST) == f"{POWERBI_RESOURCE}/.default"


def test_fabric_asks_for_its_own_audience():
    assert resource_scope_for(ApiFamily.FABRIC_REST) == f"{FABRIC_RESOURCE}/.default"


def test_dataverse_audience_is_the_customers_own_environment():
    # Dataverse's audience is not a Microsoft hostname -- it is the tenant's environment
    # origin, so it cannot be a constant.
    assert resource_scope_for(ApiFamily.DATAVERSE_WEB_API, environment_url=ENVIRONMENT) == f"{ENVIRONMENT}/.default"


@pytest.mark.parametrize("trailing", ["", "/"])
def test_a_trailing_slash_does_not_double_up(trailing):
    assert resource_scope_for(ApiFamily.DATAVERSE_WEB_API, environment_url=f"{ENVIRONMENT}{trailing}") == (
        f"{ENVIRONMENT}/.default"
    )


@pytest.mark.parametrize("missing", [None, "", "   "])
def test_dataverse_without_an_environment_refuses_rather_than_guessing(missing):
    # Substituting any default here would send the user's credentials to a host they did
    # not authorize, so this must fail rather than fall back.
    with pytest.raises(ValueError, match="environment URL"):
        resource_scope_for(ApiFamily.DATAVERSE_WEB_API, environment_url=missing)


def test_the_three_non_graph_audiences_are_all_different():
    scopes = {
        resource_scope_for(ApiFamily.POWERBI_REST),
        resource_scope_for(ApiFamily.FABRIC_REST),
        resource_scope_for(ApiFamily.DATAVERSE_WEB_API, environment_url=ENVIRONMENT),
    }

    assert len(scopes) == 3


@pytest.mark.parametrize(
    ("operation", "api_family"),
    [
        ("powerbi.list_workspaces", ApiFamily.POWERBI_REST),
        ("fabric.list_workspaces", ApiFamily.FABRIC_REST),
        ("dataverse.query_table", ApiFamily.DATAVERSE_WEB_API),
        ("dynamics.get_account_summary", ApiFamily.DATAVERSE_WEB_API),
        ("calendar.list_events", ApiFamily.MICROSOFT_GRAPH),
    ],
)
def test_every_operation_resolves_an_audience_from_its_registered_family(operation, api_family):
    # The audience is derived from the registry rather than restated per adapter, so a new
    # operation cannot be added without one. The spec stores api_family as its string
    # value, which is exactly the form resource_scope_for has to accept at runtime.
    spec = get_operation_spec(operation)

    assert spec.api_family == api_family
    assert resource_scope_for(spec.api_family, environment_url=ENVIRONMENT) == resource_scope_for(
        api_family, environment_url=ENVIRONMENT
    )
