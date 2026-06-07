"""Microsoft connector operation registry.

Operation names are stable public contracts for components and downstream service adapters. New
operations must be appended; existing names, scopes, and field names must not be repurposed.
"""

import re

from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
from lfx.components.microsoft._shared.errors import INVALID_INPUT, OPERATION_NOT_IMPLEMENTED, MicrosoftConnectorError
from lfx.components.microsoft._shared.operation_phase import OperationPhase
from lfx.components.microsoft._shared.permissions import validate_required_scopes
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec


def _spec(
    operation: str,
    display_name: str,
    service: ServiceName,
    api_family: ApiFamily,
    risk_level: RiskLevel,
    required_scopes: tuple[str, ...],
    description: str,
    *,
    phase: OperationPhase | None = None,
    supports_mock: bool = True,
    requires_confirmation: bool = False,
    request_fields: tuple[str, ...] = (),
    response_fields: tuple[str, ...] = (),
) -> OperationSpec:
    return OperationSpec(
        operation=operation,
        application=_application_value(display_name),
        display_name=display_name,
        service=service,
        api_family=api_family,
        risk_level=risk_level,
        phase=phase or _operation_phase_for_service(service),
        required_scopes=required_scopes,
        description=description,
        supports_mock=supports_mock,
        requires_confirmation=requires_confirmation,
        request_fields=request_fields,
        response_fields=response_fields,
    )


def _application_value(display_name: str) -> str:
    """Convert a human-readable application label into its stable machine value."""
    value = re.sub(r"[^a-zA-Z0-9]+", "_", display_name).strip("_").lower()
    return value or "microsoft_application"

def _operation_phase_for_service(service: ServiceName) -> OperationPhase:
    """Return the rollout phase associated with a Microsoft service family."""
    if service == ServiceName.GRAPH:
        return OperationPhase.PHASE_1
    if service in {ServiceName.POWERBI, ServiceName.FABRIC}:
        return OperationPhase.PHASE_2
    if service == ServiceName.DATAVERSE:
        return OperationPhase.PHASE_3
    msg = f"Unsupported Microsoft service for operation phase: {service}"
    raise ValueError(msg)


OPERATION_SPECS: tuple[OperationSpec, ...] = (
    _spec(
        "graph.me.get",
        "Microsoft Graph",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.READ,
        ("User.Read",),
        "Read the signed-in user's profile.",
        request_fields=(),
        response_fields=("id", "displayName", "mail", "userPrincipalName"),
    ),
    _spec(
        "graph.users.list",
        "Microsoft Graph",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.READ,
        ("User.Read.All",),
        "List users in the tenant.",
        request_fields=("top", "filter", "select"),
        response_fields=("users",),
    ),
    _spec(
        "graph.mail.messages.list",
        "Outlook Mail",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.READ,
        ("Mail.Read",),
        "List mail messages for the connected mailbox.",
        request_fields=("folder_id", "top", "filter", "select"),
        response_fields=("messages",),
    ),
    _spec(
        "graph.mail.messages.get",
        "Outlook Mail",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.READ,
        ("Mail.Read",),
        "Read one mail message by id.",
        request_fields=("message_id",),
        response_fields=("message",),
    ),
    _spec(
        "graph.mail.send",
        "Outlook Mail",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.WRITE_HIGH,
        ("Mail.Send",),
        "Send an email message.",
        requires_confirmation=True,
        request_fields=("to", "subject", "body", "cc", "bcc", "attachments"),
        response_fields=("message_id",),
    ),
    _spec(
        "graph.calendar.events.list",
        "Outlook Calendar",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.READ,
        ("Calendars.Read",),
        "List calendar events.",
        request_fields=("calendar_id", "start", "end", "top"),
        response_fields=("events",),
    ),
    _spec(
        "graph.calendar.events.create",
        "Outlook Calendar",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.WRITE_HIGH,
        ("Calendars.ReadWrite",),
        "Create a calendar event.",
        requires_confirmation=True,
        request_fields=("calendar_id", "subject", "start", "end", "attendees", "body"),
        response_fields=("event",),
    ),
    _spec(
        "graph.calendar.events.update",
        "Outlook Calendar",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.WRITE_LOW,
        ("Calendars.ReadWrite",),
        "Update a calendar event.",
        request_fields=("event_id", "changes"),
        response_fields=("event",),
    ),
    _spec(
        "graph.calendar.events.delete",
        "Outlook Calendar",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.DESTRUCTIVE,
        ("Calendars.ReadWrite",),
        "Delete a calendar event.",
        requires_confirmation=True,
        request_fields=("event_id",),
        response_fields=("deleted",),
    ),
    _spec(
        "graph.drive.files.list",
        "OneDrive",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.READ,
        ("Files.Read.All",),
        "List drive files.",
        request_fields=("drive_id", "folder_id", "top"),
        response_fields=("files",),
    ),
    _spec(
        "graph.drive.files.download",
        "OneDrive",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.READ,
        ("Files.Read.All",),
        "Download a drive file.",
        request_fields=("drive_id", "file_id"),
        response_fields=("content", "metadata"),
    ),
    _spec(
        "graph.drive.files.upload",
        "OneDrive",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.WRITE_LOW,
        ("Files.ReadWrite.All",),
        "Upload a drive file.",
        request_fields=("drive_id", "folder_id", "name", "content"),
        response_fields=("file",),
    ),
    _spec(
        "graph.drive.files.delete",
        "OneDrive",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.DESTRUCTIVE,
        ("Files.ReadWrite.All",),
        "Delete a drive file.",
        requires_confirmation=True,
        request_fields=("drive_id", "file_id"),
        response_fields=("deleted",),
    ),
    _spec(
        "graph.teams.messages.list",
        "Microsoft Teams",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.READ,
        ("ChannelMessage.Read.All",),
        "List Teams channel messages.",
        request_fields=("team_id", "channel_id", "top"),
        response_fields=("messages",),
    ),
    _spec(
        "graph.teams.messages.send",
        "Microsoft Teams",
        ServiceName.GRAPH,
        ApiFamily.MICROSOFT_GRAPH,
        RiskLevel.WRITE_HIGH,
        ("ChannelMessage.Send",),
        "Send a Teams channel message.",
        requires_confirmation=True,
        request_fields=("team_id", "channel_id", "body"),
        response_fields=("message",),
    ),
    _spec(
        "powerbi.workspaces.list",
        "Power BI",
        ServiceName.POWERBI,
        ApiFamily.POWERBI_REST,
        RiskLevel.READ,
        ("Workspace.Read.All",),
        "List Power BI workspaces.",
        response_fields=("workspaces",),
    ),
    _spec(
        "powerbi.reports.list",
        "Power BI",
        ServiceName.POWERBI,
        ApiFamily.POWERBI_REST,
        RiskLevel.READ,
        ("Report.Read.All",),
        "List Power BI reports.",
        request_fields=("workspace_id",),
        response_fields=("reports",),
    ),
    _spec(
        "powerbi.datasets.list",
        "Power BI",
        ServiceName.POWERBI,
        ApiFamily.POWERBI_REST,
        RiskLevel.READ,
        ("Dataset.Read.All",),
        "List Power BI semantic models/datasets.",
        request_fields=("workspace_id",),
        response_fields=("datasets",),
    ),
    _spec(
        "powerbi.datasets.refresh",
        "Power BI",
        ServiceName.POWERBI,
        ApiFamily.POWERBI_REST,
        RiskLevel.WRITE_HIGH,
        ("Dataset.ReadWrite.All",),
        "Trigger a Power BI dataset refresh.",
        requires_confirmation=True,
        request_fields=("workspace_id", "dataset_id", "notify_option"),
        response_fields=("refresh_id",),
    ),
    _spec(
        "powerbi.reports.export",
        "Power BI",
        ServiceName.POWERBI,
        ApiFamily.POWERBI_REST,
        RiskLevel.READ,
        ("Report.Read.All",),
        "Export a Power BI report.",
        request_fields=("workspace_id", "report_id", "format"),
        response_fields=("export_id", "status"),
    ),
    _spec(
        "fabric.workspaces.list",
        "Microsoft Fabric",
        ServiceName.FABRIC,
        ApiFamily.FABRIC_REST,
        RiskLevel.READ,
        ("Fabric.Read.All",),
        "List Fabric workspaces.",
        response_fields=("workspaces",),
    ),
    _spec(
        "fabric.items.list",
        "Microsoft Fabric",
        ServiceName.FABRIC,
        ApiFamily.FABRIC_REST,
        RiskLevel.READ,
        ("Fabric.Read.All",),
        "List Fabric items in a workspace.",
        request_fields=("workspace_id", "type"),
        response_fields=("items",),
    ),
    _spec(
        "fabric.items.create",
        "Microsoft Fabric",
        ServiceName.FABRIC,
        ApiFamily.FABRIC_REST,
        RiskLevel.WRITE_LOW,
        ("Fabric.ReadWrite.All",),
        "Create a Fabric item.",
        request_fields=("workspace_id", "type", "display_name", "definition"),
        response_fields=("item",),
    ),
    _spec(
        "fabric.items.delete",
        "Microsoft Fabric",
        ServiceName.FABRIC,
        ApiFamily.FABRIC_REST,
        RiskLevel.DESTRUCTIVE,
        ("Fabric.ReadWrite.All",),
        "Delete a Fabric item.",
        requires_confirmation=True,
        request_fields=("workspace_id", "item_id"),
        response_fields=("deleted",),
    ),
    _spec(
        "dataverse.tables.list",
        "Dataverse",
        ServiceName.DATAVERSE,
        ApiFamily.DATAVERSE_WEB_API,
        RiskLevel.READ,
        ("user_impersonation",),
        "List Dataverse tables.",
        response_fields=("tables",),
    ),
    _spec(
        "dataverse.rows.list",
        "Dataverse",
        ServiceName.DATAVERSE,
        ApiFamily.DATAVERSE_WEB_API,
        RiskLevel.READ,
        ("user_impersonation",),
        "List Dataverse rows for a table.",
        request_fields=("table", "select", "filter", "top"),
        response_fields=("rows",),
    ),
    _spec(
        "dataverse.rows.get",
        "Dataverse",
        ServiceName.DATAVERSE,
        ApiFamily.DATAVERSE_WEB_API,
        RiskLevel.READ,
        ("user_impersonation",),
        "Read a Dataverse row by id.",
        request_fields=("table", "row_id", "select"),
        response_fields=("row",),
    ),
    _spec(
        "dataverse.rows.create",
        "Dataverse",
        ServiceName.DATAVERSE,
        ApiFamily.DATAVERSE_WEB_API,
        RiskLevel.WRITE_LOW,
        ("user_impersonation",),
        "Create a Dataverse row.",
        request_fields=("table", "values"),
        response_fields=("row",),
    ),
    _spec(
        "dataverse.rows.update",
        "Dataverse",
        ServiceName.DATAVERSE,
        ApiFamily.DATAVERSE_WEB_API,
        RiskLevel.WRITE_HIGH,
        ("user_impersonation",),
        "Update a Dataverse row.",
        requires_confirmation=True,
        request_fields=("table", "row_id", "values"),
        response_fields=("row",),
    ),
    _spec(
        "dataverse.rows.delete",
        "Dataverse",
        ServiceName.DATAVERSE,
        ApiFamily.DATAVERSE_WEB_API,
        RiskLevel.DESTRUCTIVE,
        ("user_impersonation",),
        "Delete a Dataverse row.",
        requires_confirmation=True,
        request_fields=("table", "row_id"),
        response_fields=("deleted",),
    ),
)

_OPERATION_BY_NAME = {spec.operation: spec for spec in OPERATION_SPECS}

if len(_OPERATION_BY_NAME) != len(OPERATION_SPECS):
    msg = "Microsoft connector operation names must be unique"
    raise ValueError(msg)


def get_operation_spec(operation: str) -> OperationSpec:
    """Return a registered operation spec or raise a controlled Microsoft error."""
    try:
        return _OPERATION_BY_NAME[operation]
    except KeyError as exc:
        raise MicrosoftConnectorError(
            code=OPERATION_NOT_IMPLEMENTED,
            message=f"Microsoft operation is not implemented: {operation}",
            details={"operation": operation},
        ) from exc


def resolve_operation_spec(request: MicrosoftInvokeRequest) -> OperationSpec:
    """Resolve authoritative metadata for an invocation and reject caller metadata mismatches."""
    spec = get_operation_spec(request.operation)
    metadata_fields = ("application", "service", "api_family", "risk_level")
    mismatches = {
        field: {"provided": getattr(request, field), "expected": getattr(spec, field)}
        for field in metadata_fields
        if getattr(request, field) is not None and getattr(request, field) != getattr(spec, field)
    }
    if request.required_scopes is not None and tuple(request.required_scopes) != spec.required_scopes:
        mismatches["required_scopes"] = {
            "provided": request.required_scopes,
            "expected": list(spec.required_scopes),
        }
    if mismatches:
        raise MicrosoftConnectorError(
            code=INVALID_INPUT,
            message=f"Microsoft invoke metadata does not match registered operation: {request.operation}",
            details={"operation": request.operation, "mismatches": mismatches},
        )
    return spec


def list_operation_specs() -> list[OperationSpec]:
    """Return all registered operation specs in registry order."""
    return list(OPERATION_SPECS)


def operation_requires_confirmation(operation: str) -> bool:
    """Return whether a registered operation requires user confirmation."""
    return get_operation_spec(operation).requires_confirmation


__all__ = [
    "OPERATION_SPECS",
    "get_operation_spec",
    "list_operation_specs",
    "operation_requires_confirmation",
    "resolve_operation_spec",
    "validate_required_scopes",
]
