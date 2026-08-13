"""The generic freshness contract.

These tests are the guarantee that answer reuse stays safe as new data sources are
added: the registry must fail closed for anything it cannot verify, in every failure
mode, so an unprobeable source can never be mistaken for an unchanged one.
"""

import pytest
from langflow.services.answer_cache.freshness import registered_source_types
from langflow.services.answer_cache.freshness.base import (
    SourceRef,
    is_answer_eligible,
    manifest_is_current,
    probe_all,
    register_probe,
)
from langflow.services.answer_cache.freshness.sql import _split_qualified_name


class StaticProbe:
    def __init__(self, source_type: str, token: str | None):
        self.source_types = (source_type,)
        self._token = token

    async def current_version(self, ref, *, user=None):  # noqa: ARG002
        return self._token


class RaisingProbe:
    source_types = ("explodes",)

    async def current_version(self, ref, *, user=None):  # noqa: ARG002
        msg = "probe blew up"
        raise RuntimeError(msg)


@pytest.fixture(autouse=True)
def _register_test_probes():
    register_probe(StaticProbe("fixture_stable", "v1"))
    register_probe(StaticProbe("fixture_unknown", None))
    register_probe(RaisingProbe())


class TestBuiltInRegistration:
    @pytest.mark.parametrize(
        "source_type",
        # These are the source types components actually emit. "sharepoint_item" and
        # "onedrive" used to be listed here, which made this test assert a bug: the
        # Microsoft probe registered names no component has ever emitted, so it never ran
        # and Microsoft sources fell through to "no_registered_probe".
        ["table", "query", "knowledge_base", "api", "document"],
    )
    def test_shipped_source_types_are_registered(self, source_type):
        assert source_type in registered_source_types()


class TestFailsClosed:
    async def test_unregistered_source_type_is_not_probed(self):
        results = await probe_all([SourceRef("nobody_wrote_this_probe", "x")])
        assert results[0].probed is False
        assert results[0].error == "no_registered_probe"
        assert is_answer_eligible(results) is False

    async def test_probe_returning_none_is_not_probed(self):
        results = await probe_all([SourceRef("fixture_unknown", "x")])
        assert results[0].probed is False
        assert is_answer_eligible(results) is False

    async def test_raising_probe_is_swallowed_and_not_eligible(self):
        results = await probe_all([SourceRef("explodes", "x")])
        assert results[0].probed is False
        assert results[0].error == "probe_error"
        assert is_answer_eligible(results) is False

    async def test_one_unverifiable_source_disqualifies_the_whole_entry(self):
        results = await probe_all([SourceRef("fixture_stable", "a"), SourceRef("nobody_wrote_this_probe", "b")])
        assert is_answer_eligible(results) is False

    def test_a_run_with_no_recorded_sources_is_not_eligible(self):
        # Nothing recorded means nothing can be verified, which is not the same as
        # "nothing changed".
        assert is_answer_eligible([]) is False


class TestEligibleCase:
    async def test_all_probed_sources_are_eligible(self):
        results = await probe_all([SourceRef("fixture_stable", "a")])
        assert results[0].probed is True
        # S105 false positive: a version token is a change marker, not a credential.
        assert results[0].version_token == "v1"  # noqa: S105
        assert is_answer_eligible(results) is True


class TestManifestComparison:
    async def test_unchanged_tokens_are_current(self):
        observed = await probe_all([SourceRef("fixture_stable", "a")])
        recorded = [{"source_type": "fixture_stable", "resource_id": "a", "version_token": "v1"}]
        assert manifest_is_current(recorded, observed) is True

    async def test_drifted_token_is_not_current(self):
        observed = await probe_all([SourceRef("fixture_stable", "a")])
        recorded = [{"source_type": "fixture_stable", "resource_id": "a", "version_token": "v0"}]
        assert manifest_is_current(recorded, observed) is False

    async def test_missing_recorded_token_is_not_current(self):
        observed = await probe_all([SourceRef("fixture_stable", "a")])
        recorded = [{"source_type": "fixture_stable", "resource_id": "a", "version_token": None}]
        assert manifest_is_current(recorded, observed) is False

    async def test_a_new_source_appearing_is_not_current(self):
        observed = await probe_all([SourceRef("fixture_stable", "a"), SourceRef("fixture_stable", "b")])
        recorded = [{"source_type": "fixture_stable", "resource_id": "a", "version_token": "v1"}]
        assert manifest_is_current(recorded, observed) is False

    async def test_empty_sides_are_not_current(self):
        observed = await probe_all([SourceRef("fixture_stable", "a")])
        assert manifest_is_current([], observed) is False
        assert manifest_is_current([{"source_type": "x", "resource_id": "y", "version_token": "z"}], []) is False


class TestSqlIdentifierValidation:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("inventory", (None, "inventory")),
            ("public.inventory", ("public", "inventory")),
            ("_private_table", (None, "_private_table")),
        ],
    )
    def test_accepts_identifier_shaped_names(self, name, expected):
        assert _split_qualified_name(name) == expected

    @pytest.mark.parametrize(
        "name",
        [
            "inventory; DROP TABLE users",
            "a.b.c",
            "inventory--comment",
            "1nvalid",
            "",
            "tab le",
        ],
    )
    def test_rejects_anything_else(self, name):
        # Table names arrive from parsing an LLM-authored query, so they are untrusted.
        assert _split_qualified_name(name) is None
