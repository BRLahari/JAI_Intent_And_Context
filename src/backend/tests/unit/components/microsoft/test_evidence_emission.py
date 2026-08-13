"""Microsoft reads must attribute their sources, and must attribute only their sources.

There was no coverage of evidence emission at all, which is how ``sharepoint.read_file``
came to emit nothing: single-record reads wrap the record under a key ("file", "message")
and the scan only looked for lists, so the operations a user most wants attributed were
silently the ones that attributed nothing.

The second concern here is the opposite of coverage: a mailbox read carries message
bodies and a file read carries base64 content, and neither may reach the Evidence panel.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.evidence import (
    EVIDENCE_ID_FIELDS,
    EVIDENCE_NAME_FIELDS,
    EVIDENCE_URL_FIELDS,
    emit_operation_evidence,
    evidence_items,
)

SOURCE_TYPES = {"outlook.read_email": "api", "outlook.search_emails": "api"}


@pytest.mark.parametrize(
    ("label", "data", "expected"),
    [
        ("single record under 'file'", {"file": {"id": "f1", "name": "Spec.docx"}, "content": "QkFTRTY0"}, 1),
        ("single record under 'message'", {"message": {"id": "m1", "subject": "Hello"}}, 1),
        ("list of records", {"messages": [{"id": "m1", "subject": "A"}, {"id": "m2", "subject": "B"}]}, 2),
        ("bare record", {"id": "x1", "name": "thing"}, 1),
        ("nothing identifiable", {"text": "lorem", "slides": [{"index": 0}]}, 1),
        ("not a mapping", ["nope"], 0),
        ("empty", {}, 0),
    ],
)
def test_records_are_found_in_every_envelope_shape(label, data, expected):
    assert len(evidence_items(data)) == expected, label


def test_single_record_envelope_never_yields_the_content_sibling():
    # The base64 payload lives beside the record; unwrapping by key must not hand it on.
    items = evidence_items({"file": {"id": "f1", "name": "a.txt"}, "content": "QkFTRTY0"})

    assert items == [{"id": "f1", "name": "a.txt"}]
    assert "QkFTRTY0" not in str(items)


def test_no_content_field_is_readable_as_a_name_id_or_url():
    content_fields = {"body", "bodyPreview", "content", "contentBytes", "text", "uniqueBody"}
    exposed = set(EVIDENCE_NAME_FIELDS) | set(EVIDENCE_ID_FIELDS) | set(EVIDENCE_URL_FIELDS)

    assert content_fields & exposed == set()


class _Recorder:
    def __init__(self):
        self.calls = []

    async def __call__(self, *, source_type, name, metadata):
        self.calls.append({"source_type": source_type, "name": name, "metadata": metadata})


@pytest.fixture
def recorder(monkeypatch):
    rec = _Recorder()
    monkeypatch.setattr("lfx.components.microsoft._shared.evidence.emit_evidence_source", rec)
    return rec


async def test_successful_read_emits_with_allowlisted_metadata_only(recorder):
    payload = {
        "ok": True,
        "data": {"message": {"id": "m1", "subject": "Q3 plan", "webLink": "https://outlook/x", "body": "SECRET"}},
    }

    await emit_operation_evidence(payload, "outlook.read_email", SOURCE_TYPES)

    assert len(recorder.calls) == 1
    call = recorder.calls[0]
    assert call["source_type"] == "api"
    assert call["name"] == "Q3 plan"
    assert call["metadata"] == {"toolName": "outlook.read_email", "sourceId": "m1", "url": "https://outlook/x"}
    assert "SECRET" not in str(call)


async def test_failed_operation_emits_nothing(recorder):
    await emit_operation_evidence({"ok": False, "data": {"message": {"id": "m1"}}}, "outlook.read_email", SOURCE_TYPES)

    assert recorder.calls == []


async def test_operation_outside_the_map_emits_nothing(recorder):
    # This is how writes are excluded: absence from the map is the allowlist.
    await emit_operation_evidence({"ok": True, "data": {"message": {"id": "m1"}}}, "outlook.send_draft", SOURCE_TYPES)

    assert recorder.calls == []


async def test_unidentifiable_records_are_skipped(recorder):
    # extract_text returns per-slide entries that are not sources; emitting them would
    # fill the panel with blank rows that look like data.
    payload = {"ok": True, "data": {"slides": [{"index": 0}, {"index": 1}]}}

    await emit_operation_evidence(payload, "outlook.search_emails", SOURCE_TYPES)

    assert recorder.calls == []


async def test_emission_is_capped(recorder):
    payload = {"ok": True, "data": {"messages": [{"id": f"m{i}", "subject": f"s{i}"} for i in range(50)]}}

    await emit_operation_evidence(payload, "outlook.search_emails", SOURCE_TYPES)

    assert len(recorder.calls) == 10


@pytest.mark.parametrize(
    ("module", "expected_operations"),
    [
        ("outlook_mail.outlook_mail", {"outlook.search_emails", "outlook.read_email", "outlook.read_email_thread"}),
        ("onedrive.onedrive", {"onedrive.list_folder", "onedrive.search_files", "onedrive.read_file"}),
        (
            "sharepoint.sharepoint",
            {
                "sharepoint.list_sites",
                "sharepoint.list_drives",
                "sharepoint.list_items",
                "sharepoint.search_documents",
                "sharepoint.read_file",
            },
        ),
        # find_free_busy and suggest_meeting_times are reads but return computed availability
        # windows rather than records, so there is nothing to attribute.
        ("calendar.calendar", {"calendar.list_events", "calendar.get_event"}),
        (
            "excel.excel",
            {
                "excel.read_workbook",
                "excel.read_worksheet",
                "excel.read_table",
                "excel.read_range",
                "excel.analyze_workbook",
            },
        ),
        ("planner.planner", {"planner.list_plans", "planner.list_buckets", "planner.list_tasks"}),
        ("teams.teams", {"teams.list_teams", "teams.list_channels", "teams.list_chats"}),
        ("todo.todo", {"todo.list_task_lists", "todo.list_tasks"}),
    ],
)
def test_components_declare_reads_only(module, expected_operations):
    import importlib

    mod = importlib.import_module(f"lfx.components.microsoft.{module}")
    mapping = mod._EVIDENCE_SOURCE_TYPES

    assert set(mapping) == expected_operations
    # Every declared source type must be one the backend supports; an unrecognised type
    # is coerced to "unknown" and renders as a redacted row.
    assert set(mapping.values()) <= {"api", "document"}


def test_no_write_operation_is_ever_declared_as_evidence():
    import importlib

    write_markers = (
        "send",
        "reply",
        "create",
        "update",
        "delete",
        "remove",
        "upload",
        "archive",
        "replace",
        "add_",
        "append",
        "assign",
        "complete",
        "cancel",
    )
    for module in (
        "outlook_mail.outlook_mail",
        "onedrive.onedrive",
        "sharepoint.sharepoint",
        "powerpoint.powerpoint",
        "calendar.calendar",
        "excel.excel",
        "planner.planner",
        "teams.teams",
        "todo.todo",
    ):
        mod = importlib.import_module(f"lfx.components.microsoft.{module}")
        for operation in getattr(mod, "_EVIDENCE_SOURCE_TYPES", {}):
            verb = operation.split(".", 1)[1]
            assert not verb.startswith(write_markers), f"{operation} is a write and must not emit evidence"
