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
        # No search term at all: Graph rejects an empty $search, and an agent asked for
        # "my latest 5 emails" has nothing to search for.
        ("", None),
        ("   ", None),
        ('""', None),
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


@pytest.mark.parametrize("blank", ["", "   ", '""', "\t"])
def test_blank_query_sends_no_search_at_all(blank):
    request = _mail_messages_list_request({"query": blank, "top": 5})

    assert "$search" not in request.params
    assert request.params["$top"] == 5


def test_mail_request_omits_search_when_no_query():
    # A listing with no query must not send an empty $search, which Graph also rejects.
    request = _mail_messages_list_request({"top": 5})

    assert "$search" not in request.params
    assert request.params["$top"] == 5


def test_mail_request_targets_folder_when_given():
    request = _mail_messages_list_request({"folder_id": "inbox", "query": "from:Sriram"})

    assert request.path == "/me/mailFolders/inbox/messages"
    assert request.params["$search"] == '"from:Sriram"'


@pytest.mark.parametrize(
    ("raw_select", "expected"),
    [
        (["id", "subject", "from"], "id,subject,from"),
        ("id,subject", "id,subject"),
        (("id", "subject"), "id,subject"),
        (["id", "", "  ", "subject"], "id,subject"),
    ],
)
def test_list_valued_select_is_comma_joined(raw_select, expected):
    # Sent as a list, httpx encodes $select as a repeated parameter and Graph returns 400.
    request = _mail_messages_list_request({"select": raw_select, "top": 5})

    assert request.params["$select"] == expected


@pytest.mark.parametrize("empty", [[], (), ""])
def test_empty_select_is_omitted_entirely(empty):
    request = _mail_messages_list_request({"select": empty, "top": 5})

    assert "$select" not in request.params
    assert request.params["$top"] == 5


def test_agent_shaped_latest_emails_request_is_valid():
    # The exact body a model produced for "get my latest 5 emails from Inbox".
    request = _mail_messages_list_request(
        {"query": "", "folder_id": "Inbox", "top": 5, "select": ["id", "subject", "from", "receivedDateTime"]}
    )

    assert request.path == "/me/mailFolders/Inbox/messages"
    assert request.params["$select"] == "id,subject,from,receivedDateTime"
    assert request.params["$top"] == 5
    assert "$search" not in request.params
