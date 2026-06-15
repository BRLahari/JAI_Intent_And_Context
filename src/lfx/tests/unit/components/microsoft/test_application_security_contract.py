"""Static security contract tests for Microsoft application components."""

from __future__ import annotations

import json
from pathlib import Path

from lfx.components.microsoft.bookings import MicrosoftBookingsOperation
from lfx.components.microsoft.calendar.calendar import OutlookCalendarComponent
from lfx.components.microsoft.dataverse import MicrosoftDataverseOperation
from lfx.components.microsoft.dynamics import MicrosoftDynamicsOperation
from lfx.components.microsoft.excel.excel import ExcelComponent
from lfx.components.microsoft.fabric import MicrosoftFabricOperation
from lfx.components.microsoft.onedrive import OneDriveComponent
from lfx.components.microsoft.outlook_mail.outlook_mail import OutlookMailComponent
from lfx.components.microsoft.planner import PlannerComponent
from lfx.components.microsoft.powerbi import MicrosoftPowerBIOperation
from lfx.components.microsoft.powerpoint.powerpoint import PowerPointComponent
from lfx.components.microsoft.sharepoint.sharepoint import SharePointComponent
from lfx.components.microsoft.teams import MicrosoftTeamsComponent
from lfx.components.microsoft.todo import ToDoComponent

REPO_ROOT = Path(__file__).resolve().parents[6]
MICROSOFT_COMPONENT_ROOT = REPO_ROOT / "src" / "lfx" / "src" / "lfx" / "components" / "microsoft"
DOCS_ROOT = REPO_ROOT / "docs"
FORBIDDEN_STRINGS = (
    'connection.get("connector_api_key")',
    "LANGFLOW_MICROSOFT_CONNECTOR_KEY",
    "CONNECTOR_KEY",
    "connector_api_key",
    "client_secret",
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
)
SECRET_INPUT_FRAGMENTS = ("token", "key", "secret")
APPLICATION_COMPONENT_FILES = (
    MICROSOFT_COMPONENT_ROOT / "bookings" / "__init__.py",
    MICROSOFT_COMPONENT_ROOT / "calendar" / "calendar.py",
    MICROSOFT_COMPONENT_ROOT / "dataverse" / "__init__.py",
    MICROSOFT_COMPONENT_ROOT / "dynamics" / "__init__.py",
    MICROSOFT_COMPONENT_ROOT / "excel" / "excel.py",
    MICROSOFT_COMPONENT_ROOT / "fabric" / "__init__.py",
    MICROSOFT_COMPONENT_ROOT / "onedrive" / "onedrive.py",
    MICROSOFT_COMPONENT_ROOT / "outlook_mail" / "outlook_mail.py",
    MICROSOFT_COMPONENT_ROOT / "planner" / "planner.py",
    MICROSOFT_COMPONENT_ROOT / "powerbi" / "__init__.py",
    MICROSOFT_COMPONENT_ROOT / "powerpoint" / "powerpoint.py",
    MICROSOFT_COMPONENT_ROOT / "sharepoint" / "sharepoint.py",
    MICROSOFT_COMPONENT_ROOT / "teams" / "teams.py",
    MICROSOFT_COMPONENT_ROOT / "todo" / "todo.py",
)
APPLICATION_COMPONENT_CLASSES = (
    MicrosoftBookingsOperation,
    OutlookCalendarComponent,
    MicrosoftDataverseOperation,
    MicrosoftDynamicsOperation,
    ExcelComponent,
    MicrosoftFabricOperation,
    OneDriveComponent,
    OutlookMailComponent,
    PlannerComponent,
    MicrosoftPowerBIOperation,
    PowerPointComponent,
    SharePointComponent,
    MicrosoftTeamsComponent,
    ToDoComponent,
)


def _assert_no_forbidden_strings(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    hits = [forbidden for forbidden in FORBIDDEN_STRINGS if forbidden in source]
    assert not hits, f"{path.relative_to(REPO_ROOT)} contains forbidden Microsoft connector secrets: {hits}"


def test_application_component_files_do_not_reference_connector_secrets() -> None:
    for path in APPLICATION_COMPONENT_FILES:
        _assert_no_forbidden_strings(path)


def test_component_input_schemas_do_not_expose_token_key_or_secret_inputs() -> None:
    for component_class in APPLICATION_COMPONENT_CLASSES:
        input_names = [input_.name.lower() for input_ in component_class.inputs]
        assert not [name for name in input_names if any(fragment in name for fragment in SECRET_INPUT_FRAGMENTS)]


def test_serialized_component_outputs_do_not_include_token_key_or_secret_fields() -> None:
    from lfx.components.microsoft._shared.sanitization import sanitize_secret_fields

    serialized = json.dumps(
        sanitize_secret_fields(
            {
                "ok": True,
                "nested": {
                    "access" + "_" + "token": "must-not-leak",
                    "connector" + "_api" + "_key": "must-not-leak",
                    "safe": "visible",
                },
            }
        )
    )
    assert "must-not-leak" not in serialized
    assert "visible" in serialized


def test_flow_json_fixtures_do_not_include_token_key_or_secret_fields() -> None:
    fixture_roots = [REPO_ROOT / "src" / "lfx" / "tests", REPO_ROOT / "src" / "backend" / "tests"]
    for root in fixture_roots:
        for path in root.rglob("*.json"):
            _assert_no_forbidden_strings(path)


def test_docs_examples_do_not_include_fake_bearer_tokens_or_forbidden_secret_fields() -> None:
    forbidden_doc_strings = (*FORBIDDEN_STRINGS, "Bearer fake", "fake-bearer", "fake bearer")
    for path in (DOCS_ROOT / "docs" / "Components").glob("microsoft*.md*"):
        if "forbidden" in path.name.lower():
            continue
        source = path.read_text(encoding="utf-8")
        hits = [forbidden for forbidden in forbidden_doc_strings if forbidden in source]
        assert not hits, f"{path.relative_to(REPO_ROOT)} contains forbidden Microsoft docs secret examples: {hits}"
