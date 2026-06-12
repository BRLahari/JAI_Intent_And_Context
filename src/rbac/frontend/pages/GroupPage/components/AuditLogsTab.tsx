import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useGetGroupAudit } from "@/controllers/API/queries/rbac";
import type { AuditPaginationResponse } from "../../../types";
import { EmptyState } from "./EmptyState";
import { formatDateTime } from "./utils";

type AuditLogsTabProps = { groupId: string };
type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
};

export function AuditLogsTab({ groupId }: AuditLogsTabProps) {
  const { data, isLoading, isPending, isError } = useGetGroupAudit({
    groupId,
    pagination: { limit: 50, offset: 0 },
  }) as QueryState<AuditPaginationResponse>;
  const logs = data?.items ?? [];

  if (isLoading || isPending) return <EmptyState title="Loading audit logs…" />;
  if (isError) return <EmptyState title="Unable to load audit logs" />;
  if (logs.length === 0) {
    return (
      <EmptyState
        title="No audit logs"
        description="No audit activity has been recorded for this group."
      />
    );
  }

  return (
    <div className="rounded-md border bg-background">
      <Table>
        <TableHeader className="bg-muted">
          <TableRow>
            <TableHead>Action</TableHead>
            <TableHead>Object</TableHead>
            <TableHead>Actor</TableHead>
            <TableHead>Target User</TableHead>
            <TableHead>Created At</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {logs.map((log) => (
            <TableRow key={log.id}>
              <TableCell className="font-medium">{log.action}</TableCell>
              <TableCell>
                {log.object_type}
                {log.object_id ? ` / ${log.object_id}` : ""}
              </TableCell>
              <TableCell>{log.actor_username || log.actor_user_id}</TableCell>
              <TableCell>
                {log.target_username || log.target_user_id || "—"}
              </TableCell>
              <TableCell>{formatDateTime(log.created_at)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
