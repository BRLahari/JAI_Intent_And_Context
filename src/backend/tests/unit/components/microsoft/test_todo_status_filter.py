"""A requested To Do status must reach Graph as a value its enum accepts.

`status` was quoted and passed straight into `$filter`, so an agent asking for unfinished
tasks sent `status: "notCompleted"` and produced `status eq 'notCompleted'`. Graph's
todoTask.status is a closed enum that has no such member, so it answered a bare 400 naming
nothing -- and the operation advertised `status` without saying what it accepts, so there
was no way to get it right except by already knowing the enum.

"Everything still outstanding" is also the most obvious thing to ask a to-do list for, and
the enum cannot express it with `eq` at all. That intent is unambiguous, so it is
translated rather than rejected.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import _GRAPH_OPERATIONS
from lfx.components.microsoft.connector_service.registry import get_operation_spec

LIST_ID = "AAMkAGIwZTk0NjY4LTk0"


def build(status=None, **extra):
    payload = {"task_list_id": LIST_ID, **extra}
    if status is not None:
        payload["status"] = status
    return _GRAPH_OPERATIONS["todo.list_tasks"].build_request(payload)


@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        ("notStarted", "status eq 'notStarted'"),
        ("inProgress", "status eq 'inProgress'"),
        ("completed", "status eq 'completed'"),
        ("waitingOnOthers", "status eq 'waitingOnOthers'"),
        ("deferred", "status eq 'deferred'"),
    ],
)
def test_every_enum_member_is_accepted(requested, expected):
    assert build(requested).params["$filter"] == expected


@pytest.mark.parametrize("spelling", ["notstarted", "NOTSTARTED", "  notStarted  ", "NotStarted"])
def test_casing_and_padding_do_not_decide_whether_a_call_works(spelling):
    # A model will not reliably reproduce Graph's camelCase.
    assert build(spelling).params["$filter"] == "status eq 'notStarted'"


@pytest.mark.parametrize(
    "spelling",
    ["notCompleted", "not_completed", "not completed", "incomplete", "uncompleted", "open", "active", "pending"],
)
def test_outstanding_is_translated_rather_than_rejected(spelling):
    # The enum cannot say this with `eq`, and it is what a to-do list is usually asked for.
    assert build(spelling).params["$filter"] == "status ne 'completed'"


def test_an_unknown_status_names_the_valid_values():
    with pytest.raises(MicrosoftConnectorError) as caught:
        build("halfway")

    message = str(caught.value)
    assert "notStarted" in message
    assert "deferred" in message
    assert "halfway" in message


@pytest.mark.parametrize("blank", [None, "", "   "])
def test_no_status_means_no_filter(blank):
    request = build(blank) if blank is not None else build()

    assert "$filter" not in request.params
    assert request.path.endswith("/tasks")


def test_status_composes_with_top():
    request = build("notStarted", top=25)

    assert request.params["$top"] == 25
    assert request.params["$filter"] == "status eq 'notStarted'"


def test_the_registry_lists_the_accepted_values():
    description = get_operation_spec("todo.list_tasks").description

    for value in ("notStarted", "inProgress", "completed", "waitingOnOthers", "deferred", "notCompleted"):
        assert value in description
