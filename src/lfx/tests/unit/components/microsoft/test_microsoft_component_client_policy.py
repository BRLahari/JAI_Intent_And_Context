from __future__ import annotations

import ast
from pathlib import Path

MICROSOFT_COMPONENT_ROOT = Path(__file__).parents[5] / "src" / "lfx" / "components" / "microsoft"
POLICY_MESSAGE = (
    "Microsoft application components must use build_component_connector_client(self, ...) so runtime _user_id "
    "is forwarded. Do not call build_connector_client directly from app components."
)
EXCLUDED_PARTS = {"connector_client", "connector_service", "_shared", "graph_connection", "tests", "__pycache__"}


def _application_files() -> list[Path]:
    return sorted(
        path
        for path in MICROSOFT_COMPONENT_ROOT.rglob("*.py")
        if not (set(path.relative_to(MICROSOFT_COMPONENT_ROOT).parts) & EXCLUDED_PARTS)
    )


def test_microsoft_app_components_do_not_call_connector_factory_directly() -> None:
    offenders: list[str] = []
    for path in _application_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                names = {alias.name for alias in node.names}
                if node.module == "lfx.components.microsoft.connector_client" and "build_connector_client" in names:
                    offenders.append(str(path.relative_to(MICROSOFT_COMPONENT_ROOT)))
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "build_connector_client"
            ):
                offenders.append(str(path.relative_to(MICROSOFT_COMPONENT_ROOT)))

    assert not sorted(set(offenders)), POLICY_MESSAGE


def test_microsoft_app_components_that_build_clients_use_component_helper() -> None:
    offenders: list[str] = []
    for path in _application_files():
        source = path.read_text(encoding="utf-8")
        if ("_client(" in source or "_build_client(" in source) and "build_component_connector_client(" not in source:
            offenders.append(str(path.relative_to(MICROSOFT_COMPONENT_ROOT)))

    assert not offenders, POLICY_MESSAGE
