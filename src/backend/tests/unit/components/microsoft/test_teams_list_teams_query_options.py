"""`teams.list_teams` must not send OData options Graph refuses to accept.

`/me/joinedTeams` is a navigation property rather than a queryable collection: it rejects
`$top` and `$filter` with a 400 instead of ignoring them. The builder forwarded both and
the registry advertised them as request fields, so an agent asked "what teams am I in?",
helpfully added `top: 50`, and the call failed every single time. Calling it with no body
worked -- which is why the operation looked healthy under direct testing and failed the
moment a model drove it.

The registry half matters as much as the adapter half: a field that is advertised will be
filled in, so the fix is to stop offering what cannot be honoured.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import _GRAPH_OPERATIONS
from lfx.components.microsoft.connector_service.registry import get_operation_spec

TEAMS = [{"id": f"t{i}", "displayName": f"Team {i}"} for i in range(5)]


def build(operation: str, payload: dict):
    return _GRAPH_OPERATIONS[operation].build_request(payload)


class _FakeResponse:
    content = b"{}"

    def json(self):
        return {"value": TEAMS}


async def run_list_teams(payload: dict):
    """Execute the handler against a stubbed Graph, capturing the request it sends."""
    sent = {}

    async def send(operation, request, access_token):  # noqa: ARG001
        sent["request"] = request
        return _FakeResponse()

    context = SimpleNamespace(operation="teams.list_teams", payload=payload, access_token="t", send=send)  # noqa: S106
    result = await _GRAPH_OPERATIONS["teams.list_teams"].execute(context)
    return sent["request"], result


@pytest.mark.parametrize("payload", [{}, {"top": 50}, {"top": 5}, {"filter": "displayName eq 'x'"}])
async def test_no_query_options_ever_reach_joined_teams(payload):
    request, _ = await run_list_teams(payload)

    assert request.path == "/me/joinedTeams"
    assert not request.params, f"{payload} leaked query options Graph rejects: {request.params}"


@pytest.mark.parametrize(("top", "expected"), [(3, 3), (50, 5), (None, 5), (0, 5), ("2", 2), ("nonsense", 5)])
async def test_top_is_applied_to_the_response_instead(top, expected):
    # The field is advertised, so it must do something; it is just not Graph that does it.
    _, result = await run_list_teams({} if top is None else {"top": top})

    assert len(result["teams"]) == expected


def test_the_registry_still_declares_a_field_it_honours():
    # Every operation must declare its request fields, and `filter` cannot be honoured at
    # all -- so it goes, and `top` stays because the adapter applies it.
    assert get_operation_spec("teams.list_teams").request_fields == ("top",)


def test_sibling_operations_keep_their_paging():
    # /me/chats is a real collection and does accept $top; the fix must not spread to it.
    request = build("teams.list_chats", {"top": 10})

    assert request.path == "/me/chats"
    assert request.params["$top"] == 10


def test_list_channels_is_unaffected():
    request = build("teams.list_channels", {"team_id": "team-1", "top": 50})

    assert request.path == "/teams/team-1/channels"
    assert not request.params
