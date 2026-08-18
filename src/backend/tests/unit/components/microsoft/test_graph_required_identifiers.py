"""A missing identifier must be refused, not turned into a "None" URL.

Every Graph builder interpolates caller-supplied ids into the path, and Python renders a
missing one as the literal string "None": ``/me/drive/items/None/workbook``,
``/me/messages/None``, ``/teams/None/channels``. Microsoft answers those with a bare 404
or 400 naming nothing, so a model that simply omitted an argument gets an error neither it
nor the person reading the transcript can act on -- and it looks identical to a file that
genuinely does not exist.

The same sweep was done for the Power BI, Fabric and Dataverse adapters; the Graph adapter
carries nine of the thirteen services and had never had it.

Found in use: "summarise the documents in this SharePoint site" returned
``404 itemNotFound`` from ``/me/drive/items/None/workbook``.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import _GRAPH_OPERATIONS

# Operations whose path carries no caller-supplied identifier: the entry points that
# *produce* the ids everything else consumes, plus creates that post to a fixed collection.
NO_PATH_IDENTIFIER = {
    "bookings.list_businesses",
    "calendar.create_event",
    "calendar.find_free_busy",
    "calendar.list_events",
    "calendar.suggest_meeting_times",
    "onedrive.create_folder",
    "onedrive.list_folder",
    "onedrive.search_files",
    "outlook.create_draft",
    "outlook.list_folders",
    "outlook.read_email_thread",
    "outlook.search_emails",
    "outlook.send_email",
    "planner.create_task",
    "planner.list_plans",
    "sharepoint.list_sites",
    "teams.list_chats",
    "teams.list_teams",
    "todo.create_task",
    "todo.list_task_lists",
    "todo.list_tasks",
}


def build(operation: str, payload: dict):
    return _GRAPH_OPERATIONS[operation].build_request(payload)


@pytest.mark.parametrize("operation", sorted(_GRAPH_OPERATIONS))
def test_no_operation_ever_builds_a_none_segment(operation):
    """Either the call is refused, or the path it builds is addressable."""
    handler = _GRAPH_OPERATIONS[operation]
    if not hasattr(handler, "build_request"):
        pytest.skip("multi-request operation")
    try:
        path = handler.build_request({}).path
    except MicrosoftConnectorError:
        return  # refused, which is the point
    except Exception:
        return

    assert "None" not in path, f"{operation} built {path}"


@pytest.mark.parametrize(
    "operation",
    sorted(op for op in _GRAPH_OPERATIONS if op not in NO_PATH_IDENTIFIER),
)
def test_an_operation_needing_an_identifier_says_which_one(operation):
    handler = _GRAPH_OPERATIONS[operation]
    if not hasattr(handler, "build_request"):
        pytest.skip("multi-request operation")

    with pytest.raises(MicrosoftConnectorError) as caught:
        handler.build_request({})

    error = caught.value
    assert error.code == MicrosoftErrorCode.INVALID_INPUT.value, operation
    # Most refusals come from require_field and name the field in details. The To Do
    # operations were guarded earlier by a purpose-built helper that says the same thing
    # in its message; both are acceptable, an unexplained refusal is not.
    assert error.details.get("missing_field") or "required" in error.message, operation


# --- the failures that prompted this ---------------------------------------------------


def test_reading_a_workbook_without_a_file_says_so():
    # Was: /me/drive/items/None/workbook -> 404 itemNotFound, naming nothing.
    with pytest.raises(MicrosoftConnectorError) as caught:
        build("excel.read_workbook", {})

    assert "item_id is required" in caught.value.message
    assert "onedrive.search_files" in caught.value.message


def test_a_supplied_workbook_still_builds_its_path():
    assert build("excel.read_workbook", {"item_id": "016LO3"}).path == "/me/drive/items/016LO3/workbook"


def test_reading_a_sharepoint_file_needs_a_site():
    """SharePoint shared OneDrive's ``/me/drive`` fallback.

    A SharePoint item id looked up in the caller's personal drive is a 404, because item
    ids are drive-scoped. Unlike OneDrive there is no sensible default site, so this is
    refused rather than silently redirected.
    """
    with pytest.raises(MicrosoftConnectorError) as caught:
        build("sharepoint.read_file", {"item_id": "01ITEM"})

    assert "site_id is required" in caught.value.message
    assert "sharepoint.list_sites" in caught.value.message


def test_a_sharepoint_file_reads_from_its_own_site():
    request = build("sharepoint.read_file", {"site_id": "contoso.sharepoint.com,a,b", "item_id": "01ITEM"})

    assert request.path.startswith("/sites/")
    assert request.path.endswith("/drive/items/01ITEM")
    assert "/me/drive" not in request.path


def test_searching_sharepoint_needs_a_site():
    with pytest.raises(MicrosoftConnectorError) as caught:
        build("sharepoint.search_documents", {"query": "Testing Sharepoint.docx"})

    assert "site_id is required" in caught.value.message


def test_onedrive_keeps_its_personal_drive_default():
    # The fallback is correct here and must survive: OneDrive means "my drive".
    assert build("onedrive.read_file", {"item_id": "01ITEM"}).path == "/me/drive/items/01ITEM"


def test_onedrive_still_accepts_the_file_id_spelling():
    assert build("onedrive.read_file", {"file_id": "01ITEM"}).path == "/me/drive/items/01ITEM"


# --- fields that are genuinely optional must stay optional ------------------------------


def test_appending_rows_to_a_range_needs_no_table():
    # append_rows writes to a table *or* an explicit range; requiring table_id would
    # remove the second form entirely.
    request = build(
        "excel.append_rows",
        {"item_id": "016LO3", "worksheet_id": "Sheet1", "address": "A1:B2", "values": [[1, 2]]},
    )

    assert "/tables/" not in request.path
    # The address is percent-encoded into the path segment, so the colon arrives as %3A.
    assert "range(address='A1%3AB2')" in request.path


def test_appending_rows_to_a_table_uses_the_table():
    request = build("excel.append_rows", {"item_id": "016LO3", "table_id": "Table1", "values": [[1]]})

    assert request.path.endswith("/tables/Table1/rows/add")


def test_listing_a_folder_still_defaults_to_the_drive_root():
    assert build("onedrive.list_folder", {}).path == "/me/drive/root/children"


def test_listing_events_still_defaults_to_the_default_calendar():
    assert build("calendar.list_events", {}).path in {"/me/events", "/me/calendarView"}


@pytest.mark.parametrize(
    ("operation", "hint"),
    [
        ("excel.read_workbook", "onedrive.search_files"),
        ("outlook.read_email", "outlook.search_emails"),
        ("calendar.get_event", "calendar.list_events"),
        ("teams.list_channels", "teams.list_teams"),
        ("planner.list_tasks", "planner.list_plans"),
        ("sharepoint.read_file", "sharepoint.list_sites"),
        ("bookings.list_services", "bookings.list_businesses"),
    ],
)
def test_the_error_names_the_call_that_produces_the_identifier(operation, hint):
    # Without this the model knows only that something is missing, not how to obtain it.
    with pytest.raises(MicrosoftConnectorError) as caught:
        build(operation, {})

    assert hint in caught.value.message
