"""Version-token behaviour of the SQL freshness probe.

The token is compared for equality and never parsed, so what matters is exactly two
properties: it stays identical while the data is unchanged, and it changes when the
data changes. The three tiers degrade in that second property, which is why the tier
is visible in the token text itself.

The Postgres-only md5 tier needs a live Postgres and is exercised by the deployment
smoke check; these tests cover the tiers reachable from SQLite plus the shared
plumbing around them.
"""

import sqlalchemy as sa
from langflow.services.answer_cache.freshness.sql import (
    _CHECKSUM_MAX_ROWS,
    _compute_token_sync,
)


def _sqlite_db(tmp_path, ddl_and_rows: list[str]) -> str:
    url = f"sqlite:///{tmp_path}/probe.db"
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        for statement in ddl_and_rows:
            connection.execute(sa.text(statement))
    engine.dispose()
    return url


class TestTimestampTier:
    def test_token_is_stable_while_data_is_unchanged(self, tmp_path):
        url = _sqlite_db(
            tmp_path,
            [
                "CREATE TABLE inventory (sku TEXT, qty INT, updated_at TEXT)",
                "INSERT INTO inventory VALUES ('A', 5, '2026-08-01T00:00:00')",
            ],
        )
        first = _compute_token_sync(url, None, "inventory")
        second = _compute_token_sync(url, None, "inventory")
        assert first == second
        assert first is not None
        assert "newest=" in first

    def test_token_changes_when_rows_are_added(self, tmp_path):
        url = _sqlite_db(
            tmp_path,
            [
                "CREATE TABLE inventory (sku TEXT, qty INT, updated_at TEXT)",
                "INSERT INTO inventory VALUES ('A', 5, '2026-08-01T00:00:00')",
            ],
        )
        before = _compute_token_sync(url, None, "inventory")
        engine = sa.create_engine(url)
        with engine.begin() as connection:
            connection.execute(sa.text("INSERT INTO inventory VALUES ('B', 9, '2026-08-02T00:00:00')"))
        engine.dispose()
        after = _compute_token_sync(url, None, "inventory")
        assert before != after

    def test_token_changes_when_a_row_is_updated_in_place(self, tmp_path):
        # This is the property the weak tier lacks, and the reason the timestamp
        # column is preferred over any counting scheme.
        url = _sqlite_db(
            tmp_path,
            [
                "CREATE TABLE inventory (sku TEXT, qty INT, updated_at TEXT)",
                "INSERT INTO inventory VALUES ('A', 5, '2026-08-01T00:00:00')",
            ],
        )
        before = _compute_token_sync(url, None, "inventory")
        engine = sa.create_engine(url)
        with engine.begin() as connection:
            connection.execute(sa.text("UPDATE inventory SET qty = 0, updated_at = '2026-08-03T00:00:00'"))
        engine.dispose()
        after = _compute_token_sync(url, None, "inventory")
        assert before != after


class TestWeakTier:
    def test_no_timestamp_on_non_postgres_is_labelled_weak(self, tmp_path):
        # SQLite has no md5 recipe registered, so a timestamp-less table falls to the
        # weak tier -- and says so, because a serving gate must be able to tell.
        url = _sqlite_db(
            tmp_path,
            [
                "CREATE TABLE plain (sku TEXT, qty INT)",
                "INSERT INTO plain VALUES ('A', 5)",
            ],
        )
        token = _compute_token_sync(url, None, "plain")
        # S105 false positive: a version token is a change marker, not a credential.
        assert token == "rows=1;weak=rowcount_only"  # noqa: S105

    def test_weak_tier_misses_in_place_updates(self, tmp_path):
        # Documents the limitation rather than hiding it: the weak token is identical
        # before and after a value-only change. Anything consuming tokens must treat
        # the weak label as "not proof of freshness".
        url = _sqlite_db(
            tmp_path,
            [
                "CREATE TABLE plain (sku TEXT, qty INT)",
                "INSERT INTO plain VALUES ('A', 5)",
            ],
        )
        before = _compute_token_sync(url, None, "plain")
        engine = sa.create_engine(url)
        with engine.begin() as connection:
            connection.execute(sa.text("UPDATE plain SET qty = 0"))
        engine.dispose()
        after = _compute_token_sync(url, None, "plain")
        assert before == after  # the blind spot, pinned on purpose


class TestUnknownTable:
    def test_missing_table_reports_unknown_not_a_guess(self, tmp_path):
        url = _sqlite_db(tmp_path, ["CREATE TABLE real_table (x INT)"])
        assert _compute_token_sync(url, None, "no_such_table") is None


class TestChecksumCap:
    def test_cap_is_a_sane_size(self):
        # md5-per-row on every lookup: the cap keeps the probe from becoming the
        # workload. Guard against someone "fixing" a big-table miss by raising it
        # three orders of magnitude.
        assert 1_000 <= _CHECKSUM_MAX_ROWS <= 1_000_000
