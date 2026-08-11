"""Mail search terms must reach Graph's ``$search`` quoted.

Graph accepts an unquoted bare word but returns 400 for unquoted KQL field syntax, so
``from:someone`` -- the most natural way to search a mailbox, and what an agent composes
without being told to -- failed while ``Sriram`` succeeded. The bug was invisible to the
existing suite because every fixture searched with a single bare word.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import (
    _mail_messages_list_request,
    _quoted_search_value,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Sriram", '"Sriram"'),
        ("from:Sriram", '"from:Sriram"'),
        ("subject:invoice", '"subject:invoice"'),
        # Already-quoted input must not end up doubly quoted, which matches nothing.
        ('"from:Sriram"', '"from:Sriram"'),
        # Whitespace around the term is the caller's typo, not part of the search.
        ("  from:Sriram  ", '"from:Sriram"'),
        # An interior quote must not terminate the quoted string early.
        ('say "hello"', '"say \\"hello\\""'),
        ("back\\slash", '"back\\\\slash"'),
    ],
)
def test_search_values_are_quoted_for_graph(raw, expected):
    assert _quoted_search_value(raw) == expected


def test_mail_search_request_quotes_the_query():
    request = _mail_messages_list_request({"query": "from:Sriram", "top": 3})

    assert request.params["$search"] == '"from:Sriram"'
    assert request.params["$top"] == 3
    assert request.path == "/me/messages"


def test_mail_request_omits_search_when_no_query():
    # A listing with no query must not send an empty $search, which Graph also rejects.
    request = _mail_messages_list_request({"top": 5})

    assert "$search" not in request.params
    assert request.params["$top"] == 5


def test_mail_request_targets_folder_when_given():
    request = _mail_messages_list_request({"folder_id": "inbox", "query": "from:Sriram"})

    assert request.path == "/me/mailFolders/inbox/messages"
    assert request.params["$search"] == '"from:Sriram"'
