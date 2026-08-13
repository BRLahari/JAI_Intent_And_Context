"""The Microsoft probe must claim its own sources and no one else's.

The probe it replaces registered `sharepoint`, `onedrive`, `sharepoint_item` and similar
-- source types no component has ever emitted -- so it never ran, and Microsoft sources
fell through to `no_registered_probe` instead. These tests pin the registration against
the types the components actually emit.

The risk in fixing that is the mirror image: `api` and `document` are generic types other
integrations may use, so claiming them must not change how those sources behave.
"""

from __future__ import annotations

import pytest
from langflow.services.answer_cache.freshness import get_probe, probe_all
from langflow.services.answer_cache.freshness.base import SourceRef
from langflow.services.answer_cache.freshness.microsoft import MicrosoftFreshnessProbe, is_microsoft_source


def _ref(source_type: str, tool_name: str | None = None) -> SourceRef:
    metadata = {"toolName": tool_name} if tool_name else {}
    return SourceRef(source_type=source_type, resource_id="item-1", metadata=metadata)


@pytest.mark.parametrize("source_type", ["api", "document"])
def test_probe_is_registered_for_the_types_components_emit(source_type):
    # The previous probe registered types nothing emits, so it was dead code.
    assert isinstance(get_probe(source_type), MicrosoftFreshnessProbe)


@pytest.mark.parametrize(
    "tool_name",
    [
        "outlook.search_emails",
        "outlook.read_email",
        "onedrive.list_folder",
        "onedrive.read_file",
        "sharepoint.list_sites",
        "sharepoint.read_file",
        "powerpoint.search_presentations",
    ],
)
def test_microsoft_operations_are_recognised(tool_name):
    assert is_microsoft_source(_ref("document", tool_name)) is True


@pytest.mark.parametrize(
    "tool_name",
    [None, "", "some_sql_tool", "knowledge.search", "custom.api_call", "notmicrosoft.read", "outlook_without_a_dot"],
)
def test_non_microsoft_sources_are_not_claimed(tool_name):
    assert is_microsoft_source(_ref("document", tool_name)) is False


@pytest.mark.asyncio
async def test_microsoft_sources_are_reported_unverifiable_not_fresh():
    # Reporting a token we cannot stand behind would serve yesterday's inbox as today's.
    probe = MicrosoftFreshnessProbe()

    assert await probe.current_version(_ref("api", "outlook.search_emails")) is None


@pytest.mark.asyncio
async def test_probing_a_microsoft_source_marks_it_unprobed():
    results = await probe_all([_ref("api", "outlook.search_emails")], user=None)

    assert len(results) == 1
    assert results[0].probed is False
    assert results[0].version_token is None


@pytest.mark.asyncio
async def test_a_foreign_source_of_the_same_type_is_unchanged():
    """Registering `api`/`document` must not alter anyone else's behaviour.

    Before this probe existed such a source reported probed=False via
    `no_registered_probe`; it must still report probed=False now, so no entry that used
    to be ineligible has quietly become eligible.
    """
    results = await probe_all([_ref("document", "some_other_integration.fetch")], user=None)

    assert results[0].probed is False
    assert results[0].version_token is None


@pytest.mark.asyncio
async def test_microsoft_sources_never_make_an_entry_answer_eligible():
    from langflow.services.answer_cache.freshness import is_answer_eligible

    results = await probe_all(
        [_ref("api", "outlook.search_emails"), _ref("document", "onedrive.read_file")],
        user=None,
    )

    assert is_answer_eligible(results) is False


@pytest.mark.asyncio
async def test_probe_does_not_disturb_the_sql_path():
    # The SQL probe owns `table`; the Microsoft probe must not have taken it over.
    probe = get_probe("table")

    assert probe is not None
    assert not isinstance(probe, MicrosoftFreshnessProbe)
