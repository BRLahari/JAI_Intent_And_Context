import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useGetGroupPermissions } from "@/controllers/API/queries/rbac";
import type { GroupPermission } from "../../../types";
import { EmptyState } from "./EmptyState";
import { formatDate } from "./utils";

type PermissionsTabProps = { groupId: string };
type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
};

export function PermissionsTab({ groupId }: PermissionsTabProps) {
  const { data, isLoading, isPending, isError } = useGetGroupPermissions({
    groupId,
  }) as QueryState<GroupPermission[]>;
  const permissions = data ?? [];

  if (isLoading || isPending)
    return <EmptyState title="Loading permissions…" />;
  if (isError) return <EmptyState title="Unable to load permissions" />;
  if (permissions.length === 0) {
    return (
      <EmptyState
        title="No permissions"
        description="No explicit permissions are configured for this group."
      />
    );
  }

  return (
    <div className="rounded-md border bg-background">
      <Table>
        <TableHeader className="bg-muted">
          <TableRow>
            <TableHead>Object Type</TableHead>
            <TableHead>Action</TableHead>
            <TableHead>Enabled</TableHead>
            <TableHead>Created By</TableHead>
            <TableHead>Created At</TableHead>
            <TableHead>Updated At</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {permissions.map((permission) => (
            <TableRow
              key={
                permission.id ??
                `${permission.object_type}-${permission.action}`
              }
            >
              <TableCell className="font-medium">
                {permission.object_type}
              </TableCell>
              <TableCell>{permission.action}</TableCell>
              <TableCell>
                <span
                  className={
                    permission.is_enabled
                      ? "rounded-full bg-primary px-2.5 py-1 text-xs font-semibold text-primary-foreground"
                      : "rounded-full bg-secondary px-2.5 py-1 text-xs font-semibold text-secondary-foreground"
                  }
                >
                  {permission.is_enabled ? "Yes" : "No"}
                </span>
              </TableCell>
              <TableCell>{permission.created_by || "—"}</TableCell>
              <TableCell>{formatDate(permission.created_at)}</TableCell>
              <TableCell>{formatDate(permission.updated_at)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
