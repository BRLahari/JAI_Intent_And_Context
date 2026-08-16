"""Drive operations must honour the ids they advertise, and address the right drive.

Four defects of one shape, found by sweeping every advertised request field against the
endpoint its builder targets:

* `list_folder` and `search_files` only used `folder_id` when `drive_id` came with it. For
  `search_files` that made the folder branch unreachable, since it does not even advertise
  `drive_id`. Both silently widened to the whole drive and returned 200, which is the
  wrong-answer-without-an-error shape rather than a failure.
* `remove_file` was the last drive builder with no `/me/drive` fallback, so deleting from
  your own OneDrive built `/drives/None/items/...` -- an opaque 400 on a destructive
  operation the user had already approved.
* `sharepoint.read_file` advertised `site_id` and read only `drive_id`, so a SharePoint item
  id was looked up in the caller's personal OneDrive. Item ids are drive-scoped, so that is a
  404 naming nothing.

The routing is now one shared helper, because these were four separate copies of the same
few lines and two of them were wrong in different ways.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import _GRAPH_OPERATIONS

DRIVE = "b!drive"
SITE = "contoso.sharepoint.com,site-guid"
FOLDER = "01FOLDER"
ITEM = "01ITEM"


def build(operation: str, payload: dict):
    return _GRAPH_OPERATIONS[operation].build_request(payload)


# --- folder scoping ---------------------------------------------------------------------


def test_list_folder_honours_folder_id_without_a_drive_id():
    request = build("onedrive.list_folder", {"folder_id": FOLDER})

    assert request.path == f"/me/drive/items/{FOLDER}/children"


def test_list_folder_without_a_folder_id_is_the_drive_root():
    assert build("onedrive.list_folder", {}).path == "/me/drive/root/children"


def test_search_scopes_to_a_folder_without_a_drive_id():
    # search_files does not advertise drive_id at all, so requiring it made the folder
    # branch unreachable through the published contract.
    request = build("onedrive.search_files", {"query": "budget", "folder_id": FOLDER})

    assert request.path == f"/me/drive/items/{FOLDER}/search(q='budget')"


def test_search_without_a_folder_covers_the_whole_drive():
    assert build("onedrive.search_files", {"query": "budget"}).path == "/me/drive/root/search(q='budget')"


# --- search term encoding ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("term", "encoded"),
    [
        ("quarterly plan", "quarterly%20plan"),
        ("Q3 budget review", "Q3%20budget%20review"),
        ("a+b", "a%2Bb"),
        ("100% done", "100%25%20done"),
    ],
)
def test_a_multi_word_search_reaches_graph_as_words(term, encoded):
    # The term sits in a path segment. quote_plus renders a space as "+", which a path never
    # decodes -- so a two-word search matched the literal token "quarterly+plan".
    request = build("onedrive.search_files", {"query": term})

    assert request.path == f"/me/drive/root/search(q='{encoded}')"
    assert "+" not in request.path.split("search(q='")[1] or encoded.count("%2B")


# --- delete fallback --------------------------------------------------------------------


def test_remove_file_defaults_to_the_callers_own_drive():
    request = build("onedrive.remove_file", {"item_id": ITEM})

    assert request.path == f"/me/drive/items/{ITEM}"
    assert "None" not in request.path


def test_remove_file_still_honours_an_explicit_drive():
    assert build("onedrive.remove_file", {"item_id": ITEM, "drive_id": DRIVE}).path.startswith("/drives/")


# --- sharepoint site routing -------------------------------------------------------------


def test_sharepoint_read_file_uses_the_site_drive():
    # list_sites -> search_documents -> read_file yields a site_id and an item_id, never a
    # drive_id, so this is the ordinary path rather than an edge case.
    request = build("sharepoint.read_file", {"site_id": SITE, "item_id": ITEM})

    assert request.path.startswith("/sites/")
    assert request.path.endswith(f"/drive/items/{ITEM}")
    assert "/me/drive" not in request.path


def test_an_explicit_drive_id_still_wins_over_a_site_id():
    request = build("sharepoint.read_file", {"site_id": SITE, "drive_id": DRIVE, "item_id": ITEM})

    assert request.path.startswith(f"/drives/{DRIVE.replace('!', '%21')}/")


def test_a_personal_read_with_neither_id_is_unchanged():
    assert build("onedrive.read_file", {"item_id": ITEM}).path == f"/me/drive/items/{ITEM}"


@pytest.mark.parametrize("operation", ["onedrive.list_folder", "onedrive.search_files", "onedrive.remove_file"])
def test_no_builder_emits_an_empty_or_none_segment(operation):
    payload = {"query": "x"} if operation == "onedrive.search_files" else {"item_id": ITEM}
    path = build(operation, payload).path

    assert "//" not in path.replace("://", "")
    assert "/None" not in path
