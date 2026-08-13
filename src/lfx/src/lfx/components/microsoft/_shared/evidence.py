"""Record which Microsoft records informed an answer, for the Evidence panel.

Without this the panel reports "no company data was referenced" for an answer built
entirely from a mailbox or a drive, which is worse than silence: only SQL and Knowledge
Base recorded sources, so every Microsoft read looked like the assistant had used
nothing.

Emission is deliberately narrow, and the narrowness is what makes it safe:

* Only successful reads are recorded. A write is not a source for an answer -- creating
  a draft or deleting a file informs nothing the assistant then tells the user -- and
  writes are already covered by the connector's audit trail and confirmation handshake.
* Only allowlisted identifier, name and URL fields are read off a record. Message
  bodies, ``bodyPreview`` and base64 file ``content`` appear in none of those tuples and
  so cannot reach the panel.
* ``emit_evidence_source`` is a no-op outside a workspace run, so Playground and direct
  API executions are unaffected.

Note that emitted ``source_type`` values must be ones the backend already supports;
an unrecognised type is coerced to "unknown", which is not public and would render every
row as a redacted source.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from lfx.observability.workspace import emit_evidence_source

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

# Matches the cap used by Knowledge Base retrieval: a broad search should not flood the panel.
MAX_EVIDENCE_SOURCES = 10

EVIDENCE_NAME_FIELDS = ("name", "title", "display_name", "displayName", "file_name", "subject")
EVIDENCE_ID_FIELDS = ("site_id", "drive_id", "item_id", "document_id", "list_id", "id")
EVIDENCE_URL_FIELDS = ("web_url", "webUrl", "url", "webLink")

# Operations that return one record wrap it under a single key rather than in a list:
# read_email gives {"message": {...}}, read_file gives {"file": {...}, "content": "<base64>"}.
# The record must be unwrapped by name. Scanning the envelope itself would find no
# identifiable fields -- they live one level down -- so single-record reads emitted
# nothing at all, which is precisely the operations a user most wants attributed.
# Unwrapping by known key also guarantees the sibling "content" is never handed onward.
_RECORD_ENVELOPE_KEYS = ("file", "message", "item", "folder", "presentation", "document", "site", "drive")


def first_string(item: Mapping[str, Any], field_names: Sequence[str]) -> str | None:
    """Return the first non-empty string among the given fields."""
    for field_name in field_names:
        value = item.get(field_name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def evidence_items(response_data: Any) -> list[dict[str, Any]]:
    """Return the business records a read operation returned, from the envelope's `data` block.

    Each operation nests its records under a different key (`sites`, `drives`, `documents`,
    `items`, `messages`), so this finds the first list of records rather than hard-coding a
    key per operation, and unwraps the single-record envelopes named above.
    """
    if not isinstance(response_data, dict):
        return []

    for key in _RECORD_ENVELOPE_KEYS:
        record = response_data.get(key)
        if isinstance(record, dict) and record:
            return [record]

    for value in response_data.values():
        if isinstance(value, list) and any(isinstance(entry, dict) for entry in value):
            return [entry for entry in value if isinstance(entry, dict)][:MAX_EVIDENCE_SOURCES]

    # Some reads return the record directly rather than wrapped.
    if any(first_string(response_data, fields) for fields in (EVIDENCE_NAME_FIELDS, EVIDENCE_ID_FIELDS)):
        return [response_data]
    return []


async def emit_operation_evidence(
    payload: Mapping[str, Any],
    operation: str,
    source_types: Mapping[str, str],
) -> None:
    """Record the records a successful read returned as evidence sources.

    ``source_types`` maps operation name to the evidence source type it should be filed
    under, and doubles as the allowlist: an operation absent from it emits nothing, which
    is how writes are excluded.
    """
    source_type = source_types.get(operation)
    if source_type is None or not payload.get("ok"):
        return

    for item in evidence_items(payload.get("data")):
        source_id = first_string(item, EVIDENCE_ID_FIELDS)
        name = first_string(item, EVIDENCE_NAME_FIELDS)
        if not source_id and not name:
            # Neither identifiable nor nameable, so it cannot attribute anything. Some
            # responses carry structural lists that are not records at all -- extract_text
            # returns per-slide entries -- and emitting those would fill the panel with
            # blank rows that look like data.
            continue

        metadata: dict[str, Any] = {"toolName": operation}
        if source_id:
            metadata["sourceId"] = source_id
        url = first_string(item, EVIDENCE_URL_FIELDS)
        if url:
            metadata["url"] = url
        await emit_evidence_source(source_type=source_type, name=name, metadata=metadata)
