"""Regression tests for PostgreSQL enum serialization on the trace/span tables.

The trace/span PostgreSQL enums ``spanstatus`` and ``spantype`` are persisted
with Python enum member names (uppercase) while API enums keep lowercase values.
These tests assert that SQLAlchemy binds uppercase names and still decodes legacy
lowercase rows.
"""

from __future__ import annotations

import pytest
from langflow.services.database.models.flow.model import Flow
from langflow.services.database.models.traces.model import (
    SpanKind,
    SpanStatus,
    SpanTable,
    SpanType,
    TraceRead,
    TraceSummaryRead,
    TraceTable,
    _LegacyCaseEnum,
    _NamePersistedCaseCompatibleEnum,
)
from sqlalchemy import Enum as SQLEnum
from sqlalchemy import text
from sqlalchemy import types as sa_types
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession


def _column_enum(table, column_name: str) -> SQLEnum:
    column = table.__table__.c[column_name]
    col_type = column.type
    # Unwrap TypeDecorator to get the underlying SQLEnum impl.
    if isinstance(col_type, sa_types.TypeDecorator):
        col_type = col_type.impl
    assert isinstance(col_type, SQLEnum), f"{table.__name__}.{column_name} is not a SQLAlchemy Enum column"
    return col_type


class TestTraceStatusEnumColumn:
    def test_uses_uppercase_enum_names_not_values(self):
        enum_type = _column_enum(TraceTable, "status")
        assert enum_type.enums == ["UNSET", "OK", "ERROR"]

    def test_pg_type_name_matches_migration(self):
        enum_type = _column_enum(TraceTable, "status")
        assert enum_type.name == "spanstatus"

    @pytest.mark.parametrize(
        ("member", "expected"),
        [
            (SpanStatus.UNSET, "UNSET"),
            (SpanStatus.OK, "OK"),
            (SpanStatus.ERROR, "ERROR"),
        ],
    )
    def test_bind_processor_emits_enum_name(self, member, expected):
        enum_type = _column_enum(TraceTable, "status")
        dialect = postgresql.dialect()
        bind_processor = enum_type.bind_processor(dialect)
        # If bind_processor is None, SQLAlchemy passes the value through unchanged;
        # in that case the value coming from a ``str`` Enum is already the value
        # string, which is what PostgreSQL expects.
        bound = bind_processor(member) if bind_processor else member
        assert bound == expected


class TestSpanStatusEnumColumn:
    def test_uses_uppercase_enum_names_not_values(self):
        enum_type = _column_enum(SpanTable, "status")
        assert enum_type.enums == ["UNSET", "OK", "ERROR"]

    def test_shares_pg_type_name_with_trace_status(self):
        # Both columns must point at the same PG enum type created by the migration.
        assert _column_enum(SpanTable, "status").name == "spanstatus"


class TestSpanTypeEnumColumn:
    def test_uses_uppercase_enum_names_not_values(self):
        enum_type = _column_enum(SpanTable, "span_type")
        assert enum_type.enums == [
            "CHAIN",
            "LLM",
            "TOOL",
            "RETRIEVER",
            "EMBEDDING",
            "PARSER",
            "AGENT",
        ]

    def test_pg_type_name_matches_migration(self):
        assert _column_enum(SpanTable, "span_type").name == "spantype"

    @pytest.mark.parametrize("member", list(SpanType))
    def test_bind_processor_emits_enum_name(self, member):
        enum_type = _column_enum(SpanTable, "span_type")
        dialect = postgresql.dialect()
        bind_processor = enum_type.bind_processor(dialect)
        bound = bind_processor(member) if bind_processor else member
        assert bound == member.name


class TestSpanKindEnumColumn:
    """Pin ``values_callable`` wiring on the ``span_kind`` column.

    SpanKind values happen to be uppercase, but we still want ``values_callable``
    configured so the column is explicit and consistent with the sibling enums.
    """

    def test_column_advertises_migration_labels(self):
        enum_type = _column_enum(SpanTable, "span_kind")
        assert enum_type.enums == ["INTERNAL", "CLIENT", "SERVER", "PRODUCER", "CONSUMER"]

    def test_pg_type_name_matches_migration(self):
        assert _column_enum(SpanTable, "span_kind").name == "spankind"

    @pytest.mark.parametrize("member", list(SpanKind))
    def test_bind_processor_emits_enum_name(self, member):
        enum_type = _column_enum(SpanTable, "span_kind")
        dialect = postgresql.dialect()
        bind_processor = enum_type.bind_processor(dialect)
        bound = bind_processor(member) if bind_processor else member
        assert bound == member.value


class TestLegacyCaseEnumColumns:
    """The name-persisted columns must use the case-compatible decorator."""

    def test_trace_status_column_is_legacy_case_enum(self):
        assert isinstance(TraceTable.__table__.c["status"].type, _NamePersistedCaseCompatibleEnum)

    def test_span_status_column_is_legacy_case_enum(self):
        assert isinstance(SpanTable.__table__.c["status"].type, _NamePersistedCaseCompatibleEnum)

    def test_span_type_column_is_legacy_case_enum(self):
        assert isinstance(SpanTable.__table__.c["span_type"].type, _NamePersistedCaseCompatibleEnum)

    def test_span_kind_column_is_plain_sqlenum(self):
        # SpanKind values are already uppercase so no legacy normalisation needed.
        assert not isinstance(SpanTable.__table__.c["span_kind"].type, _LegacyCaseEnum)


class TestLegacyCaseEnumResultProcessor:
    """Regression: process_result_value handles both uppercase names and legacy lowercase values.

    The DB now stores enum *names* ('OK', 'ERROR'), but some development DBs
    and rows may still contain enum *values* ('ok', 'error'). The decorator
    normalises the raw DB string so both forms work.
    """

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("ok", SpanStatus.OK),
            ("error", SpanStatus.ERROR),
            ("unset", SpanStatus.UNSET),
            ("OK", SpanStatus.OK),
            ("ERROR", SpanStatus.ERROR),
            ("UNSET", SpanStatus.UNSET),
        ],
    )
    def test_span_status_accepts_legacy_and_current_values(self, raw, expected):
        decoder = _NamePersistedCaseCompatibleEnum(SpanStatus, name="spanstatus")
        assert decoder.process_result_value(raw, None) is expected

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("chain", SpanType.CHAIN),
            ("llm", SpanType.LLM),
            ("CHAIN", SpanType.CHAIN),
            ("LLM", SpanType.LLM),
        ],
    )
    def test_span_type_accepts_legacy_and_current_values(self, raw, expected):
        decoder = _NamePersistedCaseCompatibleEnum(SpanType, name="spantype")
        assert decoder.process_result_value(raw, None) is expected

    def test_returns_none_for_none(self):
        decoder = _NamePersistedCaseCompatibleEnum(SpanStatus, name="spanstatus")
        assert decoder.process_result_value(None, None) is None

    def test_returns_member_unchanged(self):
        decoder = _NamePersistedCaseCompatibleEnum(SpanStatus, name="spanstatus")
        assert decoder.process_result_value(SpanStatus.OK, None) is SpanStatus.OK

    def test_raises_lookup_error_for_unknown_value(self):
        decoder = _NamePersistedCaseCompatibleEnum(SpanStatus, name="spanstatus")
        with pytest.raises(LookupError):
            decoder.process_result_value("bogus", None)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (SpanStatus.OK, "OK"),
            ("ok", "OK"),
            ("OK", "OK"),
            ("Ok", "OK"),
            (SpanType.CHAIN, "CHAIN"),
            ("chain", "CHAIN"),
            ("CHAIN", "CHAIN"),
        ],
    )
    def test_bind_param_emits_enum_name(self, raw, expected):
        enum_cls = SpanType if expected == "CHAIN" else SpanStatus
        type_name = "spantype" if expected == "CHAIN" else "spanstatus"
        encoder = _NamePersistedCaseCompatibleEnum(enum_cls, name=type_name)
        assert encoder.process_bind_param(raw, None) == expected


@pytest.fixture(name="traces_db_engine")
async def _traces_db_engine():
    """Async in-memory SQLite engine with the flow/trace/span tables created."""
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await engine.dispose()


@pytest.mark.asyncio
class TestLegacyUppercaseRowsRoundTripThroughOrm:
    """End-to-end regression for https://github.com/langflow-ai/langflow/issues/13318.

    These tests seed rows via the ORM (so UUID/datetime columns get encoded
    correctly), then UPDATE the enum columns to legacy casing via raw SQL and
    finally re-read through the ORM to assert SELECT decodes them cleanly.
    """

    async def _seed_flow(self, session: AsyncSession):
        flow = Flow(name="t", description="test", data={})
        session.add(flow)
        await session.commit()
        await session.refresh(flow)
        return flow

    @pytest.mark.parametrize(
        ("legacy_status", "expected"),
        [
            ("OK", SpanStatus.OK),
            ("ERROR", SpanStatus.ERROR),
            ("UNSET", SpanStatus.UNSET),
        ],
    )
    async def test_trace_with_legacy_uppercase_status_decodes_via_orm(self, traces_db_engine, legacy_status, expected):
        # Seed a flow + trace through the ORM so UUID/datetime columns get
        # encoded correctly, then rewrite the status column with raw SQL to
        # the legacy uppercase form that pre-v1.9.2 versions persisted.
        async with AsyncSession(traces_db_engine, expire_on_commit=False) as session:
            flow = await self._seed_flow(session)
            trace = TraceTable(name="legacy-trace", flow_id=flow.id, session_id="s", status=SpanStatus.OK)
            session.add(trace)
            await session.commit()
            await session.refresh(trace)
            trace_id = trace.id

            await session.execute(
                text("UPDATE trace SET status = :status WHERE id = :id"),
                {"status": legacy_status, "id": trace_id.hex},
            )
            await session.commit()

        async with AsyncSession(traces_db_engine, expire_on_commit=False) as fresh:
            result = await fresh.execute(select(TraceTable).where(TraceTable.id == trace_id))
            row = result.scalar_one()
            assert row.status is expected

    @pytest.mark.parametrize(
        ("legacy_status", "legacy_span_type", "expected_status", "expected_type"),
        [
            ("OK", "CHAIN", SpanStatus.OK, SpanType.CHAIN),
            ("ERROR", "LLM", SpanStatus.ERROR, SpanType.LLM),
            ("UNSET", "TOOL", SpanStatus.UNSET, SpanType.TOOL),
        ],
    )
    async def test_span_with_legacy_uppercase_enums_decodes_via_orm(
        self,
        traces_db_engine,
        legacy_status,
        legacy_span_type,
        expected_status,
        expected_type,
    ):
        async with AsyncSession(traces_db_engine, expire_on_commit=False) as session:
            flow = await self._seed_flow(session)
            trace = TraceTable(name="t", flow_id=flow.id, session_id="s", status=SpanStatus.OK)
            session.add(trace)
            await session.commit()
            await session.refresh(trace)

            span = SpanTable(
                name="legacy-span",
                trace_id=trace.id,
                status=SpanStatus.OK,
                span_type=SpanType.CHAIN,
                span_kind=SpanKind.INTERNAL,
            )
            session.add(span)
            await session.commit()
            await session.refresh(span)
            span_id = span.id

            await session.execute(
                text("UPDATE span SET status = :status, span_type = :span_type WHERE id = :id"),
                {"status": legacy_status, "span_type": legacy_span_type, "id": span_id.hex},
            )
            await session.commit()

        async with AsyncSession(traces_db_engine, expire_on_commit=False) as fresh:
            result = await fresh.execute(select(SpanTable).where(SpanTable.id == span_id))
            row = result.scalar_one()
            assert row.status is expected_status
            assert row.span_type is expected_type


_TRACE_DEFAULTS: dict = {
    "id": "00000000-0000-0000-0000-000000000001",
    "name": "t",
    "status": SpanStatus.OK,
    "start_time": None,
    "total_latency_ms": 0,
    "total_tokens": 0,
    "flow_id": "00000000-0000-0000-0000-000000000002",
    "session_id": "s",
}


class TestTraceSummaryReadIoFields:
    """Regression: input/output accept the '[Unserializable Object]' sentinel string.

    When a trace's input or output contains a non-JSON-serialisable object the
    serialisation layer stores the sentinel string '[Unserializable Object]'.
    TraceSummaryRead must accept that value so the list endpoint never 500s.
    """

    def test_accepts_dict_input(self):
        assert TraceSummaryRead(**{**_TRACE_DEFAULTS, "input": {"k": 1}}).input == {"k": 1}

    def test_accepts_dict_output(self):
        assert TraceSummaryRead(**{**_TRACE_DEFAULTS, "output": {"r": 2}}).output == {"r": 2}

    def test_accepts_none_input(self):
        assert TraceSummaryRead(**{**_TRACE_DEFAULTS, "input": None}).input is None

    def test_accepts_none_output(self):
        assert TraceSummaryRead(**{**_TRACE_DEFAULTS, "output": None}).output is None

    def test_accepts_unserializable_sentinel_as_input(self):
        assert (
            TraceSummaryRead(**{**_TRACE_DEFAULTS, "input": "[Unserializable Object]"}).input
            == "[Unserializable Object]"
        )

    def test_accepts_unserializable_sentinel_as_output(self):
        assert (
            TraceSummaryRead(**{**_TRACE_DEFAULTS, "output": "[Unserializable Object]"}).output
            == "[Unserializable Object]"
        )

    def test_accepts_arbitrary_string_as_input(self):
        assert TraceSummaryRead(**{**_TRACE_DEFAULTS, "input": "plain string"}).input == "plain string"

    def test_accepts_arbitrary_string_as_output(self):
        assert TraceSummaryRead(**{**_TRACE_DEFAULTS, "output": "plain string"}).output == "plain string"

    def test_defaults_input_and_output_to_none(self):
        s = TraceSummaryRead(**_TRACE_DEFAULTS)
        assert s.input is None
        assert s.output is None


_TRACE_READ_DEFAULTS: dict = {
    "id": "00000000-0000-0000-0000-000000000001",
    "name": "t",
    "status": SpanStatus.OK,
    "start_time": None,
    "end_time": None,
    "total_latency_ms": 0,
    "total_tokens": 0,
    "flow_id": "00000000-0000-0000-0000-000000000002",
    "session_id": "s",
}


class TestTraceReadIoFields:
    """Regression: TraceRead.input/output must also accept the sentinel string.

    TraceRead is built from the same stored data as TraceSummaryRead but was
    typed as dict|None, so the detail endpoint could still 500 on old rows.
    """

    def test_accepts_dict_input(self):
        assert TraceRead(**{**_TRACE_READ_DEFAULTS, "input": {"k": 1}}).input == {"k": 1}

    def test_accepts_dict_output(self):
        assert TraceRead(**{**_TRACE_READ_DEFAULTS, "output": {"r": 2}}).output == {"r": 2}

    def test_accepts_none_input(self):
        assert TraceRead(**{**_TRACE_READ_DEFAULTS, "input": None}).input is None

    def test_accepts_none_output(self):
        assert TraceRead(**{**_TRACE_READ_DEFAULTS, "output": None}).output is None

    def test_accepts_unserializable_sentinel_as_input(self):
        assert (
            TraceRead(**{**_TRACE_READ_DEFAULTS, "input": "[Unserializable Object]"}).input == "[Unserializable Object]"
        )

    def test_accepts_unserializable_sentinel_as_output(self):
        assert (
            TraceRead(**{**_TRACE_READ_DEFAULTS, "output": "[Unserializable Object]"}).output
            == "[Unserializable Object]"
        )

    def test_defaults_input_and_output_to_none(self):
        t = TraceRead(**_TRACE_READ_DEFAULTS)
        assert t.input is None
        assert t.output is None

    def test_should_accept_dict_input(self):
        trace = TraceRead(**{**_TRACE_READ_DEFAULTS, "input": {"key": "value"}})
        assert trace.input == {"key": "value"}

    def test_should_accept_dict_output(self):
        trace = TraceRead(**{**_TRACE_READ_DEFAULTS, "output": {"result": 1}})
        assert trace.output == {"result": 1}

    def test_should_accept_none_input(self):
        trace = TraceRead(**{**_TRACE_READ_DEFAULTS, "input": None})
        assert trace.input is None

    def test_should_accept_none_output(self):
        trace = TraceRead(**{**_TRACE_READ_DEFAULTS, "output": None})
        assert trace.output is None

    def test_should_accept_unserializable_sentinel_as_input(self):
        trace = TraceRead(**{**_TRACE_READ_DEFAULTS, "input": "[Unserializable Object]"})
        assert trace.input == "[Unserializable Object]"

    def test_should_accept_unserializable_sentinel_as_output(self):
        trace = TraceRead(**{**_TRACE_READ_DEFAULTS, "output": "[Unserializable Object]"})
        assert trace.output == "[Unserializable Object]"

    def test_should_accept_arbitrary_string_as_input(self):
        trace = TraceRead(**{**_TRACE_READ_DEFAULTS, "input": "plain string"})
        assert trace.input == "plain string"

    def test_should_accept_arbitrary_string_as_output(self):
        trace = TraceRead(**{**_TRACE_READ_DEFAULTS, "output": "plain string"})
        assert trace.output == "plain string"

    def test_should_default_input_and_output_to_none(self):
        trace = TraceRead(**_TRACE_READ_DEFAULTS)
        assert trace.input is None
        assert trace.output is None
