"""A requested date range must be applied by Graph, not hoped for.

`start` and `end` were passed to `_optional_params`, which renders `top`/`filter`/`select`
and forwards anything else under its own name. `/me/events` has no `start` or `end` option,
so Graph ignored them: a one-day window returned fifty events spanning three months. It
never errored, which is what made it dangerous -- an agent summarising the result answers
from whatever arbitrary page it received, and silently omits events past the page.

These tests pin the endpoint choice, because that is the whole fix: a range belongs to
`/calendarView`, which filters server-side and expands recurring series into occurrences.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import (
    _calendar_events_list_request as list_events,
)

WEEK = {"start": "2026-08-15T00:00:00Z", "end": "2026-08-16T00:00:00Z"}


def test_a_range_uses_calendar_view_not_events():
    request = list_events(dict(WEEK))

    assert request.path == "/me/calendarView", "a date range must go to the endpoint that accepts one"
    assert request.params["startDateTime"] == WEEK["start"]
    assert request.params["endDateTime"] == WEEK["end"]


def test_the_range_is_never_sent_as_an_ignored_parameter():
    # The regression itself: `start`/`end` reaching Graph under their own names do nothing.
    request = list_events(dict(WEEK))

    assert "start" not in request.params
    assert "end" not in request.params


def test_results_are_ordered_chronologically():
    # "What is on my calendar this week" is a chronological question; unordered results
    # made the answer read as arbitrary even when the set was right.
    assert list_events(dict(WEEK)).params["$orderby"] == "start/dateTime"


def test_no_range_still_lists_events():
    request = list_events({"top": 10})

    assert request.path == "/me/events"
    assert request.params["$top"] == 10
    assert "startDateTime" not in request.params


@pytest.mark.parametrize(
    ("payload", "expected_filter"),
    [
        ({"start": "2026-08-15T00:00:00Z"}, "start/dateTime ge '2026-08-15T00:00:00'"),
        ({"end": "2026-08-16T00:00:00Z"}, "end/dateTime le '2026-08-16T00:00:00'"),
    ],
)
def test_one_sided_range_filters_rather_than_inventing_the_other_side(payload, expected_filter):
    # calendarView requires both bounds. Fabricating the missing one would answer a
    # question the caller did not ask.
    request = list_events(payload)

    assert request.path == "/me/events"
    assert request.params["$filter"] == expected_filter


def test_a_range_on_a_named_calendar_keeps_the_calendar():
    request = list_events({"calendar_id": "AAMkAGI2TG93AAA=", **WEEK})

    assert request.path.startswith("/me/calendars/")
    assert request.path.endswith("/calendarView")


def test_the_default_calendar_alias_still_resolves_with_a_range():
    # The two calendar fixes must compose: a placeholder id plus a range.
    request = list_events({"calendar_id": "primary", **WEEK})

    assert request.path == "/me/calendarView"


@pytest.mark.parametrize("blank", ["", "   ", None])
def test_blank_bounds_are_not_treated_as_a_range(blank):
    request = list_events({"start": blank, "end": blank})

    assert request.path == "/me/events"
    assert "$filter" not in request.params


def test_top_and_select_survive_the_range_path():
    request = list_events({**WEEK, "top": 25, "select": ["subject", "start"]})

    assert request.params["$top"] == 25
    assert request.params["$select"] == "subject,start"
    assert request.params["startDateTime"] == WEEK["start"]


def test_registry_tells_the_caller_a_range_needs_both_bounds():
    from lfx.components.microsoft.connector_service.registry import get_operation_spec

    description = get_operation_spec("calendar.list_events").description
    assert "both start and end" in description
    assert {"start", "end"} <= set(get_operation_spec("calendar.list_events").request_fields)
