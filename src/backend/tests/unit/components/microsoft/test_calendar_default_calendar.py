"""A caller naming the default calendar must not produce a malformed Graph id.

An agent asked "what's on my calendar this week" and sent ``calendar_id: "primary"`` --
Google Calendar's id for the default calendar. Microsoft Graph has no such id, so the
adapter built ``/me/calendars/primary/events`` and Graph answered 400
ErrorInvalidIdMalformed. The operation was implemented correctly and still failed on the
most basic question anyone would ask it.

The fix routes recognised placeholders to ``/me/events``. These tests pin both halves of
that: the placeholders resolve to the default calendar, and a genuine id is still passed
through untouched -- silently redirecting a real calendar id to the default would answer
confidently from the wrong calendar, which is worse than the 400 it replaces.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import (
    _calendar_event_cancel_request,
    _calendar_event_create_request,
    _calendar_event_get_request,
    _calendar_event_update_request,
    _calendar_events_list_request,
)

# A real Graph calendar id: long, opaque, base64-ish. Nothing like the placeholders.
REAL_ID = "AAMkAGI2TG93AAA=" * 2


@pytest.mark.parametrize(
    "alias",
    ["primary", "default", "Default", "PRIMARY", "calendar", "Calendar", "me", "my calendar", "mine", "  primary  "],
)
def test_default_calendar_aliases_address_the_users_own_calendar(alias):
    request = _calendar_events_list_request({"calendar_id": alias})

    assert request.path == "/me/events", f"{alias!r} must resolve to the default calendar"


@pytest.mark.parametrize("blank", [None, "", "   "])
def test_absent_or_blank_calendar_id_is_unchanged_behaviour(blank):
    request = _calendar_events_list_request({"calendar_id": blank} if blank is not None else {})

    assert request.path == "/me/events"


def test_a_real_calendar_id_is_still_honoured():
    request = _calendar_events_list_request({"calendar_id": REAL_ID})

    assert request.path.startswith("/me/calendars/")
    assert request.path.endswith("/events")
    assert "me/events" != request.path


def test_an_unrecognised_value_is_passed_through_not_swallowed():
    # A wrong id must reach Graph and get Graph's error, rather than be redirected to the
    # default calendar and answered from the wrong data.
    request = _calendar_events_list_request({"calendar_id": "Team Holidays"})

    assert request.path.startswith("/me/calendars/")
    assert "Team%20Holidays" in request.path


@pytest.mark.parametrize(
    ("builder", "extra", "expected_suffix"),
    [
        (_calendar_event_get_request, {"event_id": "evt1"}, "/me/events/evt1"),
        (_calendar_event_create_request, {}, "/me/events"),
        (_calendar_event_update_request, {"event_id": "evt1"}, "/me/events/evt1"),
        (_calendar_event_cancel_request, {"event_id": "evt1"}, "/me/events/evt1/cancel"),
    ],
)
def test_every_calendar_builder_handles_the_placeholder(builder, extra, expected_suffix):
    # list_events is simply the one that surfaced first; the same argument reaches all of them.
    request = builder({"calendar_id": "primary", **extra})

    assert request.path == expected_suffix


def test_path_traversal_is_still_blocked():
    # The placeholder shortcut must not become a way around segment quoting: the id has to
    # stay one path segment, so its slashes must arrive percent-encoded.
    request = _calendar_events_list_request({"calendar_id": "../../me/messages"})

    segment = request.path.removeprefix("/me/calendars/").removesuffix("/events")
    assert "/" not in segment, "calendar id escaped its path segment"
    assert segment == "..%2F..%2Fme%2Fmessages"


def test_registry_tells_the_caller_the_field_is_optional():
    from lfx.components.microsoft.connector_service.registry import get_operation_spec

    # The adapter fix is a safety net; the description is what stops the guess being made.
    assert "Omit calendar_id" in get_operation_spec("calendar.list_events").description
