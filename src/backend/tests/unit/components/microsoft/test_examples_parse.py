import json
from pathlib import Path
from typing import Any

REQUIRED_EXAMPLES = (
    "invoke_outlook_search_emails.json",
    "invoke_calendar_create_event_confirmation.json",
    "invoke_powerbi_refresh_dataset_confirmation.json",
    "connection_create_mock.json",
)

FORBIDDEN_TOKEN_MATERIAL = (
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
    "client_secret",
    "Bearer ",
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


def test_microsoft_examples_parse_as_objects_without_token_material() -> None:
    examples_dir = _examples_dir()

    for filename in REQUIRED_EXAMPLES:
        example_path = examples_dir / filename
        assert example_path.is_file(), f"Missing required Microsoft example: {example_path}"

        parsed = json.loads(example_path.read_text(encoding="utf-8"))

        assert isinstance(parsed, dict), f"Expected {example_path} to parse as a JSON object"
        _scan_for_forbidden_token_material(parsed, filename)
