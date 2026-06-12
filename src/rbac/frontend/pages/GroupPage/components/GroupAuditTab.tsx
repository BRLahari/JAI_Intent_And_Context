import { useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useGetGroupAudit } from "@/controllers/API/queries/rbac";
import type { AuditLogItem, AuditPaginationResponse } from "../../../types";
import { EmptyState } from "./EmptyState";
import { formatDateTime } from "./utils";

type GroupAuditTabProps = { groupId: string };
type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
};

const pageSize = 25;

const formatMetadata = (metadata: AuditLogItem["metadata"]) => {
  if (!metadata) return "—";
  try {
    return JSON.stringify(metadata);
  } catch {
    return "—";
  }
};

export function GroupAuditTab({ groupId }: GroupAuditTabProps) {
  const [page, setPage] = useState(0);
  const offset = page * pageSize;
  const { data, isLoading, isPending, isError } = useGetGroupAudit({
    groupId,
    pagination: { limit: pageSize, offset },
  }) as QueryState<AuditPaginationResponse>;
  const logs = data?.items ?? [];
  const total = data?.total ?? logs.length;
  const hasNextPage = offset + logs.length < total;

  if (isLoading || isPending) return <EmptyState title="Loading audit logs…" />;
  if (isError) return <EmptyState title="Unable to load audit logs" />;
  if (logs.length === 0 && page === 0) {
    return (
      <EmptyState
        title="No audit logs"
        description="No audit activity has been recorded for this group."
      />
    );
  }

  return (
    <div className="space-y-3">
      <div className="overflow-auto rounded-md border bg-background">
        <Table>
          <TableHeader className="bg-muted">
            <TableRow>
              <TableHead>Time</TableHead>
              <TableHead>Actor</TableHead>
              <TableHead>Action</TableHead>
              <TableHead>Object Type</TableHead>
              <TableHead>Object ID</TableHead>
              <TableHead>Target User</TableHead>
              <TableHead>Group</TableHead>
              <TableHead>Metadata</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {logs.map((log) => (
              <TableRow key={log.id}>
                <TableCell>{formatDateTime(log.created_at)}</TableCell>
                <TableCell>{log.actor_username || log.actor_user_id}</TableCell>
                <TableCell className="font-medium">{log.action}</TableCell>
                <TableCell>{log.object_type}</TableCell>
                <TableCell className="max-w-48 break-words">
                  {log.object_id || "—"}
                </TableCell>
                <TableCell>
                  {log.target_username || log.target_user_id || "—"}
                </TableCell>
                <TableCell className="max-w-48 break-words">
                  {log.group_id || "—"}
                </TableCell>
                <TableCell className="max-w-72 break-words text-xs">
                  {formatMetadata(log.metadata)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <div className="flex items-center justify-end gap-2">
        <span className="text-sm text-muted-foreground">
          Page {page + 1} · {total} total
        </span>
        <Button
          size="sm"
          variant="ghost"
          disabled={page === 0}
          onClick={() => setPage((current) => Math.max(0, current - 1))}
        >
          Previous
        </Button>
        <Button
          size="sm"
          variant="ghost"
          disabled={!hasNextPage}
          onClick={() => setPage((current) => current + 1)}
        >
          Next
        </Button>
      </div>
    </div>
  );
}
