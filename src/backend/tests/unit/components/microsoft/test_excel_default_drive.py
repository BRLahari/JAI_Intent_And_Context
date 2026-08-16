"""Excel must address the caller's own drive when no drive id is supplied.

`_workbook_item_path` built `/drives/{drive_id}/items/...` unconditionally, so a caller
holding only an item id produced `/drives//items/...` and Graph answered 400
invalidRequest. Every Excel operation routes through that helper, so all seven failed for
the ordinary case: `onedrive.search_files` returns an item id and no drive id, which is
therefore all an agent normally has when it goes to read a spreadsheet.

The drive builders already fall back to `/me/drive`; these tests pin that Excel now does
too, across every operation rather than only the one that surfaced it.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import _GRAPH_OPERATIONS

ITEM = "016LO3XGE2BCCI2FQPEZEKAP5NS7TAP55C"
DRIVE = "b!realDriveId"

# analyze_workbook is excluded here because it is no longer a single-request operation: it
# fetches tables as a second call when asked to, so it has no build_request to inspect. Its
# path is covered by test_excel_analyze_workbook.py.
READ_OPERATIONS = [
    ("excel.read_workbook", {}),
    ("excel.read_worksheet", {"worksheet_id": "Sheet1"}),
    ("excel.read_table", {"table_id": "Table1"}),
    ("excel.read_range", {"worksheet_id": "Sheet1", "address": "A1:B2"}),
]
WRITE_OPERATIONS = [
    ("excel.append_rows", {"table_id": "Table1", "values": [[1]]}),
    ("excel.update_range", {"worksheet_id": "Sheet1", "address": "A1", "values": [[1]]}),
]
ALL_OPERATIONS = READ_OPERATIONS + WRITE_OPERATIONS


def build(operation: str, payload: dict):
    return _GRAPH_OPERATIONS[operation].build_request(payload)


@pytest.mark.parametrize(("operation", "extra"), ALL_OPERATIONS, ids=[o for o, _ in ALL_OPERATIONS])
def test_no_drive_id_addresses_the_callers_own_drive(operation, extra):
    request = build(operation, {"item_id": ITEM, **extra})

    assert request.path.startswith("/me/drive/items/"), operation
    assert "/drives//" not in request.path, f"{operation} emitted an empty drive segment"


@pytest.mark.parametrize(("operation", "extra"), ALL_OPERATIONS, ids=[o for o, _ in ALL_OPERATIONS])
def test_an_explicit_drive_id_is_still_honoured(operation, extra):
    request = build(operation, {"item_id": ITEM, "drive_id": DRIVE, **extra})

    assert request.path.startswith("/drives/"), operation
    assert "/me/drive" not in request.path


@pytest.mark.parametrize("blank", ["", None])
def test_a_blank_drive_id_is_treated_as_absent(blank):
    request = build("excel.read_workbook", {"item_id": ITEM, "drive_id": blank})

    assert request.path == f"/me/drive/items/{ITEM}/workbook"


def test_the_item_id_stays_one_path_segment():
    # The fallback must not become a way around segment quoting.
    request = build("excel.read_workbook", {"item_id": "../../me/drive/root"})

    segment = request.path.removeprefix("/me/drive/items/").removesuffix("/workbook")
    assert "/" not in segment
