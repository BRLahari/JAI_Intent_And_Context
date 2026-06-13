"""Placeholder validation for the PowerPoint processing engine."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from lfx.components.microsoft.connector_service.powerpoint.errors import invalid_input

PLACEHOLDER_NAME_PATTERN = re.compile(r"^[a-z0-9_]+$")
PLACEHOLDER_PATTERN = re.compile(r"{{\s*([A-Za-z0-9_\-]+)\s*}}")
UNSAFE_STRING_PREFIXES = ("http://", "https://", "file://", "data:", "javascript:")
UNSAFE_KEY_NAMES = {"url", "uri", "href", "api_url", "host", "path", "authorization", "code", "command", "shell"}


def extract_placeholder_names(text: str) -> list[str]:
    return [match.group(1) for match in PLACEHOLDER_PATTERN.finditer(text)]


def validate_placeholder_name(name: str) -> str:
    if not PLACEHOLDER_NAME_PATTERN.fullmatch(name):
        message = "PowerPoint placeholder names must match ^[a-z0-9_]+$."
        raise invalid_input(message, placeholder=name, expected="^[a-z0-9_]+$")
    return name


def validate_placeholders(slides_payload: Any) -> None:
    for name in _iter_placeholder_names(slides_payload):
        validate_placeholder_name(name)


def validate_no_unsafe_refs(payload: Any) -> None:
    _validate_no_unsafe_refs(payload, path="payload")


def _iter_placeholder_names(value: Any):
    if isinstance(value, str):
        yield from extract_placeholder_names(value)
    elif isinstance(value, Mapping):
        for key, nested in value.items():
            if str(key) == "placeholder":
                yield str(nested)
            else:
                yield from _iter_placeholder_names(nested)
    elif isinstance(value, list | tuple):
        for nested in value:
            yield from _iter_placeholder_names(nested)


def _validate_no_unsafe_refs(value: Any, *, path: str) -> None:
    if callable(value):
        message = "PowerPoint payload cannot contain executable values."
        raise invalid_input(message, path=path)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized.startswith(UNSAFE_STRING_PREFIXES):
            message = "PowerPoint payload cannot contain arbitrary URL or local file references."
            raise invalid_input(message, path=path)
        return
    if isinstance(value, bytes | bytearray | memoryview) or value is None:
        return
    if isinstance(value, Mapping):
        for key, nested in value.items():
            key_text = str(key).lower().replace("-", "_")
            nested_path = f"{path}.{key}"
            if key_text in UNSAFE_KEY_NAMES:
                message = "PowerPoint payload cannot contain arbitrary URL, header, or code fields."
                raise invalid_input(message, path=nested_path)
            _validate_no_unsafe_refs(nested, path=nested_path)
        return
    if isinstance(value, list | tuple | set):
        for index, nested in enumerate(value):
            _validate_no_unsafe_refs(nested, path=f"{path}[{index}]")


__all__ = [
    "PLACEHOLDER_NAME_PATTERN",
    "PLACEHOLDER_PATTERN",
    "extract_placeholder_names",
    "validate_no_unsafe_refs",
    "validate_placeholder_name",
    "validate_placeholders",
]
