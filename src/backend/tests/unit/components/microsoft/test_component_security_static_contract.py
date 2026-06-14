from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

MICROSOFT_ROOT = Path("src/lfx/src/lfx/components/microsoft")
LOGGER = logging.getLogger(__name__)
APP_COMPONENT_DIRS = {
    "calendar",
    "excel",
    "onedrive",
    "outlook_mail",
    "planner",
    "powerpoint",
    "sharepoint",
    "teams",
    "todo",
}
SECRET_TERMS = (
    "connector_api_key",
    "LANGFLOW_MICROSOFT_CONNECTOR_KEY",
    "client_secret",
    "access_token",
    "refresh_token",
)
CONNECTION_FALLBACK_PATTERNS = (
    re.compile(r"connection_id\s*=\s*slot"),
    re.compile(r"connection_id\s*=.*\bor\s+slot\b"),
)
ALLOWED_INFRASTRUCTURE_PREFIXES = (
    "_shared/schemas.py",
    "connector_client/",
    "connector_service/",
)
ALLOWED_EXACT_SNIPPETS = {
    (
        "_SECRET_OPERATION_METADATA_FIELDS = frozenset("
        '{"client_secret", "access_token", "refresh_token", "connector_api_key"})'
    ),
    'if connection_id is not None and connection_id != "default":',
}


@dataclass(frozen=True)
class StaticMatch:
    path: Path
    line_number: int
    line: str
    classification: str


def _python_files() -> list[Path]:
    return sorted(MICROSOFT_ROOT.rglob("*.py"))


def _relative(path: Path) -> str:
    return path.relative_to(MICROSOFT_ROOT).as_posix()


def _classify_secret_match(path: Path, line: str) -> str:
    rel = _relative(path)
    if line.strip() in ALLOWED_EXACT_SNIPPETS:
        return "allowed: explicit component connection or redaction guard"
    if rel.startswith(ALLOWED_INFRASTRUCTURE_PREFIXES):
        return "allowed: connector infrastructure/redaction implementation"
    top_level = rel.split("/", maxsplit=1)[0]
    if top_level in APP_COMPONENT_DIRS:
        return "violation: app component exposes or reads connector secret material"
    return "violation: unclassified Microsoft component secret match"


def _classify_connection_fallback_match(line: str) -> str:
    if line.strip() == 'if connection_id is not None and connection_id != "default":':
        return "allowed: rejects the legacy default sentinel rather than falling back to it"
    return "violation: connection_id falls back to connection_slot or slot"


def _collect_matches() -> list[StaticMatch]:
    matches: list[StaticMatch] = []
    for path in _python_files():
        for line_number, line in enumerate(path.read_text().splitlines(), start=1):
            if any(term in line for term in SECRET_TERMS):
                matches.append(StaticMatch(path, line_number, line.strip(), _classify_secret_match(path, line)))
            if (
                "connection_id" in line
                and ("slot" in line or "default" in line)
                and (any(pattern.search(line) for pattern in CONNECTION_FALLBACK_PATTERNS) or "default" in line)
            ):
                matches.append(StaticMatch(path, line_number, line.strip(), _classify_connection_fallback_match(line)))
    return matches


def test_microsoft_components_do_not_expose_connector_secret_inputs_or_connection_id_fallbacks() -> None:
    matches = _collect_matches()
    allowed = [match for match in matches if match.classification.startswith("allowed:")]
    violations = [match for match in matches if match.classification.startswith("violation:")]

    allowed_report = "\n".join(
        f"ALLOWED {match.path}:{match.line_number}: {match.classification}: {match.line}" for match in allowed
    )
    violation_report = "\n".join(
        f"VIOLATION {match.path}:{match.line_number}: {match.classification}: {match.line}" for match in violations
    )
    LOGGER.info("Microsoft connector static security scan")
    LOGGER.info(allowed_report or "No allowed infrastructure matches found")
    LOGGER.info(violation_report or "No violations found")

    assert not violations, violation_report
