import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useGetGroupWorkflows } from "@/controllers/API/queries/rbac";
import type { GroupWorkflowListItem } from "../../../types";
import { EmptyState } from "./EmptyState";
import { formatDate } from "./utils";

type WorkflowsTabProps = { groupId: string };
type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
};

export function WorkflowsTab({ groupId }: WorkflowsTabProps) {
  const { data, isLoading, isPending, isError } = useGetGroupWorkflows({
    groupId,
  }) as QueryState<GroupWorkflowListItem[]>;
  const workflows = data ?? [];

  if (isLoading || isPending) return <EmptyState title="Loading workflows…" />;
  if (isError) return <EmptyState title="Unable to load workflows" />;
  if (workflows.length === 0) {
    return (
      <EmptyState
        title="No workflows"
        description="No workflows are assigned to this group."
      />
    );
  }

  return (
    <div className="rounded-md border bg-background">
      <Table>
        <TableHeader className="bg-muted">
          <TableRow>
            <TableHead>Name</TableHead>
            <TableHead>Owner</TableHead>
            <TableHead>Permissions</TableHead>
            <TableHead>Assigned At</TableHead>
            <TableHead>Updated At</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {workflows.map((item) => (
            <TableRow key={item.workflow.id}>
              <TableCell className="font-medium">
                {item.workflow.name}
              </TableCell>
              <TableCell>
                {item.owner.owner_username || item.owner.owner_id || "—"}
              </TableCell>
              <TableCell>
                <div className="flex flex-wrap gap-1">
                  {item.can_view ? (
                    <span className="rounded-full bg-secondary px-2 py-0.5 text-xs font-semibold text-secondary-foreground">
                      View
                    </span>
                  ) : null}
                  {item.can_edit ? (
                    <span className="rounded-full bg-secondary px-2 py-0.5 text-xs font-semibold text-secondary-foreground">
                      Edit
                    </span>
                  ) : null}
                  {item.can_run ? (
                    <span className="rounded-full bg-secondary px-2 py-0.5 text-xs font-semibold text-secondary-foreground">
                      Run
                    </span>
                  ) : null}
                  {item.can_distribute ? (
                    <span className="rounded-full bg-secondary px-2 py-0.5 text-xs font-semibold text-secondary-foreground">
                      Distribute
                    </span>
                  ) : null}
                </div>
              </TableCell>
              <TableCell>{formatDate(item.assignment.assigned_at)}</TableCell>
              <TableCell>{formatDate(item.workflow.updated_at)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
