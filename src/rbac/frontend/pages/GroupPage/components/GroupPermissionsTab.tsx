import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  useGetGroupPermissions,
  useUpdateGroupPermissions,
} from "@/controllers/API/queries/rbac";
import useAlertStore from "@/stores/alertStore";
import useAuthStore from "@/stores/authStore";
import type {
  Group,
  GroupPermission,
  UpdateGroupPermissionsRequest,
} from "../../../types";
import { EmptyState } from "./EmptyState";
import { isRole } from "./utils";

type GroupPermissionsTabProps = { group: Group };
type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
};
type MutationState<TVariables> = {
  mutate: (
    variables: TVariables,
    options?: { onSuccess?: () => void; onError?: (error: unknown) => void },
  ) => void;
  isPending?: boolean;
};

const defaultPermissionMatrix = {
  Workflow: [
    "Create",
    "Read",
    "Update",
    "Delete",
    "Execute",
    "AssignToGroup",
    "Distribute",
    "ViewHistory",
    "ViewMessages",
    "ViewLogs",
  ],
  Project: ["ReadLinked"],
  Group: ["Read", "ManageMembers"],
} as const;

const getErrorMessage = (error: unknown) => {
  if (
    typeof error === "object" &&
    error !== null &&
    "response" in error &&
    typeof error.response === "object" &&
    error.response !== null &&
    "data" in error.response &&
    typeof error.response.data === "object" &&
    error.response.data !== null &&
    "detail" in error.response.data
  ) {
    return String(error.response.data.detail);
  }
  return "Unexpected RBAC permissions request failure.";
};

export function GroupPermissionsTab({ group }: GroupPermissionsTabProps) {
  const isSuperuser = useAuthStore((state) =>
    Boolean(state.userData?.is_superuser ?? state.isAdmin),
  );
  const setSuccessData = useAlertStore((state) => state.setSuccessData);
  const setErrorData = useAlertStore((state) => state.setErrorData);
  const groupId = group.id;
  const currentUserRole =
    group.current_user_role ?? group.membership_role ?? group.role;
  const isReadOnlyRole =
    isRole(currentUserRole, "OWNER") || isRole(currentUserRole, "ADMIN");
  const canEdit = isSuperuser;

  const { data, isLoading, isPending, isError } = useGetGroupPermissions({
    groupId,
  }) as QueryState<GroupPermission[]>;
  const { mutate: updatePermissions, isPending: isSaving } =
    useUpdateGroupPermissions({
      groupId,
    }) as MutationState<UpdateGroupPermissionsRequest>;

  const initialPermissions = data ?? [];
  const permissionMap = useMemo(() => {
    return initialPermissions.reduce<Record<string, boolean>>(
      (accumulator, permission) => {
        accumulator[`${permission.object_type}:${permission.action}`] =
          permission.is_enabled;
        return accumulator;
      },
      {},
    );
  }, [initialPermissions]);
  const [overrides, setOverrides] = useState<Record<string, boolean>>({});

  const actionColumns = [
    ...new Set(
      Object.values(defaultPermissionMatrix).flatMap((actions) => actions),
    ),
  ];
  const rows = Object.entries(defaultPermissionMatrix).map(
    ([objectType, actions]) => ({
      objectType,
      actions,
    }),
  );
  const permissionPayloadRows = rows.flatMap((row) =>
    row.actions.map((action) => {
      const key = `${row.objectType}:${action}`;
      return {
        object_type: row.objectType,
        action,
        is_enabled: overrides[key] ?? permissionMap[key] ?? false,
      };
    }),
  );

  const hasChanges = Object.keys(overrides).length > 0;

  const handleToggle = (key: string, checked: boolean) => {
    if (!canEdit) return;
    setOverrides((current) => ({ ...current, [key]: checked }));
  };

  const handleSave = () => {
    updatePermissions(
      {
        permissions: permissionPayloadRows,
      },
      {
        onSuccess: () => {
          setOverrides({});
          setSuccessData({ title: "Permissions updated" });
        },
        onError: (error) =>
          setErrorData({
            title: "Unable to update permissions",
            list: [getErrorMessage(error)],
          }),
      },
    );
  };

  if (isLoading || isPending)
    return <EmptyState title="Loading permissions…" />;
  if (isError) return <EmptyState title="Unable to load permissions" />;

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 rounded-md border bg-background p-4 md:flex-row md:items-center md:justify-between">
        <div>
          <h3 className="font-semibold">Default Object permission matrix</h3>
          <p className="text-sm text-muted-foreground">
            Workflow, Project, and Group permissions are shown as read-only for
            OWNER and ADMIN group roles. Only superusers can edit this matrix.
          </p>
          {isReadOnlyRole && !canEdit ? (
            <p className="mt-2 text-xs text-muted-foreground">
              Your group role can review permissions, but controls are disabled.
            </p>
          ) : null}
        </div>
        {canEdit ? (
          <Button
            variant="primary"
            disabled={!hasChanges || isSaving}
            loading={isSaving}
            onClick={handleSave}
          >
            Save Permissions
          </Button>
        ) : null}
      </div>

      <div className="overflow-auto rounded-md border bg-background">
        <Table>
          <TableHeader className="bg-muted">
            <TableRow>
              <TableHead>Object Type</TableHead>
              {actionColumns.map((action) => (
                <TableHead key={action}>{action}</TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => (
              <TableRow key={row.objectType}>
                <TableCell className="font-medium">{row.objectType}</TableCell>
                {actionColumns.map((action) => {
                  const key = `${row.objectType}:${action}`;
                  const actionApplies = (
                    row.actions as readonly string[]
                  ).includes(action);
                  const enabled = overrides[key] ?? permissionMap[key] ?? false;
                  return (
                    <TableCell key={key}>
                      {actionApplies ? (
                        <div className="flex items-center gap-2">
                          <Checkbox
                            checked={enabled}
                            disabled={!canEdit}
                            onCheckedChange={(checked) =>
                              handleToggle(key, checked === true)
                            }
                            aria-label={`${row.objectType} ${action}`}
                          />
                          <span className="text-sm">
                            {enabled ? "Yes" : "No"}
                          </span>
                        </div>
                      ) : (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </TableCell>
                  );
                })}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
