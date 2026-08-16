"""A consent request must only ask for scopes the target resource publishes.

The re-consent path seeds its request with the existing connection's granted scopes, so a
re-consent never narrows what the user already approved. Once scopes became
resource-qualified, that seeding turned into a bug: connecting Power BI on a slot that
already held a Graph connection produced

    https://analysis.windows.net/powerbi/api/Mail.Read

because every retained Graph scope was stamped with the Power BI prefix. No resource
publishes that permission, so Entra rejects the entire authorization -- and it fails at
the Microsoft login page, not in any code path a test would otherwise reach.

Dropping the foreign scopes is correct rather than lossy: one connection covers one
resource, and the Graph connection keeps its own grant.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException, status
from langflow.api.v1.microsoft import (
    _consent_api_family,
    _family_of_existing_grant,
    _qualify_scopes,
    _resolve_reconsent_applications,
)
from lfx.components.microsoft._shared.api_family import ApiFamily
from lfx.components.microsoft._shared.resources import FABRIC_RESOURCE, POWERBI_RESOURCE

GRAPH_SCOPES_ON_AN_EXISTING_CONNECTION = [
    "Mail.Read",
    "Calendars.ReadWrite",
    "Files.ReadWrite.All",
    "Tasks.ReadWrite",
]


def test_a_power_bi_consent_drops_retained_graph_scopes():
    qualified = _qualify_scopes(
        [*GRAPH_SCOPES_ON_AN_EXISTING_CONNECTION, "Workspace.Read.All", "Dataset.Read.All"],
        ApiFamily.POWERBI_REST,
    )

    assert qualified == [
        f"{POWERBI_RESOURCE}/Workspace.Read.All",
        f"{POWERBI_RESOURCE}/Dataset.Read.All",
    ]


@pytest.mark.parametrize("graph_scope", GRAPH_SCOPES_ON_AN_EXISTING_CONNECTION)
def test_no_graph_permission_is_ever_asked_of_power_bi(graph_scope):
    # The specific failure: a Graph permission wearing a Power BI prefix.
    qualified = _qualify_scopes([graph_scope, "Report.Read.All"], ApiFamily.POWERBI_REST)

    assert all(graph_scope not in scope for scope in qualified)


def test_a_fabric_consent_still_drops_graph_permissions():
    # Power BI's Dataset.Read.All survives: Fabric and Power BI are one Entra application,
    # so a consent for either is granted against the same app and may carry both. Only the
    # Graph scope is foreign.
    qualified = _qualify_scopes(
        ["Mail.Read", "Item.Read.All", "Item.Execute.All", "Dataset.Read.All"],
        ApiFamily.FABRIC_REST,
    )

    assert all("Mail.Read" not in scope for scope in qualified)
    assert any(scope.endswith("/Item.Read.All") for scope in qualified)
    assert any(scope.endswith("/Item.Execute.All") for scope in qualified)


def test_power_bi_and_fabric_are_one_consent():
    """A slot holding both components must be connectable.

    Grouping by API family refused this, because powerbi_rest and fabric_rest are
    different families -- but they are the same Entra application, and a Power BI consent
    demonstrably returns Fabric's Item.* permissions qualified with the Power BI resource
    URI. Refusing it made such a slot impossible to connect at all, which is exactly what
    happened on the deployed instance.
    """
    assert _consent_api_family(["powerbi", "fabric"]) is ApiFamily.POWERBI_REST

    scopes = _qualify_scopes(
        ["Workspace.Read.All", "Dataset.Read.All", "Item.Read.All", "Item.Execute.All"],
        ApiFamily.POWERBI_REST,
    )

    # All granted under the Power BI resource URI -- the form Entra actually returns.
    assert all(scope.startswith(f"{POWERBI_RESOURCE}/") for scope in scopes)
    assert any(scope.endswith("/Item.Execute.All") for scope in scopes)


def test_a_graph_consent_is_completely_unchanged():
    # The working path: every Graph scope survives, none gains a prefix.
    assert _qualify_scopes(GRAPH_SCOPES_ON_AN_EXISTING_CONNECTION, ApiFamily.MICROSOFT_GRAPH) == (
        GRAPH_SCOPES_ON_AN_EXISTING_CONNECTION
    )


@pytest.mark.parametrize(
    "api_family",
    [ApiFamily.MICROSOFT_GRAPH, ApiFamily.POWERBI_REST, ApiFamily.FABRIC_REST],
)
def test_offline_access_survives_every_resource_unprefixed(api_family):
    # Without offline_access there is no refresh token, so dropping it would break the
    # connection entirely -- and prefixing it invalidates the request.
    assert "offline_access" in _qualify_scopes(["offline_access", "Workspace.Read.All"], api_family)


@pytest.mark.parametrize("api_family", [ApiFamily.POWERBI_REST, ApiFamily.FABRIC_REST])
def test_user_read_does_not_leak_into_a_non_graph_consent(api_family):
    # User.Read is a Graph permission, not an OIDC scope. Letting it through bare made the
    # request span two resources, which Entra rejects wholesale (AADSTS28000).
    assert "User.Read" not in _qualify_scopes(["User.Read", "Workspace.Read.All"], api_family)


def test_user_read_survives_a_graph_consent():
    assert "User.Read" in _qualify_scopes(["User.Read", "Mail.Read"], ApiFamily.MICROSOFT_GRAPH)


def test_a_power_bi_consent_still_carries_a_refresh_grant():
    qualified = _qualify_scopes(["offline_access", "Workspace.Read.All"], ApiFamily.POWERBI_REST)

    assert "offline_access" in qualified
    assert f"{POWERBI_RESOURCE}/Workspace.Read.All" in qualified


def test_an_unknown_scope_is_not_forwarded():
    assert _qualify_scopes(["Not.A.Real.Scope"], ApiFamily.POWERBI_REST) == []


def test_power_bi_and_fabric_sharing_a_name_stay_separable():
    # Both publish Workspace.Read.All from the same Entra application; the qualified forms
    # must still differ so a connection cannot be mistaken for the other service's.
    power_bi = _qualify_scopes(["Workspace.Read.All"], ApiFamily.POWERBI_REST)
    fabric = _qualify_scopes(["Workspace.Read.All"], ApiFamily.FABRIC_REST)

    assert power_bi != fabric


# --- the mixed-resource guard ---------------------------------------------------------------


def test_a_single_service_resolves_to_its_own_family():
    # The registry stores api_family as a plain string, so this also pins the coercion:
    # without it the identity checks downstream silently fail and the guard below raises
    # AttributeError -- a 500 where the point was to return an explanatory 400.
    assert _consent_api_family(["powerbi"]) is ApiFamily.POWERBI_REST
    assert _consent_api_family(["calendar"]) is ApiFamily.MICROSOFT_GRAPH


def test_two_applications_of_one_service_are_fine():
    # Dataverse and Dynamics are two applications over the same Dataverse Web API.
    assert _consent_api_family(["dataverse", "dynamics"]) is ApiFamily.DATAVERSE_WEB_API


def test_several_graph_applications_are_fine():
    assert _consent_api_family(["calendar", "teams", "excel", "todo"]) is ApiFamily.MICROSOFT_GRAPH


def test_no_applications_falls_back_to_graph():
    # The connect button sends no applications at all, so this is the common path.
    assert _consent_api_family([]) is ApiFamily.MICROSOFT_GRAPH


@pytest.mark.parametrize(
    "applications",
    [["calendar", "powerbi"], ["teams", "dataverse"], ["fabric", "dynamics"], ["calendar", "fabric"]],
)
def test_a_consent_spanning_services_is_refused_with_an_explanation(applications):
    # Entra cannot grant one authorization across resources; it fails at the login page
    # with an invalid-scope error naming nothing. Refusing here makes it answerable.
    with pytest.raises(HTTPException) as caught:
        _consent_api_family(applications)

    assert caught.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "one service at a time" in caught.value.detail


def test_an_unknown_application_does_not_trigger_the_guard():
    assert _consent_api_family(["calendar", "not_a_real_application"]) is ApiFamily.MICROSOFT_GRAPH


# --- re-consent must stay on the resource the slot is already for --------------------------


class _Result:
    def __init__(self, value):
        self._value = value

    def first(self):
        return self._value


class _Session:
    def __init__(self, connection=None):
        self._connection = connection

    async def exec(self, _statement):
        return _Result(self._connection)


class _Connection:
    def __init__(self, granted_scopes):
        self.granted_scopes = granted_scopes


class _Slot:
    connection_id = "mconn_test"


def test_a_power_bi_grant_identifies_its_own_resource():
    granted = [f"{POWERBI_RESOURCE}/Workspace.Read.All", "offline_access"]

    assert _family_of_existing_grant(granted) is ApiFamily.POWERBI_REST


def test_a_fabric_grant_identifies_its_own_resource():
    assert _family_of_existing_grant([f"{FABRIC_RESOURCE}/Item.Read.All"]) is ApiFamily.FABRIC_REST


def test_a_graph_grant_identifies_no_non_graph_resource():
    # Graph scopes are never qualified, so there is no prefix to read -- and nothing to
    # override the existing Graph behaviour with.
    assert _family_of_existing_grant(["Mail.Read", "Calendars.ReadWrite", "offline_access"]) is None


async def test_reconsent_on_a_power_bi_slot_stays_power_bi():
    """The UI's reconnect button sends no applications at all.

    Re-consent *replaces* the slot's connection and revokes the old one, so resolving to
    Graph meant clicking Refresh Permissions on a working Power BI, Fabric or Dataverse
    slot swapped it for a Graph connection holding only offline_access -- after which
    every operation on that slot failed MISSING_PERMISSION, and clicking again reproduced
    it. The existing grant records which resource it is for; that is what decides.
    """
    session = _Session(_Connection([f"{POWERBI_RESOURCE}/Workspace.Read.All", "offline_access"]))

    applications = await _resolve_reconsent_applications(session, _Slot(), "flow-1", "powerbi", [])

    assert applications == ["powerbi"]


async def test_reconsent_on_a_fabric_slot_stays_fabric():
    session = _Session(_Connection([f"{FABRIC_RESOURCE}/Item.Read.All"]))

    assert await _resolve_reconsent_applications(session, _Slot(), "flow-1", "fabric", []) == ["fabric"]


async def test_reconsent_on_a_graph_slot_is_unchanged():
    # No non-Graph prefix to find, and the flow read returns nothing, so this resolves to
    # the empty list the Graph path has always used.
    session = _Session(_Connection(["Mail.Read", "offline_access"]))

    assert await _resolve_reconsent_applications(session, _Slot(), "flow-1", "default", []) == []


async def test_an_explicit_reconsent_request_still_wins():
    session = _Session(_Connection([f"{POWERBI_RESOURCE}/Workspace.Read.All"]))

    assert await _resolve_reconsent_applications(session, _Slot(), "flow-1", "powerbi", ["fabric"]) == ["fabric"]


async def test_reconsent_without_an_existing_connection_falls_back_to_the_flow():
    assert await _resolve_reconsent_applications(_Session(None), None, "flow-1", "powerbi", []) == []
