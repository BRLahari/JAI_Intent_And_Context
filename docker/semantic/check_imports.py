"""Fail the image build if semantic dependencies cannot be imported."""
from importlib import import_module

for name in ("pydantic", "sqlglot", "great_expectations", "neo4j", "yaml", "psycopg", "httpx"):
    import_module(name)
    print(f"Semantic stack: {name} OK")

# Verify that uv installed the private VCS revisions, not PyPI wheels.
import json
from importlib.metadata import distribution

for name, repo, commit in (
    ("sqlglot", "JAI-sqlvalidator", "c891883e936dbeae7fb8af84ec96d43ac4dcbda0"),
    ("great-expectations", "JAI-ResultInspector", "e08d1a800c8b759c84b820e420f5699392c53a98"),
):
    origin = json.loads(distribution(name).read_text("direct_url.json") or "{}")
    expected = f"https://github.com/Srujan-DiagonalMatrix/{repo}.git"
    if origin.get("url", "").removesuffix(".git") != expected.removesuffix(".git") or origin.get("vcs_info", {}).get("commit_id") != commit:
        raise RuntimeError(f"Unexpected private source provenance for {name}")
    print(f"Private source verified: {repo}@{commit}")
