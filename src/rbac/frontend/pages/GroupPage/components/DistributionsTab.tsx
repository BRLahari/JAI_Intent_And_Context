import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useGetGroupDistributions } from "@/controllers/API/queries/rbac";
import type { Distribution } from "../../../types";
import { EmptyState } from "./EmptyState";
import { formatDate } from "./utils";

type DistributionsTabProps = { groupId: string };
type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
};

export function DistributionsTab({ groupId }: DistributionsTabProps) {
  const { data, isLoading, isPending, isError } = useGetGroupDistributions({
    groupId,
  }) as QueryState<Distribution[]>;
  const distributions = data ?? [];

  if (isLoading || isPending)
    return <EmptyState title="Loading distributions…" />;
  if (isError) return <EmptyState title="Unable to load distributions" />;
  if (distributions.length === 0) {
    return (
      <EmptyState
        title="No distributions"
        description="No workflow distributions have been created for this group."
      />
    );
  }

  return (
    <div className="rounded-md border bg-background">
      <Table>
        <TableHeader className="bg-muted">
          <TableRow>
            <TableHead>Source Flow</TableHead>
            <TableHead>Distributed By</TableHead>
            <TableHead>Mode</TableHead>
            <TableHead>Sanitize Secrets</TableHead>
            <TableHead>Targets</TableHead>
            <TableHead>Created At</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {distributions.map((distribution) => (
            <TableRow key={distribution.id}>
              <TableCell className="font-medium">
                {distribution.source_flow_id || "—"}
              </TableCell>
              <TableCell>{distribution.distributed_by}</TableCell>
              <TableCell>{distribution.mode}</TableCell>
              <TableCell>
                <span
                  className={
                    distribution.sanitize_secrets
                      ? "rounded-full bg-primary px-2.5 py-1 text-xs font-semibold text-primary-foreground"
                      : "rounded-full bg-secondary px-2.5 py-1 text-xs font-semibold text-secondary-foreground"
                  }
                >
                  {distribution.sanitize_secrets ? "Yes" : "No"}
                </span>
              </TableCell>
              <TableCell>{distribution.targets?.length ?? 0}</TableCell>
              <TableCell>{formatDate(distribution.created_at)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
