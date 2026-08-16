"""Fixes for advertised fields that the endpoint never honoured.

Each of these was found the same way: compare what an operation tells the model it accepts
against what its builder does with it. The failures were silent -- a 200 with a wrong or
empty answer -- which is why none of them surfaced in ordinary use.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import (
    _GRAPH_OPERATIONS,
    _meeting_time_suggestions_result,
    _planner_task_payload,
)
from lfx.components.microsoft.connector_service.registry import get_operation_spec


def build(operation: str, payload: dict):
    return _GRAPH_OPERATIONS[operation].build_request(payload)


# --- outlook.read_email_thread could not read a thread ------------------------------------


def test_a_thread_reads_the_conversation_not_one_message():
    request = build("outlook.read_email_thread", {"conversation_id": "AAQkAD00"})

    assert request.path == "/me/messages"
    assert request.params["$filter"] == "conversationId eq 'AAQkAD00'"
    assert request.params["$orderby"] == "receivedDateTime"


def test_a_thread_without_a_conversation_id_says_where_to_get_one():
    # Previously this built /me/messages/None and returned 400 ErrorInvalidIdMalformed,
    # naming a field the caller never sent.
    with pytest.raises(MicrosoftConnectorError) as caught:
        build("outlook.read_email_thread", {"message_id": "AAMk"})

    assert "conversation_id is required" in str(caught.value)
    assert "outlook.read_email" in str(caught.value)


def test_a_quote_in_a_conversation_id_cannot_break_the_filter():
    request = build("outlook.read_email_thread", {"conversation_id": "a'b"})

    assert request.params["$filter"] == "conversationId eq 'a''b'"


def test_thread_top_is_forwarded():
    assert build("outlook.read_email_thread", {"conversation_id": "x", "top": 20}).params["$top"] == 20


# --- calendar.suggest_meeting_times always answered "none" ---------------------------------


def test_meeting_suggestions_are_read_from_the_result_not_a_collection():
    # findMeetingTimes returns a meetingTimeSuggestionsResult, which has no "value" key, so
    # reading it as an OData collection yielded [] for every response.
    data = {"meetingTimeSuggestions": [{"confidence": 100}, {"confidence": 50}]}

    assert len(_meeting_time_suggestions_result(data)["suggestions"]) == 2


def test_an_empty_result_keeps_graphs_reason():
    result = _meeting_time_suggestions_result(
        {"meetingTimeSuggestions": [], "emptySuggestionsReason": "AttendeesUnavailable"}
    )

    assert result["suggestions"] == []
    assert result["empty_suggestions_reason"] == "AttendeesUnavailable"


@pytest.mark.parametrize("data", [None, [], "nope", {}])
def test_a_malformed_suggestions_response_is_still_a_list(data):
    assert _meeting_time_suggestions_result(data)["suggestions"] == []


# --- calendar events were always stamped UTC ----------------------------------------------


def test_create_event_advertises_the_time_zone_it_honours():
    # The builder already read time_zone; not advertising it meant the model was told to use
    # "only the field names listed", so the UTC fallback always won -- on a WRITE_HIGH
    # operation whose confirmation preview showed the caller's own string.
    assert "time_zone" in get_operation_spec("calendar.create_event").request_fields


def test_update_event_documents_the_time_zone_key():
    assert "time_zone" in get_operation_spec("calendar.update_event").description


# --- planner.update_task could not mark a task done ----------------------------------------


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"percentComplete": 100}, {"percentComplete": 100}),
        ({"percent_complete": 50}, {"percentComplete": 50}),
        ({"title": "New"}, {"title": "New"}),
        ({"dueDateTime": "2026-09-01T00:00:00Z"}, {"dueDateTime": "2026-09-01T00:00:00Z"}),
        ({"due_date": "2026-09-01T00:00:00Z"}, {"dueDateTime": "2026-09-01T00:00:00Z"}),
        ({"priority": 1}, {"priority": 1}),
    ],
)
def test_planner_changes_accept_both_spellings(changes, expected):
    # `changes` is advertised as free-form with no key list, so a caller reasonably sends
    # Graph's own casing. Four snake_case keys were mapped and everything else dropped, so
    # {"percentComplete": 100} produced an empty body and a PATCH that reported success
    # having changed nothing.
    assert _planner_task_payload({"changes": changes}) == expected


def test_planner_ignores_keys_that_are_not_task_properties():
    assert _planner_task_payload({"changes": {"nonsense": 1, "title": "T"}}) == {"title": "T"}


# --- planner.list_plans was unreachable ----------------------------------------------------


def test_list_plans_defaults_to_the_signed_in_user():
    # No operation anywhere returns a Microsoft 365 group id, so requiring one made this
    # unreachable; absent, it built /groups/None/planner/plans.
    assert build("planner.list_plans", {}).path == "/me/planner/plans"


def test_list_plans_still_accepts_a_group():
    assert build("planner.list_plans", {"group_id": "grp"}).path == "/groups/grp/planner/plans"


# --- excel.read_table promised rows it never returns ---------------------------------------


def test_read_table_no_longer_promises_row_data():
    # Graph's workbookTable carries only metadata; `rows` was never present in the result.
    spec = get_operation_spec("excel.read_table")

    assert spec.response_fields == ("table",)
    assert "excel.read_range" in spec.description
