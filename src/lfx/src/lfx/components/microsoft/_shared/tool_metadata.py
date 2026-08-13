"""Agent-tool naming and descriptions derived from the operation registry.

An application component exposes all of its operations through a single tool whose
``operation`` argument is an enum. That shape only works if the model can tell the
operations apart, and the default tool metadata cannot help it: every component's
tool output resolves to the method name, so four connected Microsoft components
would all present a tool called ``run_operation`` with no description of what any
operation does or which fields it takes.

The registry already records exactly what is needed -- ``description``,
``request_fields``, ``risk_level`` and ``requires_confirmation`` -- so the tool text
is generated from it rather than restated by hand. New operations then describe
themselves the moment they are registered, and the description cannot drift away
from the specs the service actually enforces.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from lfx.components.microsoft.connector_service.registry import get_operation_spec
from lfx.log.logger import logger

if TYPE_CHECKING:
    from collections.abc import Sequence

# Kept in sync with nothing by design: the service is the authority on whether a call is
# allowed. This wording only tells the model to expect a challenge instead of a result,
# so it stops rather than retrying the same call.
_CONFIRMATION_NOTE = (
    "Operations marked [needs approval] return a confirmation challenge instead of a result. "
    "That is expected, not an error: report the challenge to the user and stop. "
    "You cannot approve it yourself."
)

# Identifiers are plumbing. Asked which teams they belonged to, the model answered with two
# raw GUIDs, because that was the only field distinguishing two identically named teams --
# technically accurate and useless to the person reading it. The identifiers still have to
# be carried between calls, so the instruction is about what to *show*, not what to keep.
_IDENTIFIER_PRESENTATION_NOTE = (
    "Identifiers are for your own use in later calls. Never show a raw id, GUID or URL to "
    "the user: refer to each item by its name, subject or title. When two items share a "
    "name, tell the user they are distinct and separate them by something they can "
    "recognise -- a date, a folder, an owner, a description -- rather than by pasting an id."
)


def microsoft_tool_name(application: str) -> str:
    """Stable, unique tool name for an application component.

    Uses the registry's ``application`` value so two components can never collide, and
    so the name matches the operation prefix the model sees in the enum.
    """
    return str(application).strip().lower().replace(".", "_").replace("-", "_")


def microsoft_tool_description(operations: Sequence[str]) -> str:
    """One-line-per-operation description covering every operation the component exposes.

    Unknown operations are skipped rather than raising: a component listing an
    operation the registry does not know is a packaging problem, and failing tool
    construction over it would take down every other operation with it.
    """
    lines: list[str] = []
    needs_confirmation = False
    for operation in operations:
        try:
            spec = get_operation_spec(operation)
        except Exception as exc:  # noqa: BLE001 - see docstring: never fail the whole toolkit
            logger.warning(f"Microsoft tool description skipped unknown operation {operation!r}: {exc}")
            continue
        fields = ", ".join(spec.request_fields) or "no fields"
        gate = ""
        if spec.requires_confirmation:
            gate = " [needs approval]"
            needs_confirmation = True
        lines.append(f"- {spec.operation}: {spec.description} Body fields: {fields}.{gate}")

    if not lines:
        return ""

    header = (
        "Call one registered Microsoft operation. Put the operation's fields in `body` "
        "as a JSON object, using only the field names listed for that operation. "
        "Any field ending in _id must be an identifier returned by an earlier call "
        "(for example the `id` of a message from a search result). It is never a "
        "position in a list you showed the user, and never a person's name -- if you do "
        "not have the identifier, search for it first. "
        f"{_IDENTIFIER_PRESENTATION_NOTE} "
        "Available operations:"
    )
    parts = [header, *lines]
    if needs_confirmation:
        parts.append(_CONFIRMATION_NOTE)
    return "\n".join(parts)
