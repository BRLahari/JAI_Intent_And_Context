import json
import re
from pathlib import Path
from typing import Any

from lfx.components.microsoft.connector_service.registry import get_operation_spec, operation_requires_confirmation


def _legacy_operation(*parts: str) -> str:
    return ".".join(parts)


REQUIRED_EXAMPLES = (
    "invoke_outlook_search_emails.json",
    "invoke_calendar_create_event_confirmation.json",
    "invoke_powerbi_refresh_dataset_confirmation.json",
    "connection_create_mock.json",
)

CONFIRMATION_EXAMPLES = (
    "invoke_calendar_create_event_confirmation.json",
    "invoke_powerbi_refresh_dataset_confirmation.json",
)

FORBIDDEN_TOKEN_MATERIAL = (
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
    "client_secret",
    "Bearer ",
    "connector_api_key",
)

FORBIDDEN_LEGACY_EXAMPLE_TEXT = (
    _legacy_operation("graph", "mail", "messages", "list"),
    _legacy_operation("graph", "mail", "send"),
    "graph.calendar.events.create",
    '"payload"',
    '"success"',
    '"result"',
    '"application": "Outlook Mail"',
    "receivedDateTime",
    "webLink",
    "connector_api_key",
)

MARKDOWN_EXAMPLE_DOCS = (
    Path("src/lfx/src/lfx/components/microsoft/README.md"),
    Path("docs/docs/Components/microsoft-connector-service.md"),
)


def _examples_dir() -> Path:
    relative_examples_dir = Path("src/lfx/src/lfx/components/microsoft/examples")
    for parent in Path(__file__).resolve().parents:
        examples_dir = parent / relative_examples_dir
        if examples_dir.is_dir():
            return examples_dir
    msg = f"Could not locate {relative_examples_dir} from {__file__}"
    raise AssertionError(msg)


def _scan_for_forbidden_token_material(value: Any, path: str = "$") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            key_path = f"{path}.{key}"
            if isinstance(key, str):
                _assert_no_forbidden_token_material(key, key_path)
            _scan_for_forbidden_token_material(item, key_path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _scan_for_forbidden_token_material(item, f"{path}[{index}]")
    elif isinstance(value, str):
        _assert_no_forbidden_token_material(value, path)


def _assert_no_forbidden_token_material(value: str, path: str) -> None:
    normalized_value = value.lower()
    for token in FORBIDDEN_TOKEN_MATERIAL:
        if token.lower() in normalized_value:
            msg = f"Forbidden token material {token!r} found at {path}"
            raise AssertionError(msg)


def _invoke_payload(example: dict[str, Any]) -> dict[str, Any] | None:
    if "operation" in example:
        return example
    initial_request = example.get("initial_invoke_request")
    if isinstance(initial_request, dict) and "operation" in initial_request:
        return initial_request
    return None


def test_microsoft_examples_parse_as_objects_without_token_material() -> None:
    examples_dir = _examples_dir()

    for filename in REQUIRED_EXAMPLES:
        example_path = examples_dir / filename
        assert example_path.is_file(), f"Missing required Microsoft example: {example_path}"

        parsed = json.loads(example_path.read_text(encoding="utf-8"))

        assert isinstance(parsed, dict), f"Expected {example_path} to parse as a JSON object"
        _scan_for_forbidden_token_material(parsed, filename)


def test_microsoft_invoke_examples_match_operation_registry_metadata() -> None:
    examples_dir = _examples_dir()

    for filename in REQUIRED_EXAMPLES:
        parsed = json.loads((examples_dir / filename).read_text(encoding="utf-8"))
        invoke_request = _invoke_payload(parsed)
        if invoke_request is None:
            continue

        spec = get_operation_spec(str(invoke_request["operation"]))

        assert invoke_request.get("application") == spec.application
        assert invoke_request.get("service") == spec.service
        assert invoke_request.get("api_family") == spec.api_family
        assert invoke_request.get("risk_level") == spec.risk_level
        assert invoke_request.get("required_scopes") == list(spec.required_scopes)


def test_microsoft_confirmation_examples_use_confirmation_protected_operations() -> None:
    examples_dir = _examples_dir()

    for filename in CONFIRMATION_EXAMPLES:
        parsed = json.loads((examples_dir / filename).read_text(encoding="utf-8"))
        invoke_request = _invoke_payload(parsed)

        assert invoke_request is not None, f"{filename} must include an invoke request"
        operation = str(invoke_request["operation"])
        spec = get_operation_spec(operation)
        assert operation_requires_confirmation(operation), f"{operation} must require confirmation"
        assert spec.risk_level == "write_high"


def _repo_file(relative_path: Path) -> Path:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / relative_path
        if candidate.is_file():
            return candidate
    msg = f"Could not locate {relative_path} from {__file__}"
    raise AssertionError(msg)


def _json_code_blocks(markdown: str) -> list[str]:
    return re.findall(r"```json\n(.*?)\n```", markdown, flags=re.DOTALL)


def test_microsoft_markdown_json_examples_parse() -> None:
    for relative_path in MARKDOWN_EXAMPLE_DOCS:
        path = _repo_file(relative_path)
        blocks = _json_code_blocks(path.read_text(encoding="utf-8"))
        assert blocks, f"Expected JSON examples in {path}"
        for index, block in enumerate(blocks, start=1):
            parsed = json.loads(block)
            assert isinstance(parsed, dict), f"Expected JSON block {index} in {path} to parse as an object"
            _scan_for_forbidden_token_material(parsed, f"{relative_path} JSON block {index}")


def test_microsoft_examples_do_not_use_legacy_operation_or_envelope_names() -> None:
    paths = [*sorted(_examples_dir().glob("*.json")), *[_repo_file(path) for path in MARKDOWN_EXAMPLE_DOCS]]

    for path in paths:
        text = path.read_text(encoding="utf-8")
        for forbidden in FORBIDDEN_LEGACY_EXAMPLE_TEXT:
            assert forbidden not in text, f"Legacy Microsoft example text {forbidden!r} found in {path}"
