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


_TABLE_REFERENCE_PATTERN = re.compile(r'\b(?:from|join)\s+([a-zA-Z_][\w."]*)', flags=re.IGNORECASE)


def _table_names(query: str) -> list[str]:
    """Return every table referenced by the query, in order of appearance, de-duplicated.

    Evidence must name every source an answer drew on. Matching only the first `FROM` -- as this
    did previously -- both under-reports joins and, worse, mis-reports when the first `FROM` in the
    text belongs to a subquery: `SELECT (SELECT count(*) FROM information_schema.columns ...) FROM
    information_schema.tables` recorded `columns` as the source when the answer came from `tables`.

    Known limitation: comma-separated table lists (`FROM a, b`) yield only `a`. Modern joins use the
    `JOIN` keyword, which is handled; legacy comma joins would need alias-aware parsing.
    """
    cleaned = _strip_sql_comments_and_literals(query or "")
    names: dict[str, str] = {}
    for match in _TABLE_REFERENCE_PATTERN.finditer(cleaned):
        # An opening parenthesis straight after the identifier means a set-returning function such
        # as generate_series(...), not a table.
        if cleaned[match.end() : match.end() + 1] == "(":
            continue
        name = match.group(1).strip('"')
        names.setdefault(name.lower(), name)
    return list(names.values())


def _first_table_name(query: str) -> str | None:
    """Return the first referenced table, or None. Retained for callers wanting a single name."""
    names = _table_names(query)
    return names[0] if names else None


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
        table_names = _table_names(self.query)
        base_metadata: dict[str, Any] = {"queryHash": _query_hash(self.query)}
        engine = getattr(self.db, "_engine", None) if self.db is not None else None
        if engine is not None:
            database = _safe_database_name(engine)
            if database:
                base_metadata["database"] = database
        # Node id, not a connection string. Answer-cache freshness checks need to reach
        # the same database this component read, and the URL is a secret that must never
        # enter evidence; the node id lets the probe resolve it from the flow's own
        # config through the normal variable service instead.
        node_id = getattr(self, "_id", None)
        if isinstance(node_id, str) and node_id.strip():
            base_metadata["nodeId"] = node_id.strip()
        if not table_names:
            # No resolvable table -- a function call or an expression-only select. Still record the
            # read, but do not invent a source name for it.
            emit_evidence_source_nowait(source_type="query", name=None, metadata=dict(base_metadata))
            return
        # One evidence source per table, so a joining or multi-part query names every source it
        # actually read rather than only the first one to appear in the text.
        for table_name in table_names:
            emit_evidence_source_nowait(
                source_type="table",
                name=table_name,
                metadata={**base_metadata, "table": table_name},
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
