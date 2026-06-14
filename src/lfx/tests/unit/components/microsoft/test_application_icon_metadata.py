from __future__ import annotations

import json
from pathlib import Path

import pytest
from lfx.components.microsoft.bookings import MicrosoftBookingsOperation
from lfx.components.microsoft.calendar import OutlookCalendarComponent
from lfx.components.microsoft.dataverse import DataverseOperation
from lfx.components.microsoft.dynamics import Dynamics365Operation
from lfx.components.microsoft.excel import ExcelComponent
from lfx.components.microsoft.fabric import MicrosoftFabricOperation
from lfx.components.microsoft.onedrive import OneDriveComponent
from lfx.components.microsoft.outlook_mail import OutlookMailComponent
from lfx.components.microsoft.planner import PlannerComponent
from lfx.components.microsoft.powerbi import MicrosoftPowerBIOperation
from lfx.components.microsoft.powerpoint import PowerPointComponent
from lfx.components.microsoft.sharepoint import SharePointComponent
from lfx.components.microsoft.teams import MicrosoftTeamsComponent
from lfx.components.microsoft.todo import ToDoComponent

COMPONENT_INDEX_PATH = Path(__file__).parents[4] / "src" / "lfx" / "_assets" / "component_index.json"


MICROSOFT_APPLICATION_COMPONENT_ICONS = [
    (OutlookMailComponent, "MicrosoftOutlook"),
    (OutlookCalendarComponent, "MicrosoftCalendar"),
    (SharePointComponent, "MicrosoftSharePoint"),
    (MicrosoftTeamsComponent, "MicrosoftTeams"),
    (ExcelComponent, "MicrosoftExcel"),
    (ToDoComponent, "MicrosoftToDo"),
    (OneDriveComponent, "MicrosoftOneDrive"),
    (PlannerComponent, "MicrosoftPlanner"),
    (MicrosoftBookingsOperation, "MicrosoftBookings"),
    (MicrosoftPowerBIOperation, "MicrosoftPowerBI"),
    (MicrosoftFabricOperation, "MicrosoftFabric"),
    (DataverseOperation, "MicrosoftDataverse"),
    (Dynamics365Operation, "MicrosoftDynamics"),
    (PowerPointComponent, "MicrosoftPowerPoint"),
]


@pytest.mark.parametrize(("component_class", "expected_icon"), MICROSOFT_APPLICATION_COMPONENT_ICONS)
def test_microsoft_application_component_icons_match_frontend_icon_names(component_class, expected_icon: str) -> None:
    assert component_class.icon == expected_icon


def test_microsoft_application_component_index_metadata_icons_match_frontend_icon_names() -> None:
    entries = dict(json.loads(COMPONENT_INDEX_PATH.read_text(encoding="utf-8"))["entries"])
    microsoft_components = entries["microsoft"]

    assert {
        component_class.name: microsoft_components[component_class.name]["icon"]
        for component_class, _expected_icon in MICROSOFT_APPLICATION_COMPONENT_ICONS
    } == {
        component_class.name: expected_icon for component_class, expected_icon in MICROSOFT_APPLICATION_COMPONENT_ICONS
    }
