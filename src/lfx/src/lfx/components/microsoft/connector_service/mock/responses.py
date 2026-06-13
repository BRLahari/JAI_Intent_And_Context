"""Semantic deterministic mock responses for Microsoft connector operations.

The builders in this module keep top-level response keys aligned to each
``OperationSpec.response_fields`` entry while returning application-shaped nested
objects for Phase 1/2/3 Microsoft operations.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
    from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec

_FIXED_TIMESTAMP = "2025-01-15T12:00:00Z"
_FIXED_END_TIMESTAMP = "2025-01-15T13:00:00Z"
_SECRET_NAME_FRAGMENTS = ("token", "secret", "password", "authorization", "api_key", "client_secret")


def build_mock_response(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    """Build a deterministic semantic mock response for a registered operation."""
    response = _operation_overrides(operation_spec, invoke_request)
    if response is None:
        response = {
            field: _value_for_field(field, operation_spec, invoke_request) for field in operation_spec.response_fields
        }
    return {field: _sanitize(response[field]) for field in operation_spec.response_fields}


def _operation_overrides(
    operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest
) -> dict[str, Any] | None:
    operation = operation_spec.operation
    payload = _safe_payload(invoke_request)

    if operation == "outlook.search_emails":
        return {"messages": [_message(operation_spec, invoke_request)], "next_link": None}
    if operation == "outlook.read_email":
        return {"message": _message(operation_spec, invoke_request)}
    if operation == "outlook.read_email_thread":
        return {"messages": [_message(operation_spec, invoke_request)]}
    if operation in {"outlook.create_draft", "outlook.update_draft"}:
        draft_id = _id("draft", operation_spec, invoke_request, "draft_id")
        message = _message(operation_spec, invoke_request) | {"message_id": draft_id, "is_draft": True}
        return {"draft_id": draft_id, "message": message}
    if operation in {"outlook.send_draft", "outlook.reply_email"}:
        return {"message_id": _id("message", operation_spec, invoke_request, "message_id", "draft_id"), "sent": True}
    if operation == "outlook.archive_email":
        return {"message_id": _id("message", operation_spec, invoke_request, "message_id"), "archived": True}

    if operation == "calendar.list_events":
        return {"events": [_event(operation_spec, invoke_request)], "next_link": None}
    if operation in {"calendar.get_event", "calendar.create_event", "calendar.update_event"}:
        return {"event": _event(operation_spec, invoke_request)}
    if operation == "calendar.find_free_busy":
        return {"availability": [_availability(operation_spec, invoke_request)]}
    if operation == "calendar.suggest_meeting_times":
        return {"suggestions": [_meeting_suggestion(operation_spec, invoke_request)]}

    if operation in {"todo.create_task", "todo.update_task", "todo.complete_task"}:
        status = "completed" if operation == "todo.complete_task" else _str(payload.get("status"), "notStarted")
        return {"task": _task(operation_spec, invoke_request, status=status)}

    if operation == "onedrive.search_files":
        return {"files": [_drive_file(operation_spec, invoke_request)]}
    if operation == "onedrive.index_folder_for_rag":
        return {
            "indexed_files": [_drive_file(operation_spec, invoke_request)],
            "index_id": _id("index", operation_spec, invoke_request, "folder_id"),
        }

    if operation == "powerpoint.search_presentations":
        return {"presentations": [_presentation(operation_spec, invoke_request)]}
    if operation in {
        "powerpoint.get_presentation_metadata",
        "powerpoint.upload_presentation",
        "powerpoint.replace_presentation",
    }:
        return {"presentation": _presentation(operation_spec, invoke_request)}
    if operation == "powerpoint.download_presentation":
        return {
            "presentation": _presentation(operation_spec, invoke_request),
            "content": "mock-powerpoint-content",
        }
    if operation == "powerpoint.extract_text":
        slide = _presentation_slide(operation_spec, invoke_request)
        return {"text": slide["text"], "slides": [slide]}
    if operation in {"powerpoint.create_from_template", "powerpoint.add_slide", "powerpoint.update_slide"}:
        return {
            "presentation": _presentation(operation_spec, invoke_request, modified=True),
            "slides_modified": 1,
            "warnings": [],
        }

    if operation == "powerbi.refresh_dataset":
        return {"refresh_id": _id("refresh", operation_spec, invoke_request, "dataset_id"), "status": "requested"}

    if operation == "fabric.run_pipeline":
        return {
            "operation_id": _id("fabric-operation", operation_spec, invoke_request, "pipeline_id"),
            "status": "running",
        }

    if operation == "dataverse.update_record":
        return {"record": _dataverse_record(operation_spec, invoke_request, updated=True)}

    return None


def _value_for_field(field: str, operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> Any:
    if field in {"deleted", "removed", "cancelled", "sent", "archived", "ok"}:
        return True
    if field in {"next_link"}:
        return None
    if field == "message_id":
        return _id("message", operation_spec, invoke_request, "message_id", "draft_id")
    if field == "draft_id":
        return _id("draft", operation_spec, invoke_request, "draft_id")
    if field == "refresh_id":
        return _id("refresh", operation_spec, invoke_request, "dataset_id")
    if field == "export_id":
        return _id("export", operation_spec, invoke_request)
    if field == "operation_id":
        return _id("fabric-operation", operation_spec, invoke_request, "operation_id", "pipeline_id")
    if field == "index_id":
        return _id("index", operation_spec, invoke_request, "folder_id")
    if field.endswith("_id"):
        return _id(field.removesuffix("_id"), operation_spec, invoke_request, field)
    if field == "status":
        return _status_for_operation(operation_spec.operation)
    if field == "row_count":
        return _row_count(invoke_request)
    if field == "content":
        return f"Mock content for {operation_spec.operation}."
    if field == "download_url":
        return f"https://example.invalid/download/{_id('file', operation_spec, invoke_request, 'item_id')}"
    if field == "metadata":
        return _drive_file(operation_spec, invoke_request)
    if field == "values":
        return [["Mock value"]]
    if field == "results":
        return {"rows": [{"value": "Mock result"}], "row_count": 1}
    if field == "checks":
        return [{"name": "mock_connection", "ok": True}]
    if field == "confirmation":
        return {"required": True, "validated": True}
    if field == "error":
        return {"code": "MOCK_ERROR", "message": "Mock normalized error."}
    if field == "result":
        return {"ok": True, "operation": _str(_safe_payload(invoke_request).get("operation"), operation_spec.operation)}
    if field == "availability":
        return [_availability(operation_spec, invoke_request)]
    if field == "suggestions":
        return [_meeting_suggestion(operation_spec, invoke_request)]
    if field == "message":
        return _message(operation_spec, invoke_request)
    if field == "messages":
        return [_message(operation_spec, invoke_request)]
    if field == "event":
        return _event(operation_spec, invoke_request)
    if field == "events":
        return [_event(operation_spec, invoke_request)]
    if field in {"file", "folder"}:
        return _drive_file(operation_spec, invoke_request, folder=field == "folder")
    if field == "files":
        return [_drive_file(operation_spec, invoke_request)]
    if field == "indexed_files":
        return [_drive_file(operation_spec, invoke_request)]
    if field == "presentations":
        return [_presentation(operation_spec, invoke_request)]
    if field == "presentation":
        return _presentation(operation_spec, invoke_request)
    if field == "slides":
        return [_presentation_slide(operation_spec, invoke_request)]
    if field == "slides_modified":
        return 1
    if field == "warnings":
        return []
    if field == "text":
        return _presentation_slide(operation_spec, invoke_request)["text"]
    if field == "sites":
        return [_site(operation_spec, invoke_request)]
    if field == "drives":
        return [_drive(operation_spec, invoke_request)]
    if field == "documents":
        return [_drive_file(operation_spec, invoke_request)]
    if field == "items":
        return [_item(operation_spec, invoke_request)]
    if field == "item":
        return _item(operation_spec, invoke_request)
    if field == "teams":
        return [_team(operation_spec, invoke_request)]
    if field == "channels":
        return [_channel(operation_spec, invoke_request)]
    if field == "chats":
        return [_chat(operation_spec, invoke_request)]
    if field == "workbook":
        return _workbook(operation_spec, invoke_request)
    if field == "worksheet":
        return _worksheet(operation_spec, invoke_request)
    if field == "table":
        return _excel_table(operation_spec, invoke_request)
    if field == "rows":
        return [_excel_row(operation_spec, invoke_request)]
    if field == "range":
        return _excel_range(operation_spec, invoke_request)
    if field == "updated_range":
        return _excel_range(operation_spec, invoke_request)
    if field == "analysis":
        return {"summary": "Mock workbook analysis", "tables": [_excel_table(operation_spec, invoke_request)]}
    if field == "task_lists":
        return [_task_list(operation_spec, invoke_request)]
    if field == "tasks":
        return [_task(operation_spec, invoke_request)]
    if field == "task":
        return _task(operation_spec, invoke_request)
    if field == "plans":
        return [_plan(operation_spec, invoke_request)]
    if field == "buckets":
        return [_bucket(operation_spec, invoke_request)]
    if field == "records":
        return [_dataverse_record(operation_spec, invoke_request)]
    if field == "record":
        return _dataverse_record(operation_spec, invoke_request)
    if field == "account_summary":
        return _account_summary(operation_spec, invoke_request)
    if field in {"lead", "opportunity", "case", "activity"}:
        return _dynamics_object(field, operation_spec, invoke_request)
    if field == "businesses":
        return [_business(operation_spec, invoke_request)]
    if field == "services":
        return [_booking_service(operation_spec, invoke_request)]
    if field == "staff":
        return [_staff_member(operation_spec, invoke_request)]
    if field == "appointment":
        return _appointment(operation_spec, invoke_request)
    if field == "workspaces":
        return [_workspace(operation_spec, invoke_request)]
    if field == "reports":
        return [_report(operation_spec, invoke_request)]
    if field == "datasets":
        return [_dataset(operation_spec, invoke_request)]
    if field == "report":
        return _report(operation_spec, invoke_request)
    if field == "definition":
        return {"format": "json", "parts": [{"path": "definition.json", "payload": {"mock": True}}]}
    return f"mock-{field}-{_digest(operation_spec, invoke_request)}"


def _message(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    payload = _safe_payload(invoke_request)
    message_id = _id("message", operation_spec, invoke_request, "message_id", "draft_id")
    return {
        "message_id": message_id,
        "subject": _str(payload.get("subject"), "Mock message"),
        "from": {"email": "sender@example.invalid", "name": "Mock Sender"},
        "received_at": _FIXED_TIMESTAMP,
        "body_preview": _str(payload.get("body"), "Deterministic mock message body."),
    }


def _event(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    payload = _safe_payload(invoke_request)
    return {
        "event_id": _id("event", operation_spec, invoke_request, "event_id"),
        "subject": _str(payload.get("subject"), "Mock event"),
        "start": _str(payload.get("start"), _FIXED_TIMESTAMP),
        "end": _str(payload.get("end"), _FIXED_END_TIMESTAMP),
        "location": _str(payload.get("location"), "Mock location"),
    }


def _availability(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    del operation_spec
    return {
        "attendee": "attendee@example.invalid",
        "start": _str(_safe_payload(invoke_request).get("start"), _FIXED_TIMESTAMP),
        "end": _str(_safe_payload(invoke_request).get("end"), _FIXED_END_TIMESTAMP),
        "status": "free",
    }


def _meeting_suggestion(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {
        "suggestion_id": _id("suggestion", operation_spec, invoke_request),
        "start": _str(_safe_payload(invoke_request).get("start"), _FIXED_TIMESTAMP),
        "end": _str(_safe_payload(invoke_request).get("end"), _FIXED_END_TIMESTAMP),
        "confidence": 100,
    }


def _site(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    site_id = _id("site", operation_spec, invoke_request, "site_id")
    return {"site_id": site_id, "name": "Mock SharePoint site", "web_url": f"https://example.invalid/sites/{site_id}"}


def _drive(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    drive_id = _id("drive", operation_spec, invoke_request, "drive_id")
    return {"drive_id": drive_id, "name": "Mock drive", "web_url": f"https://example.invalid/drives/{drive_id}"}


def _drive_file(
    operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest, *, folder: bool = False
) -> dict[str, Any]:
    payload = _safe_payload(invoke_request)
    drive_id = _id("drive", operation_spec, invoke_request, "drive_id")
    item_id = _id("item", operation_spec, invoke_request, "item_id", "folder_id")
    default_name = "mock-folder" if folder else "mock-file.txt"
    return {
        "site_id": _str(payload.get("site_id"), _id("site", operation_spec, invoke_request, "site_id")),
        "drive_id": drive_id,
        "item_id": item_id,
        "name": _str(payload.get("name"), default_name),
        "web_url": f"https://example.invalid/{'folder' if folder else 'mock-file'}",
        "last_modified": _FIXED_TIMESTAMP,
        "last_modified_at": _FIXED_TIMESTAMP,
    }


def _presentation(
    operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest, *, modified: bool = False
) -> dict[str, Any]:
    payload = _safe_payload(invoke_request)
    item_id = _id("presentation", operation_spec, invoke_request, "item_id")
    name = _str(payload.get("file_name") or payload.get("name"), "Mock presentation.pptx")
    if modified and not name.lower().endswith((".pptx", ".ppt")):
        name = f"{name}.pptx"
    return {
        "drive_id": _id("drive", operation_spec, invoke_request, "drive_id"),
        "item_id": item_id,
        "name": name,
        "web_url": f"https://example.invalid/presentations/{item_id}",
        "last_modified": _FIXED_TIMESTAMP,
        "slide_count": 1,
    }


def _presentation_slide(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    slide_id = _id("slide", operation_spec, invoke_request, "slide_id")
    return {
        "slide_id": slide_id,
        "index": 1,
        "text": "Mock PowerPoint slide text.",
        "images": [],
        "tables": [],
    }


def _item(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    payload = _safe_payload(invoke_request)
    item_id = _id("item", operation_spec, invoke_request, "item_id")
    return {
        "item_id": item_id,
        "name": _str(payload.get("name"), "Mock item"),
        "type": _str(payload.get("type"), "Mock.Item"),
        "web_url": f"https://example.invalid/items/{item_id}",
    }


def _team(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"team_id": _id("team", operation_spec, invoke_request, "team_id"), "display_name": "Mock team"}


def _channel(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"channel_id": _id("channel", operation_spec, invoke_request, "channel_id"), "display_name": "Mock channel"}


def _chat(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"chat_id": _id("chat", operation_spec, invoke_request, "chat_id"), "topic": "Mock chat"}


def _workbook(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"workbook_id": _id("workbook", operation_spec, invoke_request, "item_id"), "name": "Mock workbook.xlsx"}


def _worksheet(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"worksheet_id": _id("worksheet", operation_spec, invoke_request, "worksheet_id"), "name": "Mock worksheet"}


def _excel_table(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"table_id": _id("table", operation_spec, invoke_request, "table_id"), "name": "Mock table"}


def _excel_row(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"row_id": _id("row", operation_spec, invoke_request), "values": ["Mock value"]}


def _excel_range(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {
        "worksheet_id": _id("worksheet", operation_spec, invoke_request, "worksheet_id"),
        "address": _str(_safe_payload(invoke_request).get("address"), "A1:B1"),
        "values": [["Mock value"]],
    }


def _task_list(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {
        "list_id": _id("task-list", operation_spec, invoke_request, "task_list_id"),
        "display_name": "Mock task list",
    }


def _task(
    operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest, *, status: str = "notStarted"
) -> dict[str, Any]:
    payload = _safe_payload(invoke_request)
    return {
        "task_id": _id("task", operation_spec, invoke_request, "task_id"),
        "list_id": _id("task-list", operation_spec, invoke_request, "task_list_id"),
        "title": _str(payload.get("title"), "Mock task"),
        "status": status,
    }


def _plan(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"plan_id": _id("plan", operation_spec, invoke_request, "plan_id"), "title": "Mock plan"}


def _bucket(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"bucket_id": _id("bucket", operation_spec, invoke_request, "bucket_id"), "name": "Mock bucket"}


def _dataverse_record(
    operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest, *, updated: bool = False
) -> dict[str, Any]:
    payload = _safe_payload(invoke_request)
    values = payload.get("values") if isinstance(payload.get("values"), Mapping) else {}
    return {
        "table": _str(payload.get("table"), "mock_table"),
        "record_id": _id("record", operation_spec, invoke_request, "record_id"),
        "updated": updated,
        "changed_fields": sorted(str(key) for key in values) if values else [],
    }


def _account_summary(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"account_id": _id("account", operation_spec, invoke_request, "account_id"), "name": "Mock account"}


def _dynamics_object(
    field: str, operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest
) -> dict[str, Any]:
    payload = _safe_payload(invoke_request)
    object_id = _id(field, operation_spec, invoke_request, f"{field}_id")
    return {f"{field}_id": object_id, "title": _str(payload.get("title") or payload.get("subject"), f"Mock {field}")}


def _business(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {
        "business_id": _id("business", operation_spec, invoke_request, "business_id"),
        "display_name": "Mock business",
    }


def _booking_service(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"service_id": _id("service", operation_spec, invoke_request, "service_id"), "display_name": "Mock service"}


def _staff_member(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"staff_id": _id("staff", operation_spec, invoke_request), "display_name": "Mock staff member"}


def _appointment(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    payload = _safe_payload(invoke_request)
    return {
        "appointment_id": _id("appointment", operation_spec, invoke_request, "appointment_id"),
        "business_id": _id("business", operation_spec, invoke_request, "business_id"),
        "start": _str(payload.get("start"), _FIXED_TIMESTAMP),
        "end": _str(payload.get("end"), _FIXED_END_TIMESTAMP),
        "status": "confirmed",
    }


def _workspace(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"workspace_id": _id("workspace", operation_spec, invoke_request, "workspace_id"), "name": "Mock workspace"}


def _report(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"report_id": _id("report", operation_spec, invoke_request, "report_id"), "name": "Mock report"}


def _dataset(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    return {"dataset_id": _id("dataset", operation_spec, invoke_request, "dataset_id"), "name": "Mock dataset"}


def _row_count(invoke_request: MicrosoftInvokeRequest) -> int:
    values = _safe_payload(invoke_request).get("values")
    return len(values) if isinstance(values, list) else 1


def _status_for_operation(operation: str) -> str:
    if operation == "fabric.run_pipeline":
        return "running"
    if operation == "powerbi.refresh_dataset":
        return "requested"
    return "succeeded"


def _id(
    prefix: str,
    operation_spec: OperationSpec,
    invoke_request: MicrosoftInvokeRequest,
    *preferred_payload_fields: str,
) -> str:
    payload = _safe_payload(invoke_request)
    for field in preferred_payload_fields:
        value = payload.get(field)
        if value not in (None, ""):
            return f"mock-{prefix}-{_hash_text(f'{operation_spec.operation}:{field}:{value}')}"
    return f"mock-{prefix}-{_digest(operation_spec, invoke_request)}"


def _digest(operation_spec: OperationSpec, invoke_request: MicrosoftInvokeRequest) -> str:
    payload = {
        "operation": operation_spec.operation,
        "params": _safe_mapping(invoke_request.params),
        "body": _safe_mapping(invoke_request.body),
    }
    return _hash_text(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str))


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:12]


def _safe_payload(invoke_request: MicrosoftInvokeRequest) -> dict[str, Any]:
    payload = dict(_safe_mapping(invoke_request.params))
    payload.update(_safe_mapping(invoke_request.body))
    return payload


def _safe_mapping(value: Mapping[str, Any] | None) -> dict[str, Any]:
    if not value:
        return {}
    return {str(key): val for key, val in value.items() if not _is_secret_name(str(key))}


def _sanitize(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _sanitize(val) for key, val in value.items() if not _is_secret_name(str(key))}
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    return value


def _is_secret_name(name: str) -> bool:
    normalized = name.lower().replace("-", "_")
    return any(fragment in normalized for fragment in _SECRET_NAME_FRAGMENTS)


def _str(value: Any, default: str) -> str:
    if value in (None, ""):
        return default
    if isinstance(value, str):
        return value
    return str(value)
