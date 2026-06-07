from __future__ import annotations

from pathlib import Path

_BACKEND_CONNECTOR_SERVICE_DIR = (
    Path(__file__).resolve().parents[4]
    / "base"
    / "langflow"
    / "services"
    / "microsoft_connector"
    / "connector_service"
)
_FORBIDDEN_DOMAIN_IMPLEMENTATIONS = {
    "approve_confirmation",
    "compute_payload_hash",
    "consume_confirmation",
    "create_audit_event",
    "create_confirmation",
    "list_audit_events",
    "mark_audit_failure",
    "mark_audit_success",
    "validate_confirmation_for_invoke",
    "validate_confirmation_policy_for_invoke",
}


def test_backend_microsoft_connector_service_domain_logic_is_not_duplicated() -> None:
    """Microsoft connector business workflows belong in lfx, not langflow-base services."""
    if not _BACKEND_CONNECTOR_SERVICE_DIR.exists():
        return

    business_files = [path for path in _BACKEND_CONNECTOR_SERVICE_DIR.glob("*.py") if path.name != "__init__.py"]
    assert business_files == []

    init_file = _BACKEND_CONNECTOR_SERVICE_DIR / "__init__.py"
    if not init_file.exists():
        return
    source = init_file.read_text(encoding="utf-8")
    forbidden = [name for name in _FORBIDDEN_DOMAIN_IMPLEMENTATIONS if f"def {name}" in source]
    assert forbidden == []
