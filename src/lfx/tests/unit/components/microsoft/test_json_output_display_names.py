import ast
from pathlib import Path


REPO_ROOT = Path(__file__).parents[5]
MICROSOFT_COMPONENTS_DIR = REPO_ROOT / "src" / "lfx" / "src" / "lfx" / "components" / "microsoft"
EXPECTED_JSON_OUTPUT_FILES = {
    "bookings/__init__.py",
    "calendar/calendar.py",
    "dataverse/__init__.py",
    "dynamics/__init__.py",
    "excel/excel.py",
    "fabric/__init__.py",
    "graph_connection/connector_service_info.py",
    "onedrive/onedrive.py",
    "outlook_mail/outlook_mail.py",
    "planner/planner.py",
    "powerbi/__init__.py",
    "powerpoint/powerpoint.py",
    "sharepoint/sharepoint.py",
    "teams/teams.py",
    "todo/todo.py",
}


def _literal_keyword(call: ast.Call, keyword_name: str) -> str | None:
    for keyword in call.keywords:
        if (
            keyword.arg == keyword_name
            and isinstance(keyword.value, ast.Constant)
            and isinstance(keyword.value.value, str)
        ):
            return keyword.value.value
    return None


def _output_calls(tree: ast.AST) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Output"
    ]


def test_microsoft_json_data_outputs_are_labeled_json() -> None:
    missing_expected_outputs: list[str] = []
    legacy_labels: list[str] = []

    for component_path in sorted(MICROSOFT_COMPONENTS_DIR.rglob("*.py")):
        relative_path = component_path.relative_to(MICROSOFT_COMPONENTS_DIR).as_posix()
        tree = ast.parse(component_path.read_text(), filename=str(component_path))
        data_outputs = [output for output in _output_calls(tree) if _literal_keyword(output, "name") == "data"]

        if relative_path in EXPECTED_JSON_OUTPUT_FILES and not any(
            _literal_keyword(output, "display_name") == "JSON" for output in data_outputs
        ):
            missing_expected_outputs.append(relative_path)

        for output in data_outputs:
            display_name = _literal_keyword(output, "display_name")
            if display_name in {"Response", "Connection"}:
                legacy_labels.append(f"{relative_path}:{output.lineno} display_name={display_name!r}")

    assert missing_expected_outputs == []
    assert legacy_labels == []
