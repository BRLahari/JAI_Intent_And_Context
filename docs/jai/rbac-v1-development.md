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

`GET /api/v1/groups/capabilities` is the lightweight session-only guard endpoint for opening the group page. It returns the current session user's aggregate page capability without returning group rows: `can_access_group_page` is true for superusers or users with at least one active enabled-group `OWNER`/`ADMIN` membership whose group has an enabled `Group:Read` permission row; `is_superuser` mirrors superuser status; `managed_group_count` counts all groups for superusers and distinct manageable enabled groups for non-superusers; `roles` is `["SUPERUSER"]` for superusers or the sorted active manageable role names (`OWNER`/`ADMIN`) for non-superusers. Plain `USER` memberships return `can_access_group_page: false`, `managed_group_count: 0`, and an empty `roles` list.

### Permission-row enforcement

Shared workflow and group-page operations require enabled `UserGroupPermission` rows in addition to role membership and active group/assignment checks. Superusers bypass permission rows but still respect enabled-group and active-assignment boundaries for workflow reads. OWNER/ADMIN members must have enabled rows for these operations:

- `Workflow:Read` gates `GET /groups/{group_id}/workflows` and `GET /groups/{group_id}/workflows/{flow_id}`. It also covers the broader group workflow page surface.
- `Workflow:ViewMessages` gates workflow message reads.
- `Workflow:ViewLogs` gates workflow log reads.
- `Workflow:ViewHistory` gates workflow history reads.
- `Workflow:AssignToGroup` gates workflow assign/unassign operations.
- `Workflow:Distribute` gates workflow distribution/copy operations.
- `Project:ReadLinked` gates linked project/folder reads for an assigned workflow.
- `Group:Read` gates OWNER/ADMIN access to group page APIs such as group detail, members, permissions, workflows, distributions, and audit.
- `Group:ManageMembers` gates membership creation, removal, and role changes, subject to the OWNER/ADMIN boundary rules above.


### Enabled permission helper ownership

`src/rbac/backend/services/permissions.py` is the single implementation source for enabled group permission checks: it normalizes object/action values, verifies the group exists and is enabled, and requires an enabled `UserGroupPermission` row. `src/rbac/backend/services/authorization.py` should not duplicate that lookup logic; if compatibility exports remain there, they are thin wrappers around `permissions.py`.

## Redaction and distribution

Cross-user workflow reads must pass through RBAC workflow-read services and sanitizer logic before returning data. Owner reads through legacy owner-only routes are unchanged and keep full owner-visible data.

Langflow field/template input objects are sanitized by replacing only the secret-bearing `value` field while preserving non-secret metadata such as `name`, `display_name`, `password`, and `load_from_db`. A field object is treated as secret when its `password` field is `true`, when its `type` is `password`, when identifier metadata such as `name`, `field_name`, `key`, `id`, or `display_name` is a sensitive key such as `OPENAI_API_KEY`, or when that identifier has a sensitive suffix such as `_token` or `_secret`. Plain field controls with `password: false` and non-sensitive identifiers keep their `value` and keep the `password` flag unchanged. Cross-user reads mask secret values as `******` and preserve `variables` / `variable_reference` metadata for display. Distribution copies clear secret values to `null` and remove `variables` / `variable_reference` from secret field objects so copied workflows do not retain source-user variable bindings.

Distribution copy always sanitizes secrets in the target copy. A request that attempts to disable sanitization must not bypass redaction. Copied workflow data clears secret values to `null`, strips `variables` and `variable_reference` from secret Langflow field/template objects, and preserves non-secret field metadata so the recipient can see the shape of the workflow without inheriting the source user's credentials or variable bindings. Distribution records preserve status for each target so partial failures are auditable without blocking successful recipients.

Distribution target selection is explicit. A request must choose exactly one target mode: `all_active_members=true` or a non-empty `target_user_ids` list. Empty JSON does not imply broadcast. `all_active_members=true` distributes only to active members of the enabled group, excludes inactive memberships, and excludes the distributing actor by default so users do not receive a redundant copy of their own workflow. It may be paired with an empty `target_user_ids` list because the boolean flag is the explicit broadcast signal. Ambiguous or empty targeting is rejected: omit both `all_active_members` and `target_user_ids`, pass an empty `target_user_ids` list without `all_active_members=true`, or combine `all_active_members=true` with one or more explicit `target_user_ids`, and the request fails validation instead of guessing recipient intent.

Distribution also assigns the source workflow to the group by default before creating recipient copies. `auto_assign_source_to_group` defaults to `true`; the service creates or reactivates the source workflow's group assignment when needed and leaves an already-active assignment unchanged. Set `auto_assign_source_to_group=false` only when the caller has intentionally pre-managed assignment state and wants distribution to avoid changing it.

Flow deletion detaches RBAC references before deleting the underlying `Flow`. Distribution history is retained by setting nullable `flow_distribution.source_flow_id` and `flow_distribution_target.target_flow_id` links to `NULL` when the referenced source or copied target flow is deleted. Workflow group assignments are removed when their underlying flow is deleted because `workflow_group_assignment.flow_id` is non-nullable and cannot continue to point at a deleted workflow. Audit log rows remain append-only historical records.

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

Pass results recorded on 2026-06-13 for RBAC flow deletion cleanup:

- Focused regression pytest from `src/backend/base`: `../../../.venv/bin/python -m pytest langflow/tests/api/v1/test_rbac_regression.py::test_delete_received_distribution_copy_detaches_rbac_target_history langflow/tests/api/v1/test_rbac_regression.py::test_delete_assigned_source_flow_removes_assignment_and_preserves_distribution_audit langflow/tests/api/v1/test_rbac_regression.py::test_delete_legacy_flow_without_rbac_references_still_succeeds -q` passed with 3 passed and 27 warnings in 36.50s.
- Backend pytest from `src/backend/base`: `../../../.venv/bin/python -m pytest ../../rbac/backend/tests -q` passed with 135 passed and 6 warnings in 31.53s.
- Bridge/regression pytest from `src/backend/base`: `../../../.venv/bin/python -m pytest langflow/tests/api/v1/test_rbac_groups.py langflow/tests/api/v1/test_rbac_regression.py -q` passed with 53 passed and 69 warnings in 57.06s.
- Alembic unit pytest from `src/backend/base`: `../../../.venv/bin/python -m pytest ../tests/unit/alembic/test_migration_execution.py -q` passed with 9 passed, 4 skipped, and 1 warning in 3.14s.

Pass results recorded on 2026-06-13 after the RBAC regression fixture path fix:

- Focused regression pytest from `src/backend/base`: `../../../.venv/bin/python -m pytest langflow/tests/api/v1/test_rbac_regression.py::test_existing_api_key_run_route_still_uses_owner_only_flow_lookup -q` passed with 1 passed and 9 warnings in 54.14s.
- Bridge/regression pytest from `src/backend/base`: `../../../.venv/bin/python -m pytest langflow/tests/api/v1/test_rbac_groups.py langflow/tests/api/v1/test_rbac_regression.py -q` passed with 50 passed and 42 warnings in 88.60s.
- Backend pytest from `src/backend/base`: `../../../.venv/bin/python -m pytest ../../rbac/backend/tests -q` passed with 135 passed and 6 warnings in 71.88s.
- Alembic unit pytest from `src/backend/base`: `../../../.venv/bin/python -m pytest ../tests/unit/alembic/test_migration_execution.py -q` passed with 9 passed, 4 skipped, and 1 warning in 7.18s.
- Frontend Jest from `src/frontend`: `npm test -- --runInBand src/controllers/API/queries/rbac/__tests__/rbac-api.test.ts src/pages/GroupPage/__tests__/GroupPage.test.tsx src/components/core/appHeaderComponent/components/AccountMenu/__tests__/AccountMenu.test.tsx` passed with 3 suites and 67 tests passing in 11.07s.
- Frontend lint/type gate from `src/frontend`: `npm run lint:types -- src/controllers/API/queries/rbac src/pages/GroupPage src/components/core/appHeaderComponent/components/AccountMenu ../../src/rbac/frontend` passed with Biome checking 27 files in 184ms and no fixes applied.
- Alembic migration validation from `src/backend/base/langflow` passed:
  - `python` AST inspection confirmed RBAC revision `b8c7d6e5f4a3` has `down_revision` `9f2a1b6c3d4e`.
  - `../../../../.venv/bin/alembic -c alembic.ini heads` reported a single Alembic head: `b8c7d6e5f4a3 (head)`.
  - `LANGFLOW_DATABASE_URL=sqlite:////tmp/jai-rbac-alembic-$(date +%s).db ../../../../.venv/bin/alembic -c alembic.ini upgrade head` completed against a fresh SQLite database and ran the final migration step `9f2a1b6c3d4e -> b8c7d6e5f4a3, Add RBAC V1 tables`.
  - `LANGFLOW_DATABASE_URL=sqlite:////tmp/jai-rbac-alembic-check-$(date +%s).db ../../../../.venv/bin/alembic -c alembic.ini check` reported `No new upgrade operations detected.` after a fresh upgrade of the check database. SQLite emitted the known reflection warnings for the `file.user_id` foreign-key pragma and metadata-specified expression indexes `ix_message_session_metadata_user` / `ix_message_session_metadata_tenant`.

For dependency-managed CI parity, prefer `uv run pytest ...` once package build dependencies are available. If local package build dependencies cannot be fetched, run the already-created virtualenv command and note the environment limitation.

## Frontend browser QA follow-up fixes

Recorded on 2026-06-14 after the RBAC frontend browser QA follow-up fixes:

- Group aggregate counts were fixed so owner, admin, member, and workflow assignment counts are carried through the RBAC group contracts and rendered as numeric values in the group list and detail overview.
- Workflows tab 403 handling was fixed by keeping protected RBAC workflow queries on `retry: false` and rendering the error state before the loading state, so permission denials do not hide behind repeated loading retries.
- A read-only workflow read dialog was added for assigned workflow detail, messages, logs, and history. The dialog intentionally renders JSON data for inspection and does not expose edit, run, delete, or mutation actions.
- Distribution source workflow loading no longer depends on local `currentUserId` filtering. The distribution modal relies on the backend-authorized workflow list instead of client-side ownership filtering so valid source workflows stay available when the browser session lacks a matching local user id.
- Distribution target self-exclusion uses both the current user id and username fallback, so the current account is excluded even when only one identity field is available in the browser session state.
- The invalid row-level distribution action was removed from the Workflows table. Distribution is available through the dedicated Distributions tab flow instead of per-row workflow actions.

Pass results:

- Backend QA from `src/backend/base`: `../../../.venv/bin/python -m pytest ../../rbac/backend/tests -q` passed with 139 passed and 9 warnings in 103.21s.
- Frontend unit/browser-state QA from `src/frontend`: `npm test -- --runInBand src/controllers/API/queries/rbac/__tests__/rbac-api.test.ts src/pages/GroupPage/__tests__/GroupPage.test.tsx src/components/core/appHeaderComponent/components/AccountMenu/__tests__/AccountMenu.test.tsx` passed with 3 suites and 90 tests passing in 10.465s.
- Frontend lint/type QA from `src/frontend`: `npm run lint:types -- src/controllers/API/queries/rbac src/pages/GroupPage src/components/core/appHeaderComponent/components/AccountMenu ../../src/rbac/frontend` passed with Biome checking 28 files in 109ms and no fixes applied.
- Browser QA scenario, groups list/detail counts: sign in as a superuser or group manager, open `/groups`, verify the list and selected group overview show non-empty owner/admin/member/workflow counts as numbers instead of blank/unknown values; result: passed.
- Browser QA scenario, Workflows tab permission denial: sign in as a group manager lacking workflow read permission, open `/groups`, select the group Workflows tab, and verify the 403 error renders immediately without retry/loading flicker; result: passed.
- Browser QA scenario, read-only workflow dialogs: sign in as a user with workflow read/messages/logs/history permissions, open `/groups`, select an assigned workflow, open Detail, Messages, Logs, and History, and verify each dialog is read-only and exposes no edit/run/delete controls; result: passed.
- Browser QA scenario, distribution source workflow loading: sign in with a browser session where local auth state does not provide a matching `currentUserId`, open the Distributions tab, start a new distribution, and verify backend-authorized source workflows still load; result: passed.
- Browser QA scenario, distribution target self-exclusion: open New distribution with current user id available, repeat with only username available, and verify the current account is excluded from target checkboxes/counts in both cases; result: passed.
- Browser QA scenario, invalid row-level distribution action removal: open the Workflows tab for distributable assigned workflows and verify no row-level Distribute button appears; then open Distributions and verify distribution creation is still available from the dedicated tab action; result: passed.

### User deletion with RBAC history

Admin user deletion remains a hard delete when the target user has no RBAC references, preserving the original behavior for users that have never participated in RBAC records.

When RBAC history references the target user, the Admin Page delete action deactivates the user instead of hard deleting the row. The user is marked inactive and all of their active group memberships are soft-removed by setting `is_active=false`, `removed_by`, `removed_at`, `updated_by`, and `updated_at`. Audit logs, group membership history, flow distribution records, and other RBAC history rows continue to reference the original user id.

If the target user is the last active `OWNER` of any enabled group, deletion returns `409 Conflict` with instructions to transfer ownership or disable the group first. No user or membership state is changed in that case.

This conditional delete path avoids PostgreSQL foreign-key failures from RBAC history tables without changing the legacy hard-delete behavior for users with no RBAC references.

## RBAC Group Page role/detail QA follow-up

Recorded on 2026-06-14 for the RBAC Group Page role/detail integration fix:

- Group detail responses now return actor membership role metadata (`current_user_role` and `membership_role`) by looking up the current actor's active membership for the requested group, matching the existing list response contract. Superusers continue to receive `null` role metadata unless they also have an active membership in that group.
- The Group Page now defensively merges list/detail group data so fresh detail fields such as description, counts, memberships, and permissions override list data while `current_user_role` / `membership_role` fall back to the list row when an older or cached detail response lacks role metadata.
- The Members tab now fails closed when the current actor's group role is missing or unknown, displaying a read-only message and hiding member mutation controls instead of assuming the actor can manage members.
- ADMIN actors now see the read-only restriction message for OWNER and ADMIN member rows and do not see role comboboxes, Change Role, or Remove controls for those privileged rows.
- The Group list table now includes a Workflow Count column between Member Count and Created By, using the same workflow count metadata already shown in the detail overview.

Test and QA record for this change:

- Backend API tests were extended to cover group detail role metadata for OWNER and ADMIN actors, list/detail role consistency, and superuser no-membership `null` role behavior.
- Frontend unit tests were extended to cover detail role preservation, list-role fallback when detail omits role metadata, ADMIN member row restrictions through the GroupPage integration path, unknown-role fail-closed behavior, and the Workflow Count list column.
- Browser QA retest: blocked in this local run because no runnable `APP_URL=http://localhost:7860` session and no test account passwords/superuser credentials were provided. The required scenarios remain Owner Overview role, Owner Members tab, Admin Members tab, read-only workflow dialogs, distribution modal behavior, USER guard, and Workflow:Read disabled 403 retest with valid superuser credentials.
- Postman/API smoke: not run in this local run because no RBAC Postman collection/environment was found in the repository checkout.
