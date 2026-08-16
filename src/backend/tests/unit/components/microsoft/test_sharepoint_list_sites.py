"""Listing SharePoint sites must return the sites, not an empty list.

Graph's `/sites` is a search endpoint wearing a collection's clothes: called with no
`search` term it returns an empty collection rather than every site. The builder only set
`search` when a query was supplied, so `sharepoint.list_sites` with no arguments -- which
is exactly how "what SharePoint sites do we have?" arrives -- answered "none".

That is worse than a 400. Nothing errored, so the caller cannot distinguish an empty tenant
from a question it failed to ask, and an agent reports the empty result as fact.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import _GRAPH_OPERATIONS


def build(payload: dict):
    return _GRAPH_OPERATIONS["sharepoint.list_sites"].build_request(payload)


@pytest.mark.parametrize("payload", [{}, {"top": 25}, {"query": ""}, {"query": "   "}, {"query": None}])
def test_no_query_asks_for_every_site(payload):
    request = build(payload)

    assert request.path == "/sites"
    assert request.params["search"] == "*", "an absent query must mean all sites, not no sites"


def test_a_search_term_is_still_honoured():
    request = build({"query": "Finance"})

    assert request.params["search"] == "Finance"


def test_a_padded_term_is_used_not_discarded():
    request = build({"query": "  Finance  "})

    assert request.params["search"] == "Finance"


def test_top_still_applies():
    request = build({"top": 10})

    assert request.params["$top"] == 10
    assert request.params["search"] == "*"


def test_search_is_never_absent():
    # The regression was a missing parameter, so assert on its presence directly: any
    # future refactor that drops it silently reintroduces "you have no sites".
    for payload in ({}, {"query": "x"}, {"top": 5}, {"query": "", "top": 5}):
        assert "search" in build(payload).params, payload
