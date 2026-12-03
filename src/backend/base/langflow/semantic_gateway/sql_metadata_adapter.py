"""Read PostgreSQL metadata from the JAI Neo4j metadata graph."""

from urllib.parse import urlparse

import requests

from .sql_approval import fingerprint

from .sql_policy_builder import (
    MetadataTable,
    ValidatedMetadata,
    validate_identifier,
)


class MetadataAdapterError(ValueError):
    """Metadata retrieval or consistency validation failed."""


METADATA_QUERY = """
MATCH (t:JAI_MetaObject)
WHERE t.engine = $engine
  AND t.source = $source
  AND t.database = $database
  AND t.kind = 'table'
  AND (
      size($schemas) = 0
      OR t.schema IN $schemas
  )
OPTIONAL MATCH
    (t)-[:JAI_HAS_COLUMN]->(c:JAI_MetaColumn)
RETURN
    t.key AS table_key,
    t.schema AS schema_name,
    t.name AS table_name,
    t.synced_run AS table_sync,
    c.key AS column_key,
    c.name AS column_name,
    c.engine AS column_engine,
    c.source AS column_source,
    c.database AS column_database,
    c.synced_run AS column_sync,
    c.data_type AS data_type,
    c.ordinal AS ordinal
ORDER BY schema_name, table_name, ordinal
LIMIT $row_limit
"""


EXPECTED_FIELDS = (
    "table_key",
    "schema_name",
    "table_name",
    "table_sync",
    "column_key",
    "column_name",
    "column_engine",
    "column_source",
    "column_database",
    "column_sync",
    "data_type",
    "ordinal",
)


def convert_metadata(
    data: dict,
    *,
    tenant_id: str,
    source: str,
    database: str,
    schemas: tuple[str, ...] = (),
    max_rows: int = 50000,
) -> ValidatedMetadata:

    if tuple(data.get("fields", ())) != EXPECTED_FIELDS:
        raise MetadataAdapterError(
            "UNEXPECTED_METADATA_FIELDS"
        )

    rows = data.get("values")

    if not isinstance(rows, list) or not rows:
        raise MetadataAdapterError(
            "METADATA_NOT_FOUND"
        )

    if len(rows) > max_rows:
        raise MetadataAdapterError(
            "METADATA_ROW_LIMIT_EXCEEDED"
        )

    tables = {}
    synchronization_runs = set()
    column_keys = set()
    table_keys = {}

    for row in rows:

        if (
            not isinstance(row, list)
            or len(row) != len(EXPECTED_FIELDS)
        ):
            raise MetadataAdapterError(
                "INVALID_METADATA_ROW"
            )

        item = dict(zip(EXPECTED_FIELDS, row))

        for field in EXPECTED_FIELDS:

            if field == "ordinal":
                continue

            value = item[field]

            if not isinstance(value, str) or not value:
                raise MetadataAdapterError(
                    "INCOMPLETE_METADATA_ROW"
                )

        if (
            type(item["ordinal"]) is not int
            or item["ordinal"] < 1
        ):
            raise MetadataAdapterError(
                "INVALID_COLUMN_ORDINAL"
            )

        if (
            item["column_engine"] != "postgresql"
            or item["column_source"] != source
            or item["column_database"] != database
        ):
            raise MetadataAdapterError(
                "COLUMN_DATABASE_IDENTITY_MISMATCH"
            )

        if item["table_sync"] != item["column_sync"]:
            raise MetadataAdapterError(
                "TABLE_COLUMN_SYNC_MISMATCH"
            )

        synchronization_runs.add(
            item["table_sync"]
        )

        schema_name = item["schema_name"]
        table_name = item["table_name"]
        column_name = item["column_name"]

        for name in (
            schema_name,
            table_name,
            column_name,
        ):
            validate_identifier(name)

        if schemas and schema_name not in schemas:
            raise MetadataAdapterError(
                "UNEXPECTED_METADATA_SCHEMA"
            )

        key = (schema_name, table_name)

        existing_key = table_keys.get(key)

        if (
            existing_key is not None
            and existing_key != item["table_key"]
        ):
            raise MetadataAdapterError(
                "DUPLICATE_PHYSICAL_TABLE"
            )

        table_keys[key] = item["table_key"]

        table = tables.setdefault(
            key,
            {
                "columns": set(),
                "ordinals": set(),
            },
        )

        if (
            column_name in table["columns"]
            or item["ordinal"] in table["ordinals"]
            or item["column_key"] in column_keys
        ):
            raise MetadataAdapterError(
                "DUPLICATE_COLUMN_METADATA"
            )

        table["columns"].add(column_name)
        table["ordinals"].add(item["ordinal"])
        column_keys.add(item["column_key"])

    if len(synchronization_runs) != 1:
        raise MetadataAdapterError(
            "INCONSISTENT_METADATA_SNAPSHOT"
        )

    if schemas:

        returned_schemas = {
            schema_name
            for schema_name, _ in tables
        }

        if returned_schemas != set(schemas):
            raise MetadataAdapterError(
                "REQUESTED_SCHEMA_NOT_FOUND"
            )

    metadata_tables = tuple(
        MetadataTable(
            schema_name=schema_name,
            table_name=table_name,
            columns=frozenset(
                tables[(schema_name, table_name)]["columns"]
            ),
        )
        for schema_name, table_name in sorted(tables)
    )

    database_id = fingerprint({
        "engine": "postgresql",
        "source": source,
        "database": database,
    })

    metadata_version = fingerprint({
        "sync_run": next(iter(synchronization_runs)),
        "database_id": database_id,
        "rows": sorted(
            rows,
            key=lambda row: (
                row[1],
                row[2],
                row[11],
            ),
        ),
    })

    return ValidatedMetadata(
        tenant_id=tenant_id,
        database_id=database_id,
        metadata_version=metadata_version,
        dialect="postgres",
        tables=metadata_tables,
    )


def fetch_postgres_metadata(
    *,
    query_url: str,
    username: str,
    password: str,
    tenant_id: str,
    source: str,
    database: str,
    schemas: tuple[str, ...] = (),
    timeout: float = 30.0,
    max_rows: int = 50000,
) -> ValidatedMetadata:

    parsed = urlparse(query_url)

    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise MetadataAdapterError(
            "SECURE_NEO4J_URL_REQUIRED"
        )

    if not all((
        username,
        password,
        tenant_id,
        source,
        database,
    )):
        raise MetadataAdapterError(
            "MISSING_METADATA_CONFIGURATION"
        )

    if not 1 <= max_rows <= 100000:
        raise MetadataAdapterError(
            "INVALID_METADATA_ROW_LIMIT"
        )

    try:

        response = requests.post(
            query_url,
            auth=(username, password),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json={
                "statement": METADATA_QUERY,
                "parameters": {
                    "engine": "postgresql",
                    "source": source,
                    "database": database,
                    "schemas": list(schemas),
                    "row_limit": max_rows + 1,
                },
            },
            timeout=timeout,
            allow_redirects=False,
        )

        if response.status_code not in (200, 202):
            raise MetadataAdapterError(
                "NEO4J_METADATA_HTTP_ERROR"
            )

        payload = response.json()

    except (requests.RequestException, ValueError) as exc:

        raise MetadataAdapterError(
            "NEO4J_METADATA_REQUEST_FAILED"
        ) from exc

    if not isinstance(payload, dict):
        raise MetadataAdapterError(
            "INVALID_NEO4J_RESPONSE"
        )

    if payload.get("errors"):
        raise MetadataAdapterError(
            "NEO4J_METADATA_QUERY_FAILED"
        )

    data = payload.get("data")

    if not isinstance(data, dict):
        raise MetadataAdapterError(
            "INVALID_NEO4J_METADATA_PAYLOAD"
        )

    return convert_metadata(
        data,
        tenant_id=tenant_id,
        source=source,
        database=database,
        schemas=schemas,
        max_rows=max_rows,
    )
