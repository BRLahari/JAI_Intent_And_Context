# RBAC V1 Development Notes

## Scope and placement

RBAC V1 keeps cross-user authorization out of the legacy owner-only workflow routes. The backend implementation lives under `src/rbac/backend/` and is mounted into the existing API only once, from the base router. The frontend implementation lives under `src/rbac/frontend/` and is exposed to the existing app through small adapters in `src/frontend/src/`.

The intent is to make every shared/group workflow capability explicit:

- Legacy flow, project, monitor, and helper routes keep their owner-only semantics.
- Cross-user reads, workflow assignment, distribution/copy, redaction, and audit are available only through `/api/v1/groups...` RBAC routes.
- RBAC routes authenticate with browser/session credentials only and reject API-key credentials even when a valid session cookie is also present.

## Backend module map

| Area | Files | Responsibility |
| --- | --- | --- |
| Models | `src/rbac/backend/models/` | SQLModel tables for roles, groups, memberships, permissions, workflow assignments, distribution records, distribution targets, and audit logs. |
| Schemas | `src/rbac/backend/schemas/` | Request/response contracts for RBAC routes. Keep response payloads minimal and avoid leaking sensitive owner-only data. |
| API dependencies | `src/rbac/backend/api/deps.py` | Session-only current-user dependency. It rejects `x-api-key` in headers/query params and rejects API-key JWT credentials. |
| Router | `src/rbac/backend/api/groups.py` | The `/groups` route tree for group management, memberships, permissions, workflow assignment, cross-user workflow reads, distribution, received-workflow markers, and audit. |
| CRUD | `src/rbac/backend/crud/` | Narrow persistence helpers that do not decide authorization policy. |
| Services | `src/rbac/backend/services/` | Authorization, group/member/permission policy, workflow reads, sanitization/redaction, distribution copy behavior, and audit writes. |
| Tests | `src/rbac/backend/tests/` | Backend service/API coverage for session-only auth, role boundaries, assignments, redaction, distribution, audit, and owner-only compatibility. |

The only Langflow base integration points are:

1. `src/backend/base/langflow/api/router.py` imports and includes the RBAC groups router.
2. `src/backend/base/langflow/services/database/models/__init__.py` imports the RBAC SQLModel classes so SQLModel metadata and Alembic discovery can see the tables.
3. `src/backend/base/langflow/alembic/versions/b8c7d6e5f4a3_add_rbac_v1_tables.py` creates the RBAC V1 tables and seeds the system roles.

## Route contract

The RBAC router is mounted under `/api/v1/groups` and owns these workflows:

- Group create/list/detail/update/disable.
- User search for superusers or active group managers.
- Member add/remove/role-change with OWNER/ADMIN/USER boundaries.
- Group permission list/update.
- Workflow assignment and unassignment.
- Cross-user workflow detail/messages/logs/history/project reads with redaction.
- Workflow distribution copy and received-workflow marker reads.
- Group-scoped and global RBAC audit reads.

When adding a new shared capability, add it to this route tree rather than changing owner-only routes in `src/backend/base/langflow/api/v1/flows.py`, `flows_helpers.py`, `projects.py`, or `monitor.py`.

## Session-only authentication

RBAC management and shared workflow routes must depend on `get_current_active_rbac_user` from `src/rbac/backend/api/deps.py`. Do not replace it with the normal API-key-aware current-user dependency.

The dependency rejects:

- `x-api-key` header credentials.
- `x-api-key` query parameter credentials.
- API-key typed JWT bearer tokens.
- Invalid bearer tokens.

This prevents API keys from becoming a cross-user management authority. Browser/session credentials are required for RBAC administration and shared workflow access. Treat the full RBAC route tree as session-only: API-key access is not supported for `/api/v1/groups`, `/api/v1/groups/capabilities`, group-page APIs, shared workflow reads, distribution, received-workflow markers, or RBAC audit routes.

## Authorization rules

RBAC V1 uses three system roles:

- `OWNER`: can manage the group, permissions, workflow assignments, distributions, audit for managed groups, and USER/ADMIN membership boundaries. Owners cannot remove or downgrade the last active owner.
- `ADMIN`: can manage USER members and shared workflow operations allowed by group permissions. Admins cannot create owners/admins, remove owners/admins, or edit owner/admin roles.
- `USER`: can consume assigned workflows according to enabled group permissions, but cannot manage group structure.

Superusers retain global RBAC management capability. Disabled groups and inactive memberships do not grant access.

### `/groups` and `/groups/capabilities` management-page semantics

`GET /api/v1/groups` is intentionally a management-page listing for superusers and active group managers, not a list of every group a user belongs to:

- Superusers can list all enabled groups. With `include_disabled=true`, superusers can also see disabled groups. Superuser response rows include the stable frontend role fields `current_user_role` and `membership_role` only when the superuser also has an active membership in that group; otherwise both fields are `null`.
- Non-superusers see only enabled groups where they have an active `OWNER` or `ADMIN` membership and the group has enabled `Group:Read` permission. Plain `USER` memberships are excluded from `/groups` so a user-only member does not get group-management page visibility.
- Non-superusers passing `include_disabled=true` receive `403 Forbidden`; they never see disabled groups from `/groups`, even when they still have an active `OWNER` or `ADMIN` membership. Disabled group detail, members, permissions, workflow, distribution, and audit page APIs are likewise hidden from non-superusers.
- `GroupResponse` rows must keep the stable role fields `current_user_role` and `membership_role` for the frontend guard. These fields are strings containing the active membership role name (`OWNER`, `ADMIN`, or `USER`) when applicable, not nested role objects.

`GET /api/v1/groups/capabilities` is the lightweight session-only guard endpoint for opening the group page. It returns the current session user's aggregate page capability without returning group rows: `can_access_group_page` is true for superusers or users with at least one active enabled-group `OWNER`/`ADMIN` membership; `is_superuser` mirrors superuser status; `managed_group_count` counts all groups for superusers and distinct manageable enabled groups for non-superusers; `roles` is `["SUPERUSER"]` for superusers or the sorted active manageable role names (`OWNER`/`ADMIN`) for non-superusers. Plain `USER` memberships return `can_access_group_page: false`, `managed_group_count: 0`, and an empty `roles` list.

### Permission-row enforcement

Shared workflow and group-page operations require enabled `UserGroupPermission` rows in addition to role membership and active group/assignment checks. Superusers bypass permission rows but still respect enabled-group and active-assignment boundaries for workflow reads. OWNER/ADMIN members must have enabled rows for these operations:

- `Workflow:Read` gates group workflow detail reads and the broader group workflow page surface.
- `Workflow:ViewMessages` gates workflow message reads.
- `Workflow:ViewLogs` gates workflow log reads.
- `Workflow:ViewHistory` gates workflow history reads.
- `Workflow:AssignToGroup` gates workflow assign/unassign operations.
- `Workflow:Distribute` gates workflow distribution/copy operations.
- `Project:ReadLinked` gates linked project/folder reads for an assigned workflow.
- `Group:Read` gates OWNER/ADMIN access to group page APIs such as group detail, members, permissions, workflows, distributions, and audit.
- `Group:ManageMembers` gates membership creation, removal, and role changes, subject to the OWNER/ADMIN boundary rules above.

## Redaction and distribution

Cross-user workflow reads must pass through RBAC workflow-read services and sanitizer logic before returning data. Owner reads through legacy owner-only routes are unchanged and keep full owner-visible data.

Langflow field/template input objects are sanitized by replacing only the secret-bearing `value` field while preserving non-secret metadata such as `name`, `display_name`, `password`, and `load_from_db`. A field object is treated as secret when its `password` field is `true`, when its `type` is `password`, when identifier metadata such as `name`, `field_name`, `key`, `id`, or `display_name` is a sensitive key such as `OPENAI_API_KEY`, or when that identifier has a sensitive suffix such as `_token` or `_secret`. Plain field controls with `password: false` and non-sensitive identifiers keep their `value` and keep the `password` flag unchanged. Cross-user reads mask secret values as `******` and preserve `variables` / `variable_reference` metadata for display. Distribution copies clear secret values to `null` and remove `variables` / `variable_reference` from secret field objects so copied workflows do not retain source-user variable bindings.

Distribution copy always sanitizes secrets in the target copy. A request that attempts to disable sanitization must not bypass redaction. Copied workflow data clears secret values to `null`, strips `variables` and `variable_reference` from secret Langflow field/template objects, and preserves non-secret field metadata so the recipient can see the shape of the workflow without inheriting the source user's credentials or variable bindings. Distribution records preserve status for each target so partial failures are auditable without blocking successful recipients.

Distribution target selection is explicit. A request must choose exactly one target mode: `all_active_members=true` or a non-empty `target_user_ids` list. Empty JSON does not imply broadcast. `all_active_members=true` distributes only to active members of the enabled group, excludes inactive memberships, and excludes the distributing actor by default so users do not receive a redundant copy of their own workflow. It may be paired with an empty `target_user_ids` list because the boolean flag is the explicit broadcast signal. Ambiguous or empty targeting is rejected: omit both `all_active_members` and `target_user_ids`, pass an empty `target_user_ids` list without `all_active_members=true`, or combine `all_active_members=true` with one or more explicit `target_user_ids`, and the request fails validation instead of guessing recipient intent.

Distribution also assigns the source workflow to the group by default before creating recipient copies. `auto_assign_source_to_group` defaults to `true`; the service creates or reactivates the source workflow's group assignment when needed and leaves an already-active assignment unchanged. Set `auto_assign_source_to_group=false` only when the caller has intentionally pre-managed assignment state and wants distribution to avoid changing it.

## Audit behavior

RBAC writes auditable events for group management, membership changes, permission changes, workflow assignment changes, cross-user workflow reads, and distribution. Audit metadata is sanitized before persistence. Global audit listing is available to superusers; group owners/admins can read audit scoped to groups they manage.

Distribution writes audit entries for both the parent operation and the per-recipient target rows. A successful distribution operation records `WorkflowDistributed` with sanitized metadata describing the source workflow, group, distributor, target mode, and target counts. Each created distribution-target row records `WorkflowDistributionTargetCreated` so recipient-level status can be reconstructed even when other targets fail. When default source auto-assignment creates or reactivates the source workflow assignment, that side effect records the normal assignment audit event, `WorkflowAssignedToGroup`; no duplicate assignment audit is written when the source workflow was already actively assigned to the group.

## Migration notes

RBAC V1 uses one Alembic revision: `b8c7d6e5f4a3_add_rbac_v1_tables.py`.

Development checks for migration changes should include:

```bash
python - <<'PY'
import ast
from pathlib import Path
versions = Path('src/backend/base/langflow/alembic/versions')
revisions = {}
down_revisions = {}
for path in versions.glob('*.py'):
    tree = ast.parse(path.read_text())
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {'revision', 'down_revision'}:
                    values[target.id] = ast.literal_eval(node.value)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id in {'revision', 'down_revision'}:
            values[node.target.id] = ast.literal_eval(node.value)
    if 'revision' in values:
        revisions[values['revision']] = path.name
        down_revisions[values['revision']] = values.get('down_revision')
parents = set()
for down_revision in down_revisions.values():
    if isinstance(down_revision, (tuple, list)):
        parents.update(down_revision)
    elif down_revision:
        parents.add(down_revision)
heads = [revision for revision in revisions if revision not in parents]
print(heads)
PY
```

The expected result is a single Alembic head. If another migration lands concurrently, merge or rebase the RBAC revision so the repository does not ship multiple heads.

## Frontend module map

| Area | Files | Responsibility |
| --- | --- | --- |
| RBAC package | `src/rbac/frontend/` | API functions, hooks, types, guard, and group page UI. |
| Query adapter | `src/frontend/src/controllers/API/queries/rbac/index.ts` | Re-exports the RBAC frontend package through the existing frontend import convention. |
| Page adapter | `src/frontend/src/pages/GroupPage/index.tsx` | Lazy-route adapter for the RBAC group page. |
| App routes | `src/frontend/src/routes.tsx` | Adds `/groups` behind `RbacGroupPageGuard`. |
| Account menu | `src/frontend/src/components/core/appHeaderComponent/components/AccountMenu/index.tsx` | Shows the Groups menu item only when `useCanAccessGroupPage` reports access. |

Keep additional RBAC UI in `src/rbac/frontend/` unless a minimal adapter is necessary for the host app router, menu, or existing query import convention.

## Test expectations

Use focused backend and frontend tests for RBAC changes:

```bash
# from src/backend/base
../../../.venv/bin/python -m pytest ../../rbac/backend/tests -q

# from src/frontend
npm test -- --runInBand src/controllers/API/queries/rbac/__tests__/rbac-api.test.ts src/pages/GroupPage/__tests__/GroupPage.test.tsx src/components/core/appHeaderComponent/components/AccountMenu/__tests__/AccountMenu.test.tsx

# from src/frontend; selected after inspecting package.json scripts for the Biome lint/type gate
npm run lint:types -- src/controllers/API/queries/rbac src/pages/GroupPage src/components/core/appHeaderComponent/components/AccountMenu ../../src/rbac/frontend

# from src/backend/base/langflow; validates single Alembic head, upgrade-to-head, and phantom-diff/autogenerate status
../../../../.venv/bin/alembic heads && LANGFLOW_DATABASE_URL=sqlite:////tmp/jai-rbac-alembic-$(date +%s).db ../../../../.venv/bin/alembic upgrade head && LANGFLOW_DATABASE_URL=sqlite:////tmp/jai-rbac-alembic-check-$(date +%s).db ../../../../.venv/bin/alembic check
```

Pass results recorded on 2026-06-13 against commit `35df4663`:

- Backend pytest from `src/backend/base`: `../../../.venv/bin/python -m pytest ../../rbac/backend/tests -q` passed with 132 passed and 6 warnings in 45.21s.
- Frontend Jest from `src/frontend`: `npm test -- --runInBand src/controllers/API/queries/rbac/__tests__/rbac-api.test.ts src/pages/GroupPage/__tests__/GroupPage.test.tsx src/components/core/appHeaderComponent/components/AccountMenu/__tests__/AccountMenu.test.tsx` passed with 3 suites and 67 tests passing in 4.219s.
- Frontend lint/type gate from `src/frontend`: `npm run lint:types -- src/controllers/API/queries/rbac src/pages/GroupPage src/components/core/appHeaderComponent/components/AccountMenu ../../src/rbac/frontend` passed with Biome checking 27 files and no fixes applied.
- Alembic migration validation from `src/backend/base/langflow`: `../../../../.venv/bin/alembic heads && LANGFLOW_DATABASE_URL=sqlite:////tmp/jai-rbac-alembic-$(date +%s).db ../../../../.venv/bin/alembic upgrade head && LANGFLOW_DATABASE_URL=sqlite:////tmp/jai-rbac-alembic-check-$(date +%s).db ../../../../.venv/bin/alembic check` passed; `heads` reported only `b8c7d6e5f4a3 (head)`, `upgrade head` completed on a fresh SQLite database, and `check` reported no new upgrade operations detected.

For dependency-managed CI parity, prefer `uv run pytest ...` once package build dependencies are available. If local package build dependencies cannot be fetched, run the already-created virtualenv command and note the environment limitation.


### Alembic graph verification on 2026-06-13

Commands were run from `src/backend/base` using the project Alembic working directory at `src/backend/base/langflow`. The Microsoft connector migration declares the expected revision:

```text
$ ../../../.venv/bin/python - <<'PY'
from pathlib import Path
p = Path('langflow/alembic/versions/9f2a1b6c3d4e_add_microsoft_connector_tables.py')
ns = {}
exec(p.read_text(), ns)
print(ns['revision'])
PY
9f2a1b6c3d4e
```

`alembic heads` reported a single head:

```text
$ cd langflow && ../../../../.venv/bin/alembic -c alembic.ini heads
/workspace/JAI/.venv/lib/python3.14/site-packages/langchain_core/utils/pydantic.py:41: UserWarning: Core Pydantic V1 functionality isn't compatible with Python 3.14 or greater.
  from pydantic.v1 import BaseModel as BaseModelV1
b8c7d6e5f4a3 (head)
```

`alembic history --verbose` confirmed the RBAC revision is the only head, with the Microsoft connector revision as its parent and the workspace revision as the Microsoft connector parent:

```text
$ cd langflow && ../../../../.venv/bin/alembic -c alembic.ini history --verbose
/workspace/JAI/.venv/lib/python3.14/site-packages/langchain_core/utils/pydantic.py:41: UserWarning: Core Pydantic V1 functionality isn't compatible with Python 3.14 or greater.
  from pydantic.v1 import BaseModel as BaseModelV1
Rev: b8c7d6e5f4a3 (head)
Parent: 9f2a1b6c3d4e
Path: /workspace/JAI/src/backend/base/langflow/alembic/versions/b8c7d6e5f4a3_add_rbac_v1_tables.py

    Add RBAC V1 tables

    Revision ID: b8c7d6e5f4a3
    Revises: 9f2a1b6c3d4e
    Create Date: 2026-06-12 00:00:00.000000

    Phase: EXPAND

Rev: 9f2a1b6c3d4e
Parent: e7c4b1a9d2f6
Path: /workspace/JAI/src/backend/base/langflow/alembic/versions/9f2a1b6c3d4e_add_microsoft_connector_tables.py

    Add Microsoft connector tables

    Revision ID: 9f2a1b6c3d4e
    Revises: e7c4b1a9d2f6
    Create Date: 2026-06-05 23:22:00.000000

    Phase: EXPAND

Rev: e7c4b1a9d2f6
Parent: a4f9c2d8e1b3
Path: /workspace/JAI/src/backend/base/langflow/alembic/versions/e7c4b1a9d2f6_add_workspace_tables.py
```

`alembic upgrade head` completed against a fresh SQLite database (`src/backend/base/langflow/langflow.db` removed before the command). The command emitted the expected migration chain ending at RBAC V1:

```text
$ cd langflow && rm -f langflow.db && ../../../../.venv/bin/alembic -c alembic.ini upgrade head
/workspace/JAI/.venv/lib/python3.14/site-packages/langchain_core/utils/pydantic.py:41: UserWarning: Core Pydantic V1 functionality isn't compatible with Python 3.14 or greater.
  from pydantic.v1 import BaseModel as BaseModelV1
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
...
INFO  [alembic.runtime.migration] Running upgrade a4f9c2d8e1b3 -> e7c4b1a9d2f6, Add workspace tables
DEBUG [alembic.runtime.migration] update a4f9c2d8e1b3 to e7c4b1a9d2f6
INFO  [alembic.runtime.migration] Running upgrade e7c4b1a9d2f6 -> 9f2a1b6c3d4e, Add Microsoft connector tables
DEBUG [alembic.runtime.migration] update e7c4b1a9d2f6 to 9f2a1b6c3d4e
INFO  [alembic.runtime.migration] Running upgrade 9f2a1b6c3d4e -> b8c7d6e5f4a3, Add RBAC V1 tables
DEBUG [alembic.runtime.migration] update 9f2a1b6c3d4e to b8c7d6e5f4a3
```

`alembic check` was run against the freshly upgraded SQLite database and reported no pending upgrade operations:

```text
$ cd langflow && ../../../../.venv/bin/alembic -c alembic.ini check
/workspace/JAI/.venv/lib/python3.14/site-packages/langchain_core/utils/pydantic.py:41: UserWarning: Core Pydantic V1 functionality isn't compatible with Python 3.14 or greater.
  from pydantic.v1 import BaseModel as BaseModelV1
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.schemas
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.tables
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.types
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.constraints
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.defaults
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.comments
/workspace/JAI/src/backend/base/langflow/alembic/env.py:118: SAWarning: WARNING: SQL-parsed foreign key constraint '('user_id', 'user', 'id')' could not be located in PRAGMA foreign_keys for table file
  context.run_migrations()
/workspace/JAI/.venv/lib/python3.14/site-packages/alembic/ddl/impl.py:851: UserWarning: autogenerate skipping metadata-specified expression-based index 'ix_message_session_metadata_user'; dialect 'sqlite' under SQLAlchemy 2.0.50 can't reflect these indexes so they can't be compared
  util.warn(
/workspace/JAI/.venv/lib/python3.14/site-packages/alembic/ddl/impl.py:851: UserWarning: autogenerate skipping metadata-specified expression-based index 'ix_message_session_metadata_tenant'; dialect 'sqlite' under SQLAlchemy 2.0.50 can't reflect these indexes so they can't be compared
  util.warn(
No new upgrade operations detected.
```

The focused migration pytest passed from `src/backend/base`:

```text
$ ../../../.venv/bin/python -m pytest ../tests/unit/alembic/test_migration_execution.py -q
...
=================== 9 passed, 4 skipped, 1 warning in 6.52s ====================
```
