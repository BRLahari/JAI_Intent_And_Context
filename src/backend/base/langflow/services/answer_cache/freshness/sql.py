"""Freshness probe for SQL tables read by a flow.

The connection string is never recorded in evidence — it is a secret, and evidence is
user-visible. Instead this probe finds the connection in the flow's own graph, reading
``database_url`` off the node that owns it and resolving global-variable references
through the normal variable service.

Resolution deliberately does not depend on the component recording anything new about
itself. Langflow snapshots a component's source into the flow when it is added, so a
saved flow keeps executing its stored copy and never picks up later edits to the
component file — anything keyed on new evidence metadata would silently fail for every
flow that already exists.

The version token is a row count plus the maximum value of a timestamp column, when
the table has one. It only has to change when the data changes; nothing parses it.
"""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit
from uuid import UUID

import sqlalchemy as sa
from lfx.log.logger import logger
from sqlmodel import select

from langflow.services.database.models.flow.model import Flow
from langflow.services.deps import get_variable_service, session_scope

if TYPE_CHECKING:
    from langflow.services.database.models.user.model import User

    from .base import SourceRef

_DATABASE_URL_FIELD = "database_url"

# Columns that, if present, tell us when a row last changed. Ordered by preference.
_TIMESTAMP_COLUMN_CANDIDATES = (
    "updated_at",
    "modified_at",
    "last_modified",
    "last_updated",
    "updated",
    "changed_at",
    "created_at",
)

# A table name arriving from query parsing is untrusted input. It is validated here and
# then only ever used through SQLAlchemy reflection, never string-interpolated into SQL.
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# Remote warehouses are not fast. Measured 11s for a reflection-based probe against
# this deployment's view; the query-based probe is far quicker, but the ceiling has
# to tolerate a cold connection to a distant database.
_PROBE_TIMEOUT_SECONDS = 20.0

# "table" or "schema.table" — anything with more parts is not something we will resolve.
_UNQUALIFIED_PARTS = 1
_SCHEMA_QUALIFIED_PARTS = 2

# Content checksums are only computed for tables at or below this size: md5-per-row on
# a table with no timestamp column. Above it, the token stays row-count-only and is
# labelled weak, because hashing millions of rows on every lookup is the probe becoming
# the workload it was meant to avoid.
_CHECKSUM_MAX_ROWS = 50_000


def _split_qualified_name(table_name: str) -> tuple[str | None, str] | None:
    """Split ``schema.table`` into parts, rejecting anything not identifier-shaped."""
    parts = table_name.strip().split(".")
    if len(parts) == _UNQUALIFIED_PARTS:
        schema, name = None, parts[0]
    elif len(parts) == _SCHEMA_QUALIFIED_PARTS:
        schema, name = parts[0], parts[1]
    else:
        return None
    if not _IDENTIFIER_RE.match(name):
        return None
    if schema is not None and not _IDENTIFIER_RE.match(schema):
        return None
    return schema, name


def _database_name_from_url(database_url: str) -> str | None:
    """Return the database name from a SQLAlchemy URL, without touching credentials."""
    path = urlsplit(database_url).path.lstrip("/").strip()
    return path or None


async def _read_node_database_url(node: dict, user: User | None, session) -> str | None:
    """Read one node's ``database_url``, resolving a global-variable reference."""
    template = (((node.get("data") or {}).get("node") or {}).get("template")) or {}
    field = template.get(_DATABASE_URL_FIELD)
    if not isinstance(field, dict):
        return None

    raw_value = field.get("value")
    if not isinstance(raw_value, str) or not raw_value.strip():
        return None

    if not field.get("load_from_db"):
        return raw_value.strip()

    # The stored value is a variable name, not the URL itself.
    if user is None:
        return None
    try:
        return await get_variable_service().get_variable(
            user_id=user.id,
            name=raw_value.strip(),
            field=_DATABASE_URL_FIELD,
            session=session,
        )
    except Exception as exc:  # noqa: BLE001
        await logger.adebug(f"Answer cache could not resolve database_url variable: {exc!s}")
        return None


async def _resolve_database_url(
    flow_id: str,
    node_id: str | None,
    user: User | None,
    *,
    database_hint: str | None = None,
) -> str | None:
    """Find the connection the reading component used, from the flow's own graph.

    Deliberately does not require ``node_id``. Langflow snapshots a component's source
    into the flow when it is added, so a saved flow keeps running its stored copy and
    never sees changes made to the component file. Anything that depends on new
    evidence metadata therefore only works for components added after the change, and
    would need every existing flow migrated to work at all.

    Reading the graph avoids that entirely: the flow already records which nodes have a
    ``database_url``. ``node_id`` is used when present (newer components emit it, and
    it is exact), otherwise a single SQL node is unambiguous, and ``database_hint``
    from the evidence disambiguates when a flow has several.
    """
    try:
        flow_uuid = UUID(str(flow_id))
    except (TypeError, ValueError):
        return None

    async with session_scope() as session:
        flow = (await session.exec(select(Flow).where(Flow.id == flow_uuid))).first()
        if flow is None or not isinstance(flow.data, dict):
            # Entries recorded before the manifest carried the source flow id hold the
            # derived virtual id, which has no row here. They stay unverifiable until
            # their question is asked again and the entry is rewritten.
            await logger.adebug(f"Answer cache: no flow {flow_id} to resolve a connection from")
            return None

        nodes = [n for n in flow.data.get("nodes", []) if isinstance(n, dict)]
        candidates = [
            n
            for n in nodes
            if isinstance((((n.get("data") or {}).get("node") or {}).get("template")) or {}, dict)
            and _DATABASE_URL_FIELD in ((((n.get("data") or {}).get("node") or {}).get("template")) or {})
        ]
        if not candidates:
            await logger.adebug(f"Answer cache: no database_url node among {len(nodes)} nodes in flow {flow_id}")
            return None

        if node_id:
            exact = next((n for n in candidates if n.get("id") == node_id), None)
            if exact is not None:
                return await _read_node_database_url(exact, user, session)

        if len(candidates) == 1:
            return await _read_node_database_url(candidates[0], user, session)

        # Several SQL components: only accept one that actually points at the database
        # the evidence recorded, rather than guessing and probing the wrong data.
        if database_hint:
            for candidate in candidates:
                url = await _read_node_database_url(candidate, user, session)
                if url and _database_name_from_url(url) == database_hint:
                    return url

        await logger.adebug(f"Answer cache could not disambiguate {len(candidates)} SQL nodes in flow {flow_id}")
        return None


def _compute_token_sync(database_url: str, schema: str | None, table: str) -> str | None:
    """Read a cheap change signal for one table. Runs in a worker thread.

    Deliberately avoids full SQLAlchemy table reflection (autoload of constraints and
    indexes), which measured 11s against the remote warehouse -- both over the probe
    timeout and far too slow to sit in front of every question. A single inspector
    column listing plus one aggregate query does the same job in a fraction of that.

    Identifiers are interpolated only after passing ``_IDENTIFIER_RE`` and are quoted,
    because a table name reaching this point came from parsing an LLM-authored query.
    """
    engine = sa.create_engine(database_url, pool_pre_ping=True, pool_size=1, max_overflow=0)
    try:
        # Column listing via the inspector: one catalog query, and portable -- SQLite
        # has no information_schema, and a raw catalog query would quietly make the
        # whole probe Postgres-only. This is NOT full table reflection (autoload of
        # constraints and indexes), which is what measured 11s against the warehouse.
        try:
            column_info = sa.inspect(engine).get_columns(table, schema=schema)
        except sa.exc.NoSuchTableError:
            return None
        columns = {str(column["name"]) for column in column_info}
        if not columns:
            # Unknown to this connection: report unknown rather than guessing.
            return None

        with engine.connect() as connection:
            timestamp_column = next((c for c in _TIMESTAMP_COLUMN_CANDIDATES if c in columns), None)
            qualified = f'"{schema}"."{table}"' if schema else f'"{table}"'
            projection = "COUNT(*)"
            if timestamp_column:
                projection += f', MAX("{timestamp_column}")'

            row = connection.execute(sa.text(f"SELECT {projection} FROM {qualified}")).one()  # noqa: S608

            count = row[0]
            newest = row[1] if len(row) > 1 else None
            if timestamp_column is not None:
                return f"rows={count};newest={newest!s}"

            # No timestamp column: row count alone cannot see an in-place update --
            # stock levels can change while the count holds -- so checksum the content
            # where that is affordable. Ordered md5-of-md5s is deterministic across
            # database versions, unlike hashtext().
            if engine.dialect.name == "postgresql" and count <= _CHECKSUM_MAX_ROWS:
                # S608: `qualified` is regex-validated, quoted identifiers only.
                checksum_sql = (
                    "SELECT COALESCE(md5(string_agg(h, '' ORDER BY h)), 'empty') "  # noqa: S608
                    f"FROM (SELECT md5(CAST(t AS text)) AS h FROM {qualified} AS t) AS s"
                )
                checksum = connection.execute(sa.text(checksum_sql)).scalar()
                return f"rows={count};md5={checksum}"

            # Too large to checksum, or a dialect without a portable recipe. The label
            # keeps the weakness visible in every probe log, and the serving gate must
            # treat these as plan-reuse-only.
            return f"rows={count};weak=rowcount_only"
    finally:
        engine.dispose()


class SqlFreshnessProbe:
    """Reports whether a SQL table has changed since a cached answer was produced."""

    source_types = ("table",)

    async def current_version(self, ref: SourceRef, *, user: User | None = None) -> str | None:
        table_name = str(ref.metadata.get("table") or ref.resource_id or "").strip()
        node_id = str(ref.metadata.get("nodeId") or "").strip() or None
        flow_id = str(ref.metadata.get("flowId") or "").strip()
        database_hint = str(ref.metadata.get("database") or "").strip() or None

        # node_id is optional: flows created before the component emitted it still
        # resolve through the flow graph. Only the table and the flow are required.
        if not table_name or not flow_id:
            return None

        parts = _split_qualified_name(table_name)
        if parts is None:
            return None
        schema, table = parts

        database_url = await _resolve_database_url(flow_id, node_id, user, database_hint=database_hint)
        if not database_url:
            return None

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(_compute_token_sync, database_url, schema, table),
                timeout=_PROBE_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            await logger.adebug(f"Answer cache freshness probe timed out for table {table_name}")
            return None


class UnprobeableQueryProbe:
    """Registered for expression-only reads that name no table.

    Such a read cannot be re-verified, so it always reports "unknown". Registering it
    explicitly — rather than leaving the type unregistered — makes the intent visible
    in the probe log instead of looking like a missing implementation.
    """

    source_types = ("query",)

    async def current_version(self, ref: SourceRef, *, user: User | None = None) -> str | None:  # noqa: ARG002
        return None
