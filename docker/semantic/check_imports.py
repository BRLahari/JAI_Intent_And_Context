"""Fail the image build if semantic dependencies cannot be imported."""
from importlib import import_module

for name in ("pydantic", "sqlglot", "great_expectations", "neo4j", "yaml", "psycopg", "httpx"):
    import_module(name)
    print(f"Semantic stack: {name} OK")
