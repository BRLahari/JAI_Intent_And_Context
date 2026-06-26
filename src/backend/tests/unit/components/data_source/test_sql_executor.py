import sqlite3
from pathlib import Path

import pytest
from lfx.components.data_source.sql_executor import SQLComponent
from lfx.schema import DataFrame, Message

from tests.base import ComponentTestBaseWithoutClient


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

    def test_first_table_name_ignores_literals_and_comments(self):
        from lfx.components.data_source.sql_executor import _first_table_name

        query = """
            SELECT 'from payroll' AS note
            -- from salaries
            /* from bonuses */
            FROM public.employees
        """

        assert _first_table_name(query) == "public.employees"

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
