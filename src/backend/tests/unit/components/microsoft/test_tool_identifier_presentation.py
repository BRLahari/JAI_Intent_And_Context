"""Identifiers are plumbing and must not be read out to the user.

Asked "what teams am I a member of?", the agent answered with two raw GUIDs. It was not
wrong to have them -- two teams shared a display name and the id was the only thing telling
them apart -- but a GUID is not an answer a person can use, and the same shape appears
everywhere in this connector: message ids, drive item ids, event ids, chat ids.

The instruction therefore lives in the shared header rather than in one component, and it
governs presentation only. Identifiers still have to be carried between calls, so the
existing rule about where an `_id` comes from must survive alongside it.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.tool_metadata import microsoft_tool_description

APPLICATION_OPERATIONS = [
    ("outlook", ["outlook.search_emails", "outlook.read_email"]),
    ("teams", ["teams.list_teams", "teams.list_channels"]),
    ("calendar", ["calendar.list_events", "calendar.get_event"]),
    ("onedrive", ["onedrive.list_folder", "onedrive.read_file"]),
    ("sharepoint", ["sharepoint.list_sites", "sharepoint.read_file"]),
    ("todo", ["todo.list_task_lists", "todo.list_tasks"]),
    ("excel", ["excel.read_workbook"]),
    ("planner", ["planner.list_plans"]),
    ("powerpoint", ["powerpoint.search_presentations"]),
    # The non-Graph applications have the same problem in a sharper form: workspace,
    # dataset and Dataverse record identifiers are all GUIDs, and a Power BI workspace
    # list is otherwise indistinguishable from its ids.
    ("powerbi", ["powerbi.list_workspaces", "powerbi.list_reports"]),
    ("fabric", ["fabric.list_workspaces", "fabric.list_items"]),
    ("dataverse", ["dataverse.query_table", "dataverse.get_record"]),
    ("dynamics", ["dynamics.get_account_summary"]),
]


@pytest.mark.parametrize(
    ("application", "operations"), APPLICATION_OPERATIONS, ids=[a for a, _ in APPLICATION_OPERATIONS]
)
def test_every_application_tells_the_model_not_to_surface_identifiers(application, operations):
    # One shared header, so a component added later inherits this without remembering to.
    description = microsoft_tool_description(operations)

    assert "Never show a raw id" in description, f"{application} does not carry the presentation rule"


def test_the_rule_names_what_to_show_instead():
    description = microsoft_tool_description(["teams.list_teams"])

    assert "name, subject or title" in description


def test_duplicate_names_are_addressed_rather_than_left_to_the_model():
    # The failure was specifically two identically named teams. Telling the model only
    # "do not show ids" would leave it unable to distinguish them at all.
    description = microsoft_tool_description(["teams.list_teams"])

    assert "share a name" in description
    assert "rather than by pasting an id" in description


def test_the_identifier_provenance_rule_is_not_lost():
    # The older rule solves a different problem -- inventing ids -- and both must hold.
    description = microsoft_tool_description(["outlook.read_email"])

    assert "must be an identifier returned by an earlier call" in description
    assert "Never show a raw id" in description


def test_no_operations_still_yields_no_description():
    # The header must not become a description in its own right when nothing resolves.
    assert microsoft_tool_description([]) == ""
    assert microsoft_tool_description(["totally.unknown"]) == ""
