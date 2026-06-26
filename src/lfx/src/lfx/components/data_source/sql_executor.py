import hashlib
import re
from typing import TYPE_CHECKING, Any

from langchain_community.utilities import SQLDatabase
from sqlalchemy.exc import SQLAlchemyError

from lfx.custom.custom_component.component_with_cache import ComponentWithCache
from lfx.io import BoolInput, MessageTextInput, MultilineInput, Output
from lfx.observability.workspace import emit_evidence_source_nowait
from lfx.schema.dataframe import DataFrame
from lfx.schema.message import Message
from lfx.services.cache.utils import CacheMiss

if TYPE_CHECKING:
    from sqlalchemy.engine import Result

SQL_DATABASE_ENGINE_ARGS = {"pool_pre_ping": True}


def _query_hash(query: str) -> str:
    return hashlib.sha256((query or "").encode()).hexdigest()


def _strip_sql_comments_and_literals(query: str) -> str:
    output: list[str] = []
    index = 0
    length = len(query)
    while index < length:
        char = query[index]
        next_char = query[index + 1] if index + 1 < length else ""
        if char == "'":
            output.append(" ")
            index += 1
            while index < length:
                if query[index] == "'":
                    if index + 1 < length and query[index + 1] == "'":
                        index += 2
                        continue
                    index += 1
                    break
                index += 1
            continue
        if char == "-" and next_char == "-":
            output.append(" ")
            index += 2
            while index < length and query[index] not in "\r\n":
                index += 1
            continue
        if char == "/" and next_char == "*":
            output.append(" ")
            index += 2
            while index + 1 < length and not (query[index] == "*" and query[index + 1] == "/"):
                index += 1
            index = min(index + 2, length)
            continue
        output.append(char)
        index += 1
    return "".join(output)


def _first_table_name(query: str) -> str | None:
    match = re.search(
        r'\bfrom\s+([a-zA-Z_][\w."]*)', _strip_sql_comments_and_literals(query or ""), flags=re.IGNORECASE
    )
    if not match:
        return None
    return match.group(1).strip('"')


def _safe_database_name(engine: Any) -> str | None:
    url = getattr(engine, "url", None)
    database = getattr(url, "database", None)
    if not database:
        return None
    driver_name = str(getattr(url, "drivername", "")).lower()
    database_name = str(database)
    if driver_name.startswith("sqlite") or database_name.startswith(("/", "\\")) or ":\\" in database_name:
        return None
    return database_name


class SQLComponent(ComponentWithCache):
    """A sql component."""

    display_name = "SQL Database"
    description = (
        "Executes SQL queries on SQLAlchemy-compatible databases. "
        "When an agent needs database facts, it must call the exact tool `run_sql_query` with a concrete SELECT query."
    )
    documentation: str = "https://docs.langflow.org/sql-database"
    icon = "database"
    name = "SQLComponent"
    metadata = {"keywords": ["sql", "database", "query", "db", "fetch"]}

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.db: SQLDatabase = None

    def maybe_create_db(self):
        if self.database_url != "":
            if self._shared_component_cache:
                cached_db = self._shared_component_cache.get(self.database_url)
                if not isinstance(cached_db, CacheMiss):
                    self.db = cached_db
                    return
                self.log("Connecting to database")
            try:
                self.db = SQLDatabase.from_uri(self.database_url, engine_args=SQL_DATABASE_ENGINE_ARGS)
            except Exception as e:
                msg = f"An error occurred while connecting to the database: {e}"
                raise ValueError(msg) from e
            if self._shared_component_cache:
                self._shared_component_cache.set(self.database_url, self.db)

    inputs = [
        MessageTextInput(name="database_url", display_name="Database URL", required=True),
        MultilineInput(name="query", display_name="SQL Query", tool_mode=True, required=True),
        BoolInput(name="include_columns", display_name="Include Columns", value=True, tool_mode=True, advanced=True),
        BoolInput(
            name="add_error",
            display_name="Add Error",
            value=False,
            tool_mode=True,
            info="If True, the error will be added to the result",
            advanced=True,
        ),
    ]

    outputs = [
        Output(
            display_name="run_sql_query",
            name="run_sql_query",
            method="run_sql_query",
            info=(
                "Call `run_sql_query` to execute a concrete SELECT query and return database rows. "
                "Use this after policy approval when the user asks for SQL/customer table evidence."
            ),
        ),
    ]

    def build_component(
        self,
    ) -> Message:
        error = None
        self.maybe_create_db()
        try:
            result = self.db.run(self.query, include_columns=self.include_columns)
            self.status = result
            self._emit_query_evidence()
        except SQLAlchemyError as e:
            msg = f"An error occurred while running the SQL Query: {e}"
            self.log(msg)
            result = str(e)
            self.status = result
            error = repr(e)

        if self.add_error and error is not None:
            result = f"{result}\n\nError: {error}\n\nQuery: {self.query}"
        elif error is not None:
            # Then we won't add the error to the result
            result = self.query

        return Message(text=result)

    def _emit_query_evidence(self) -> None:
        table_name = _first_table_name(self.query)
        metadata: dict[str, Any] = {"queryHash": _query_hash(self.query)}
        engine = getattr(self.db, "_engine", None) if self.db is not None else None
        if engine is not None:
            database = _safe_database_name(engine)
            if database:
                metadata["database"] = database
        if table_name:
            metadata["table"] = table_name
        emit_evidence_source_nowait(
            source_type="table" if table_name else "query",
            name=table_name,
            metadata=metadata,
        )

    def __execute_query(self) -> list[dict[str, Any]]:
        self.maybe_create_db()
        try:
            cursor: Result[Any] = self.db.run(self.query, fetch="cursor")
            rows = [x._asdict() for x in cursor.fetchall()]
            self._emit_query_evidence()
        except SQLAlchemyError as e:
            msg = f"An error occurred while running the SQL Query: {e}"
            self.log(msg)
            raise ValueError(msg) from e
        else:
            return rows

    def run_sql_query(self) -> DataFrame:
        result = self.__execute_query()
        df_result = DataFrame(result)
        self.status = df_result
        return df_result
