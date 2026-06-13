from __future__ import annotations

from pathlib import Path

MICROSOFT_COMPONENT_DIR = Path(__file__).parents[5] / "src" / "lfx" / "components" / "microsoft"
APPLICATION_COMPONENT_FILES = [
    MICROSOFT_COMPONENT_DIR / "outlook_mail" / "outlook_mail.py",
    MICROSOFT_COMPONENT_DIR / "calendar" / "calendar.py",
    MICROSOFT_COMPONENT_DIR / "sharepoint" / "sharepoint.py",
    MICROSOFT_COMPONENT_DIR / "teams" / "teams.py",
    MICROSOFT_COMPONENT_DIR / "excel" / "excel.py",
    MICROSOFT_COMPONENT_DIR / "todo" / "todo.py",
    MICROSOFT_COMPONENT_DIR / "onedrive" / "onedrive.py",
    MICROSOFT_COMPONENT_DIR / "planner" / "planner.py",
    MICROSOFT_COMPONENT_DIR / "bookings" / "__init__.py",
    MICROSOFT_COMPONENT_DIR / "powerbi" / "__init__.py",
    MICROSOFT_COMPONENT_DIR / "fabric" / "__init__.py",
    MICROSOFT_COMPONENT_DIR / "dataverse" / "__init__.py",
    MICROSOFT_COMPONENT_DIR / "dynamics" / "__init__.py",
    MICROSOFT_COMPONENT_DIR / "powerpoint" / "powerpoint.py",
]


def test_application_components_do_not_fallback_from_slot_to_connection_id() -> None:
    combined_source = "\n".join(path.read_text() for path in APPLICATION_COMPONENT_FILES)

    assert "or slot" not in combined_source
    assert "connection_id = slot" not in combined_source
    assert 'or "default"' not in combined_source
    assert "or self.microsoft_connection_slot" not in combined_source
