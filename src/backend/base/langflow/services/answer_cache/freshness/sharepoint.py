"""Freshness probe for Microsoft/SharePoint items read by a flow.

Graph exposes exactly the right primitive for this — every drive item carries an
``eTag``/``cTag`` that changes on edit, and delta queries make "what moved?" cheap. So
the probe itself is a couple of lines; what is missing is the *connection context*.

Evidence records ``sourceId`` and ``url`` but, correctly, nothing that identifies which
Microsoft connection and slot produced the read, and the connector's rules are explicit
that all access goes through ``MicrosoftConnectorClient`` and that components must never
touch OAuth or tokens directly (see ``lfx/components/microsoft/README.md``).

Until the SharePoint component records its node id in evidence — the same one-line
change already made for the SQL executor, which lets the probe resolve the connection
from the flow's own config — this probe reports "unknown" for every item. That keeps
SharePoint-backed answers out of reuse rather than guessing they are still current.
It is registered rather than left absent so the shadow-mode log distinguishes
"deliberately not yet verifiable" from "nobody wrote a probe".
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langflow.services.database.models.user.model import User

    from .base import SourceRef

# Source types the SharePoint component emits. Kept in one place so wiring the real
# probe later is a body change, not a registration change.
SHAREPOINT_SOURCE_TYPES = (
    "sharepoint",
    "sharepoint_item",
    "sharepoint_file",
    "sharepoint_list",
    "onedrive",
    "onedrive_item",
)


class SharePointFreshnessProbe:
    """Placeholder that reports SharePoint items as unverifiable, never as fresh."""

    source_types = SHAREPOINT_SOURCE_TYPES

    async def current_version(self, ref: SourceRef, *, user: User | None = None) -> str | None:  # noqa: ARG002
        # Deliberate: no connection context is available yet, and reporting anything
        # other than "unknown" here would let a stale document back an answer.
        return None
