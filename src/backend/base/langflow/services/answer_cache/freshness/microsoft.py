"""Freshness probe for Microsoft 365 sources read by a flow.

This probe registers for the source types the Microsoft components actually emit and
reports every Microsoft source as unverifiable, which keeps mail-, file- and
SharePoint-backed answers out of reuse. It exists to make that refusal explicit and
correctly scoped rather than accidental.

Two things it deliberately does not do.

**It does not claim non-Microsoft sources.** ``api`` and ``document`` are generic types
that other components may emit, so the probe first checks the operation recorded on the
evidence (``toolName``, e.g. ``outlook.search_emails``). Anything that is not a
registered Microsoft operation returns ``None``, which is exactly the outcome those
sources already had when no probe was registered at all. Registering here therefore
changes nothing for them.

**It does not guess freshness.** A cheap, correct version token is not currently
available:

* Graph exposes ``eTag``/``cTag`` per drive item, but the connector has no metadata-only
  operation to fetch one -- ``read_file`` downloads the whole file -- so verifying an item
  would cost a full content transfer on every lookup.
* For a *search* ("my latest 5 emails") the source is a query, not an item. What makes
  that answer stale is the mailbox changing, and a mailbox-level token would miss a
  deleted or edited message while claiming the answer was verified.

Reporting "unknown" costs a re-run. Reporting a token we cannot stand behind would serve
someone yesterday's inbox as today's, which is the one failure this cache exists to avoid.

Making Microsoft answers reusable needs a cheap metadata-only operation to build a real
token on; until then this is the honest answer. Note that the previous version of this
module registered ``sharepoint``/``onedrive``/``sharepoint_item`` and similar, which no
component has ever emitted, so it never ran at all.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langflow.services.database.models.user.model import User

    from .base import SourceRef

# The evidence source types the Microsoft components emit. Both are generic and shared
# with other integrations, which is why the operation name is checked as well.
MICROSOFT_EVIDENCE_SOURCE_TYPES = ("api", "document")

# Operation prefixes owned by the Microsoft connector. Taken from the registry's
# application-level operation names (``<application>.<verb_object>``).
MICROSOFT_OPERATION_PREFIXES = (
    "outlook",
    "onedrive",
    "sharepoint",
    "powerpoint",
    "calendar",
    "excel",
    "teams",
    "todo",
    "planner",
    "bookings",
    "onenote",
    "powerbi",
    "fabric",
    "dataverse",
    "dynamics",
)


def is_microsoft_source(ref: SourceRef) -> bool:
    """True when this evidence row was produced by a Microsoft connector operation.

    Decided from the recorded operation rather than the source type, because ``api`` and
    ``document`` say nothing about which integration produced the row.
    """
    operation = str(ref.metadata.get("toolName") or "").strip().lower()
    application, separator, _ = operation.partition(".")
    return bool(separator) and application in MICROSOFT_OPERATION_PREFIXES


class MicrosoftFreshnessProbe:
    """Reports Microsoft 365 sources as unverifiable, never as fresh."""

    source_types = MICROSOFT_EVIDENCE_SOURCE_TYPES

    async def current_version(self, ref: SourceRef, *, user: User | None = None) -> str | None:  # noqa: ARG002
        if not is_microsoft_source(ref):
            # Not ours. Returning None leaves the source exactly as unverifiable as it was
            # before this probe was registered, so nothing else changes behaviour.
            return None
        # Deliberate: see the module docstring. No token can currently be produced that
        # would still be true when it was compared.
        return None
