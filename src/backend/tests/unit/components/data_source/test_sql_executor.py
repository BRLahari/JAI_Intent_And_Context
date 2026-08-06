import sqlite3
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from lfx.components.data_source.sql_executor import SQL_DATABASE_ENGINE_ARGS, SQLComponent
from lfx.schema import DataFrame, Message
from lfx.services.cache.utils import CacheMiss

from tests.base import ComponentTestBaseWithoutClient


class FakeSharedComponentCache:
    def __init__(self, values=None):
        self.values = values or {}

    def get(self, key):
        return self.values.get(key, CacheMiss())

    def set(self, key, value):
        self.values[key] = value


class TestSQLComponent(ComponentTestBaseWithoutClient):
    @pytest.fixture
    def test_db(self):
        """Fixture that creates a temporary SQLite database for testing."""
        test_data_dir = Path(__file__).parent.parent.parent.parent / "data"
        db_path = test_data_dir / "test.db"
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS test (
                id INTEGER PRIMARY KEY,
                name TEXT
            )
        """)
        cursor.execute("""
            INSERT INTO test (id, name)
            VALUES (1, 'name_test')
        """)
        conn.commit()
        conn.close()
        yield str(db_path)

        Path(db_path).unlink()

    @pytest.fixture
    def component_class(self):
        """Return the component class to test."""
        return SQLComponent

    @pytest.fixture
    def default_kwargs(self, test_db):
        """Return the default kwargs for the component."""
        return {
            "database_url": f"sqlite:///{test_db}",
            "query": "SELECT * FROM test",
            "include_columns": True,
            "add_error": False,
        }

    @pytest.fixture
    def file_names_mapping(self):
        """Return an empty list since this component doesn't have version-specific files."""
        return []

    def test_successful_query_with_columns(self, component_class: type[SQLComponent], default_kwargs):
        """Test a successful SQL query with columns included."""
        component = component_class(**default_kwargs)

        result = component.build_component()

        assert isinstance(result, Message)
        assert isinstance(result.text, str)
        assert result.text == "[{'id': 1, 'name': 'name_test'}]"

    def test_successful_query_without_columns(self, component_class: type[SQLComponent], default_kwargs):
        """Test a successful SQL query without columns included."""
        default_kwargs["include_columns"] = False
        component = component_class(**default_kwargs)

        result = component.build_component()

        assert isinstance(result, Message)
        assert isinstance(result.text, str)
        assert result.text == "[(1, 'name_test')]"
        assert component.status == "[(1, 'name_test')]"
        assert component.query == "SELECT * FROM test"

    def test_query_error_with_add_error(self, component_class: type[SQLComponent], default_kwargs):
        """Test a SQL query that raises an error with add_error=True."""
        default_kwargs["add_error"] = True
        default_kwargs["query"] = "SELECT * FROM non_existent_table"
        component = component_class(**default_kwargs)

        result = component.build_component()

        assert isinstance(result, Message)
        assert isinstance(result.text, str)
        assert "no such table: non_existent_table" in result.text
        assert "Error:" in result.text
        assert "Query: SELECT * FROM non_existent_table" in result.text

    def test_run_sql_query(self, component_class: type[SQLComponent], default_kwargs):
        """Test building a DataFrame from a SQL query."""
        component = component_class(**default_kwargs)

        result = component.run_sql_query()

        assert isinstance(result, DataFrame)
        assert len(result) == 1
        assert "id" in result.columns
        assert "name" in result.columns
        assert result.iloc[0]["id"] == 1
        assert result.iloc[0]["name"] == "name_test"

    def test_maybe_create_db_reuses_cached_database(self, component_class: type[SQLComponent], default_kwargs):
        """Test cached database reuse without creating a new engine."""
        cached_db = Mock()
        cache = FakeSharedComponentCache({default_kwargs["database_url"]: cached_db})
        component = component_class(**default_kwargs)
        component._shared_component_cache = cache

        with patch("lfx.components.data_source.sql_executor.SQLDatabase.from_uri") as mock_from_uri:
            component.maybe_create_db()

        assert component.db is cached_db
        mock_from_uri.assert_not_called()

    def test_maybe_create_db_enables_pool_pre_ping(self, component_class: type[SQLComponent], default_kwargs):
        """Test new cached databases validate stale pooled connections on checkout."""
        created_db = Mock()
        cache = FakeSharedComponentCache()
        component = component_class(**default_kwargs)
        component._shared_component_cache = cache

        with patch(
            "lfx.components.data_source.sql_executor.SQLDatabase.from_uri",
            return_value=created_db,
        ) as mock_from_uri:
            component.maybe_create_db()

        mock_from_uri.assert_called_once_with(default_kwargs["database_url"], engine_args=SQL_DATABASE_ENGINE_ARGS)
        assert component.db is created_db
        assert cache.values[default_kwargs["database_url"]] is created_db

    def test_first_table_name_ignores_literals_and_comments(self):
        from lfx.components.data_source.sql_executor import _first_table_name

        query = """
            SELECT 'from payroll' AS note
            -- from salaries
            /* from bonuses */
            FROM public.employees
        """

        assert _first_table_name(query) == "public.employees"

    def test_table_names_records_every_source_a_query_reads(self):
        """Evidence must name every table an answer drew on, not just the first in the text.

        Regression: matching only the first `FROM` mis-reported the source whenever a correlated
        subquery appeared before the outer `FROM`. A catalog query recorded
        `information_schema.columns` while the answer actually came from `information_schema.tables`
        -- not merely incomplete, but naming a table that was not the source.
        """
        from lfx.components.data_source.sql_executor import _table_names

        subquery_before_from = """
            SELECT t.table_name,
                   (SELECT COUNT(*) FROM information_schema.columns c
                     WHERE c.table_name = t.table_name) AS column_count
            FROM information_schema.tables t
        """
        assert _table_names(subquery_before_from) == [
            "information_schema.columns",
            "information_schema.tables",
        ]

        assert _table_names("SELECT * FROM orders o LEFT JOIN items i ON 1=1 JOIN suppliers s ON 1=1") == [
            "orders",
            "items",
            "suppliers",
        ]
        # Repeated references collapse to one source, case-insensitively.
        assert _table_names("SELECT * FROM t1 JOIN T1 ON 1=1") == ["t1"]
        # Set-returning functions are not tables, and an expression-only select reads nothing.
        assert _table_names("SELECT * FROM generate_series(1, 10)") == []
        assert _table_names("SELECT 1") == []
        # Literals and comments still cannot inject a source name.
        assert _table_names("SELECT 'copied from nowhere' AS note FROM real_table") == ["real_table"]

    def test_sql_component_emits_sanitized_evidence_with_workspace_context(
        self, component_class: type[SQLComponent], default_kwargs
    ):
        """Successful SQL execution records only safe query metadata in workspace context."""
        import asyncio

        from lfx.observability.workspace import (
            WorkspaceObservationContext,
            set_workspace_observation_recorder,
            workspace_observation_context,
        )

        class Recorder:
            def __init__(self) -> None:
                self.evidence = []

            async def record_evidence_source(self, context: WorkspaceObservationContext, observation) -> None:
                self.evidence.append((context, observation))

        async def run() -> Recorder:
            recorder = Recorder()
            with workspace_observation_context(run_id="run-1"):
                async with set_workspace_observation_recorder(recorder):
                    component = component_class(**default_kwargs)
                    await asyncio.to_thread(component.build_component)
                    await asyncio.sleep(0.01)
            return recorder

        recorder = asyncio.run(run())

        assert len(recorder.evidence) == 1
        _context, observation = recorder.evidence[0]
        assert observation.source_type == "table"
        assert observation.name == "test"
        assert observation.metadata["table"] == "test"
        assert "database" not in observation.metadata
        assert "queryHash" in observation.metadata
        assert default_kwargs["query"] not in observation.metadata.values()
        assert "sql" not in {key.lower() for key in observation.metadata}

    def test_run_sql_query_emits_sanitized_evidence_with_workspace_context(
        self, component_class: type[SQLComponent], default_kwargs
    ):
        """The run_sql_query tool path records table evidence with a query hash and no raw SQL."""
        import asyncio

        from lfx.observability.workspace import (
            WorkspaceObservationContext,
            set_workspace_observation_recorder,
            workspace_observation_context,
        )

        class Recorder:
            def __init__(self) -> None:
                self.evidence = []

            async def record_evidence_source(self, context: WorkspaceObservationContext, observation) -> None:
                self.evidence.append((context, observation))

        async def run() -> Recorder:
            recorder = Recorder()
            with workspace_observation_context(run_id="run-sql-tool"):
                async with set_workspace_observation_recorder(recorder):
                    component = component_class(**default_kwargs)
                    result = await asyncio.to_thread(component.run_sql_query)
                    assert isinstance(result, DataFrame)
            return recorder

        recorder = asyncio.run(run())

        assert len(recorder.evidence) == 1
        _context, observation = recorder.evidence[0]
        assert observation.source_type == "table"
        assert observation.name == "test"
        assert observation.metadata["table"] == "test"
        assert "queryHash" in observation.metadata
        assert default_kwargs["query"] not in observation.metadata.values()
        assert "sql" not in {key.lower() for key in observation.metadata}

    def test_sql_component_without_workspace_context_is_unchanged(
        self, component_class: type[SQLComponent], default_kwargs
    ):
        """Outside workspace context, SQL behavior remains unchanged and records nothing."""
        component = component_class(**default_kwargs)

        result = component.build_component()

        assert isinstance(result, Message)
        assert result.text == "[{'id': 1, 'name': 'name_test'}]"
