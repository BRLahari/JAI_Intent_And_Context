from pathlib import Path


def _legacy_operation(*parts: str) -> str:
    return ".".join(parts)


LEGACY_OPERATION_NAMES = (
    _legacy_operation("graph", "mail", "messages", "list"),
    _legacy_operation("graph", "mail", "send"),
    _legacy_operation("graph", "calendar", "events", "list"),
    _legacy_operation("dataverse", "rows", "update"),
)

LEGACY_ROOT_FIELD_NAMES = ("payload", "success", "result")

OUTLOOK_PUBLIC_RESPONSE_RAW_FIELD_TOKENS = (
    "receivedDateTime",
    "webLink",
    "emailAddress",
)

USER_FACING_CONNECTOR_KEY_FIELD = "connector_api_key"
BACKEND_ONLY_CONNECTOR_KEY_ENV_VAR = "LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY"

MICROSOFT_DOC_PATHS = (
    Path("src/lfx/src/lfx/components/microsoft/README.md"),
    Path("src/lfx/src/lfx/components/microsoft/examples"),
    Path("docs/docs/Components/microsoft-connector-service.md"),
    Path("docs/docs/Components/microsoft-bundle-development.md"),
    Path("docs/docs/Components/microsoft-connector-service.http"),
)

LEGACY_EXCEPTION_PATH = Path("src/lfx/src/lfx/components/microsoft/CONTRACT_FIX_PLAN.md")


def _repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    msg = f"Could not locate repository root from {__file__}"
    raise AssertionError(msg)


def _iter_contract_files() -> list[Path]:
    root = _repo_root()
    files: list[Path] = []
    for relative_path in MICROSOFT_DOC_PATHS:
        path = root / relative_path
        if path.is_dir():
            files.extend(sorted(path.glob("*.json")))
        else:
            assert path.is_file(), f"Missing Microsoft connector contract file: {relative_path}"
            files.append(path)
    exception_path = root / LEGACY_EXCEPTION_PATH
    if exception_path.is_file():
        files.append(exception_path)
    return files


def _relative(path: Path) -> Path:
    return path.relative_to(_repo_root())


def _is_legacy_exception(path: Path, line: str) -> bool:
    return _relative(path) == LEGACY_EXCEPTION_PATH and "legacy" in line.lower()


def _field_appears_as_json_member(line: str, field_name: str) -> bool:
    stripped = line.lstrip()
    return stripped.startswith(f'"{field_name}":')


def test_microsoft_docs_examples_and_readme_do_not_reference_legacy_operation_names() -> None:
    for path in _iter_contract_files():
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for operation_name in LEGACY_OPERATION_NAMES:
                if operation_name not in line:
                    continue
                assert _is_legacy_exception(path, line), (
                    f"Legacy Microsoft operation name {operation_name!r} found in {_relative(path)}:{line_number}"
                )


def test_microsoft_docs_examples_and_readme_do_not_use_legacy_root_fields() -> None:
    for path in _iter_contract_files():
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for field_name in LEGACY_ROOT_FIELD_NAMES:
                if not _field_appears_as_json_member(line, field_name):
                    continue
                assert _is_legacy_exception(path, line), (
                    f"Legacy Microsoft root field {field_name!r} found in {_relative(path)}:{line_number}"
                )


def test_outlook_public_response_examples_do_not_use_raw_graph_message_fields() -> None:
    for path in _iter_contract_files():
        text = path.read_text(encoding="utf-8")
        if "outlook.search_emails" not in text:
            continue
        for line_number, line in enumerate(text.splitlines(), start=1):
            for token in OUTLOOK_PUBLIC_RESPONSE_RAW_FIELD_TOKENS:
                assert token not in line, (
                    f"Raw Outlook Graph response field {token!r} found in {_relative(path)}:{line_number}; "
                    "public Outlook examples must use application-level message fields"
                )


def test_microsoft_docs_do_not_expose_internal_connector_key_field() -> None:
    for path in _iter_contract_files():
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            assert USER_FACING_CONNECTOR_KEY_FIELD not in line, (
                f"Internal connector key field name found in {_relative(path)}:{line_number}; "
                f"user-facing docs may mention only backend-only {BACKEND_ONLY_CONNECTOR_KEY_ENV_VAR} configuration"
            )
