import ast
from pathlib import Path

WORKSPACE_MODEL_PATH = Path(__file__).parents[5] / "services" / "database" / "models" / "workspace" / "model.py"
MIGRATION_DIRECTORY = Path(__file__).parents[5] / "alembic" / "versions"
REQUIRED_WORKSPACE_RUN_INDEXES = {
    "ix_workspace_run_flow_id_created_at",
    "ix_workspace_run_tenant_id_created_at",
    "ix_workspace_run_parent_run_id_lookup",
    "ix_workspace_run_status",
    "ix_workspace_run_created_by_created_at",
}


def _workspace_model_tables_and_indexes() -> tuple[set[str], set[str]]:
    tables = set()
    indexes = set()
    tree = ast.parse(WORKSPACE_MODEL_PATH.read_text())
    for class_node in (node for node in tree.body if isinstance(node, ast.ClassDef)):
        table_name = None
        for node in class_node.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "__tablename__" for target in node.targets
            ):
                table_name = ast.literal_eval(node.value)
                tables.add(table_name)
            elif isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "__table_args__" for target in node.targets
            ):
                for index_call in node.value.elts:
                    indexes.add(ast.literal_eval(index_call.args[0]))
            elif (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and isinstance(node.value, ast.Call)
            ):
                if any(keyword.arg == "index" and ast.literal_eval(keyword.value) for keyword in node.value.keywords):
                    indexes.add(f"ix_{table_name}_{node.target.id}")

    return tables, indexes


def _migration_tables_and_indexes() -> tuple[set[str], set[str]]:
    tables = set()
    indexes = set()
    for migration_path in MIGRATION_DIRECTORY.glob("*.py"):
        tree = ast.parse(migration_path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute) or not node.args:
                continue
            if node.func.attr == "create_table" and isinstance(node.args[0], ast.Constant):
                tables.add(node.args[0].value)
            elif node.func.attr == "create_index" and isinstance(node.args[0], ast.Constant):
                indexes.add(node.args[0].value)
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "_TABLE_INDEXES" for target in node.targets
            ):
                table_indexes = ast.literal_eval(node.value)
                indexes.update(
                    index_name for table_indexes in table_indexes.values() for index_name, _ in table_indexes
                )

    return tables, indexes


def test_every_workspace_table_has_create_table_migration_entry():
    workspace_tables, _ = _workspace_model_tables_and_indexes()
    migrated_tables, _ = _migration_tables_and_indexes()

    assert workspace_tables <= migrated_tables


def test_every_workspace_model_index_has_create_index_migration_entry():
    _, workspace_indexes = _workspace_model_tables_and_indexes()
    _, migrated_indexes = _migration_tables_and_indexes()

    assert workspace_indexes <= migrated_indexes


def test_workspace_run_required_indexes_have_create_index_migration_entries():
    _, migrated_indexes = _migration_tables_and_indexes()

    assert migrated_indexes >= REQUIRED_WORKSPACE_RUN_INDEXES
