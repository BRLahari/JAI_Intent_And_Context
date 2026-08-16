"""A missing To Do list id must produce a usable error, not an opaque Graph 400.

Every To Do operation except listing the lists is scoped to one list, and Graph has no
default-list endpoint -- there is no `/me/todo/tasks`. Omitting the id built
`/me/todo/lists//tasks`, which Graph rejected with a bare 400 invalidRequest naming
nothing. An agent asked "what are my tasks?" has no list id yet, no way to learn from that
response that it needs one, and no reason to think calling a different operation first
would help.

Calendar and Excel had the same empty-segment shape and could be fixed with a `/me/...`
fallback. To Do cannot -- there is no default list to fall back to -- so the fix is to
refuse clearly and name the remedy instead.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import _GRAPH_OPERATIONS
from lfx.components.microsoft.connector_service.registry import get_operation_spec

LIST_ID = "AAMkAGIwZTk0NjY4LTk0"
SCOPED_OPERATIONS = [
    ("todo.list_tasks", {}),
    ("todo.create_task", {"title": "x"}),
    ("todo.update_task", {"task_id": "t1", "changes": {}}),
    ("todo.complete_task", {"task_id": "t1"}),
    ("todo.remove_task", {"task_id": "t1"}),
]
IDS = [operation for operation, _ in SCOPED_OPERATIONS]


def build(operation: str, payload: dict):
    return _GRAPH_OPERATIONS[operation].build_request(payload)


@pytest.mark.parametrize(("operation", "extra"), SCOPED_OPERATIONS, ids=IDS)
@pytest.mark.parametrize("missing", [{}, {"task_list_id": ""}, {"task_list_id": "   "}, {"task_list_id": None}])
def test_a_missing_list_id_is_refused_before_reaching_graph(operation, extra, missing):
    with pytest.raises(MicrosoftConnectorError) as caught:
        build(operation, {**extra, **missing})

    message = str(caught.value)
    assert "task_list_id is required" in message
    assert "todo.list_task_lists" in message, "the error must name where to get the id"


@pytest.mark.parametrize(("operation", "extra"), SCOPED_OPERATIONS, ids=IDS)
@pytest.mark.parametrize("placeholder", ["default", "defaultList", "primary", "Tasks", "my tasks", "inbox", "to-do"])
def test_a_placeholder_list_id_is_refused_with_the_same_remedy(operation, extra, placeholder):
    """A made-up id must not be concatenated into a path.

    The agent sent `task_list_id: "default"` -- after successfully listing the lists, so it
    was holding real ids at the time. Graph has no /me/todo/lists/default, so this produced
    the same opaque 400 as omitting the field entirely.
    """
    with pytest.raises(MicrosoftConnectorError) as caught:
        build(operation, {**extra, "task_list_id": placeholder})

    message = str(caught.value)
    assert "todo.list_task_lists" in message
    assert placeholder in message, "the error should show what was rejected"


def test_a_real_looking_id_is_not_mistaken_for_a_placeholder():
    # Only short well-known words are refused; anything id-shaped goes through untouched.
    request = build("todo.list_tasks", {"task_list_id": LIST_ID})

    assert LIST_ID in request.path


@pytest.mark.parametrize(("operation", "extra"), SCOPED_OPERATIONS, ids=IDS)
def test_a_supplied_list_id_builds_the_expected_path(operation, extra):
    request = build(operation, {"task_list_id": LIST_ID, **extra})

    assert request.path.startswith(f"/me/todo/lists/{LIST_ID}/tasks")
    assert "/lists//" not in request.path


def test_the_legacy_list_id_spelling_still_works():
    # The builder accepted `list_id` as well as the registry's `task_list_id`; dropping
    # that silently would break any caller already using it.
    request = build("todo.list_tasks", {"list_id": LIST_ID})

    assert request.path == f"/me/todo/lists/{LIST_ID}/tasks"


def test_listing_the_lists_needs_no_id():
    # This is the operation that supplies the id, so it must never require one.
    request = build("todo.list_task_lists", {})

    assert request.path == "/me/todo/lists"


def test_the_registry_says_where_the_id_comes_from():
    description = get_operation_spec("todo.list_tasks").description

    assert "task_list_id is required" in description
    assert "todo.list_task_lists" in description
